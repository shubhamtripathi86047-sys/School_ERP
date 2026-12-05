import json
from pathlib import Path

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase

from .models import Exam, FeePayment, Student


class ERPTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_superuser("staff", email="staff@example.invalid")
        self.day = "2026-12-05"

    def post(self, endpoint, payload):
        return self.client.post("/api/" + endpoint, json.dumps(payload), content_type="application/json")

    def records(self):
        return self.client.get("/api/records", {"day": self.day}).json()

    def test_access_and_csrf(self):
        self.assertEqual(self.client.get("/").status_code, 302)
        self.assertEqual(self.client.get("/api/records").status_code, 302)
        self.client.force_login(self.user)
        self.assertContains(self.client.get("/"), 'name="csrfmiddlewaretoken"')
        self.client.handler.enforce_csrf_checks = True
        self.assertEqual(self.post("students", {}).status_code, 403)

    def test_dashboard_workflows(self):
        self.client.force_login(self.user)
        student = {"name": "Test Student", "admission": "a-1", "grade": "8 A", "guardian": "Parent"}
        self.assertEqual(self.post("students", student).status_code, 200)
        self.assertEqual(self.post("students", student).status_code, 409)
        student_id = self.records()["students"][0]["id"]
        self.assertEqual(self.post("students", {**student, "id": student_id, "name": "Edited"}).status_code, 200)
        self.assertEqual(self.records()["students"][0]["name"], "Edited")
        attendance = {"student": student_id, "status": "Present"}
        self.assertEqual(self.post("attendance", {
            "day": self.day, "entries": [attendance, {**attendance, "status": "invalid"}],
        }).status_code, 400)
        self.assertEqual(self.records()["attendance"], [])
        self.assertEqual(self.post("attendance", {"day": self.day, "entries": [attendance]}).status_code, 200)
        self.assertEqual(self.records()["attendance"][0]["status"], "Present")
        self.assertEqual(self.post("fees", {
            "student": student_id, "title": "Tuition", "amount": 25000, "due": self.day,
        }).status_code, 200)
        fee_id = self.records()["fees"][0]["id"]
        for _ in range(2):
            self.assertEqual(self.post("fee-payment", {"id": fee_id}).status_code, 200)
        self.assertTrue(self.records()["fees"][0]["paid"])
        self.assertEqual(FeePayment.objects.count(), 1)
        self.assertEqual(self.post("exams", {
            "title": "Unit test", "grade": "8 A", "subject": "Math", "day": self.day,
        }).status_code, 200)
        self.assertEqual(self.records()["exams"][0]["subject"], "Math")

    def test_import(self):
        import sqlite3
        from tempfile import TemporaryDirectory

        with TemporaryDirectory() as directory:
            source = Path(directory) / "school.sqlite"
            legacy = sqlite3.connect(source)
            legacy.executescript("""
                CREATE TABLE students (id, name, admission, grade, guardian, phone);
                INSERT INTO students VALUES (42, 'Aarav', 'ADM-42', '8 A', 'Parent', '');
                CREATE TABLE attendance (student, day, status);
                INSERT INTO attendance VALUES (42, '2026-12-05', 'Present');
                CREATE TABLE fees (student, title, amount, due, paid);
                INSERT INTO fees VALUES (42, 'Tuition', 3500, '2026-12-05', 1);
                CREATE TABLE exams (title, grade, subject, day);
                INSERT INTO exams VALUES ('Unit test', '8 A', 'Math', '2026-12-05');
            """)
            legacy.close()
            call_command("import_legacy", str(source))
            with self.assertRaises(CommandError):
                call_command("import_legacy", str(source))
        self.assertEqual(Student.objects.get().guardian.name, "Parent")
        self.assertEqual(Exam.objects.get().subject.name, "Math")
        self.assertEqual(FeePayment.objects.get().charge.amount, 3500)


class ExtendedERPTests(TestCase):
    def setUp(self):
        from django.utils import timezone
        from datetime import timedelta
        from . import models

        self.today = timezone.localdate()
        self.year = models.AcademicYear.objects.create(
            name="Current", starts_on=self.today - timedelta(days=30),
            ends_on=self.today + timedelta(days=30), admissions_open=True,
        )
        grade = models.Grade.objects.create(name="8")
        self.section = models.Section.objects.create(grade=grade, name="A")

    def test_admission_to_enrollment_and_fee_generation(self):
        from . import models, services

        form = {"applicant": "Test Applicant", "guardian_name": "Guardian",
                "year": self.year.pk, "section": self.section.pk}
        self.assertRedirects(self.client.post("/admissions/", form), "/admissions/")
        application = models.AdmissionApplication.objects.get()
        self.assertFalse(services.enroll_application(application.pk))
        application.status = models.AdmissionApplication.Status.ACCEPTED
        application.save(update_fields=["status"])
        self.assertTrue(services.enroll_application(application.pk))
        self.assertFalse(services.enroll_application(application.pk))
        plan = models.FeePlan.objects.create(year=self.year, section=self.section, title="Tuition",
                                            amount=125000, due=self.today)
        self.assertEqual(services.assess_fee_plan(plan.pk), 1)
        self.assertEqual(services.assess_fee_plan(plan.pk), 0)
        self.assertEqual(models.FeeCharge.objects.get().amount, 125000)
        self.assertEqual(models.Enrollment.objects.count(), 1)
        self.assertEqual(models.Guardian.objects.get().name, "Guardian")

    def test_portal_isolation_and_homework(self):
        from . import models

        user = get_user_model().objects.create_user("learner")
        guardian = get_user_model().objects.create_user("family")
        student = models.Student.objects.create(name="Linked Student", admission="123", section=self.section)
        other = models.Student.objects.create(name="Private Student", admission="456", section=self.section)
        models.PortalAccess.objects.create(user=user, student=student, relationship="student")
        models.PortalAccess.objects.create(user=guardian, student=student, relationship="guardian")
        subject = models.Subject.objects.create(name="Science")
        teacher = models.Staff.objects.create(name="Teacher", employee_number="E1", role=models.Staff.Role.TEACHER)
        assignment = models.TeachingAssignment.objects.create(staff=teacher, section=self.section, year=self.year, subject=subject)
        homework = models.Homework.objects.create(assignment=assignment, title="Lab review", instructions="Write a reflection.", due=self.today)
        exam = models.Exam.objects.create(title="Internal result", section=self.section, subject=subject, day=self.today)
        result = models.ExamResult.objects.create(exam=exam, student=student, marks=91)
        self.assertEqual(self.client.get("/portal/").status_code, 302)
        self.assertContains(self.client.get("/portal/login/"), "Family portal sign-in")
        self.client.force_login(user)
        self.assertEqual(self.client.get(f"/portal/{other.pk}/").status_code, 404)
        self.assertContains(self.client.get("/portal/"), "Lab review")
        self.assertNotContains(self.client.get("/portal/"), "91/100")
        result.published = True
        result.save(update_fields=["published"])
        self.assertContains(self.client.get("/portal/"), "91/100")
        route = f"/portal/{student.pk}/homework/{homework.pk}/"
        self.assertRedirects(self.client.post(route, {"response": "My reflection."}), f"/portal/{student.pk}/")
        self.assertEqual(models.HomeworkSubmission.objects.get().response, "My reflection.")
        self.client.force_login(guardian)
        self.assertEqual(self.client.post(route, {"response": "Other response"}).status_code, 403)
        self.assertContains(self.client.get("/portal/"), "Submitted")
        self.assertNotContains(self.client.get("/portal/"), "Save response")

    def test_payroll_inventory_access_and_private_records(self):
        from . import models, services

        department = models.Department.objects.create(name="Math")
        teacher = models.Staff.objects.create(name="Teacher", employee_number="E1", role=models.Staff.Role.TEACHER)
        models.StaffEmployment.objects.create(staff=teacher, department=department, designation="Teacher",
                                             joined=self.today, monthly_base=5000000)
        run = models.PayrollRun.objects.create(month=self.today.replace(day=1))
        self.assertEqual(services.prepare_payroll(run.pk), 1)
        self.assertEqual(services.prepare_payroll(run.pk), 0)
        self.assertEqual(models.Payslip.objects.get().net, 5000000)
        call_command("setup_erp_roles")
        from django.contrib.auth.models import Group
        user = get_user_model().objects.create_user("inventory", is_staff=True)
        user.groups.add(Group.objects.get(name__endswith="Inventory"))
        item = models.InventoryItem.objects.create(name="=unsafe", sku="PENS")
        models.StockMovement.objects.create(item=item, quantity=15, day=self.today, reference="Delivery")
        models.StockMovement.objects.create(item=item, quantity=-3, day=self.today, reference="Issue")
        self.client.force_login(user)
        self.assertContains(self.client.get("/modules/"), "Stock movements")
        self.assertNotContains(self.client.get("/modules/"), "Payslips")
        self.assertEqual(self.client.get("/api/records").status_code, 403)
        self.assertEqual(self.client.get("/reports/fees.csv").status_code, 403)
        self.assertContains(self.client.get("/reports/inventory.csv"), "PENS,'=unsafe,12")

    def test_library_copy_can_be_reissued_after_return(self):
        from . import models
        from django.core.exceptions import ValidationError

        student = models.Student.objects.create(name="Reader", admission="R1", section=self.section)
        book = models.Book.objects.create(title="Science", author="Writer")
        copy = models.BookCopy.objects.create(book=book, barcode="BOOK-01")
        values = {"copy": copy, "borrower": student, "issued": self.today, "due": self.today}
        loan = models.BookLoan.objects.create(**values)
        with self.assertRaises(ValidationError):
            models.BookLoan(**values).full_clean()
        loan.returned = self.today
        loan.save(update_fields=["returned"])
        loan.refresh_from_db()
        self.assertIsNone(loan.active_copy_id)
        models.BookLoan.objects.create(**values).full_clean()
