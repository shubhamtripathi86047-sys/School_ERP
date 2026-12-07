from datetime import timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from . import models, services


class SchoolWorkflowsTests(TestCase):
    def setUp(self):
        users = get_user_model().objects
        self.teacher = users.create_user("teacher", is_staff=True)
        self.unassigned = users.create_user("other_teacher", is_staff=True)
        self.guardian = users.create_user("guardian")
        self.learner = users.create_user("learner")
        self.today = timezone.localdate()
        self.year = models.AcademicYear.objects.create(
            name="This year", starts_on=self.today - timedelta(days=45), ends_on=self.today + timedelta(days=90),
        )
        grade = models.Grade.objects.create(name="8")
        self.section = models.Section.objects.create(grade=grade, name="A")
        another_section = models.Section.objects.create(grade=grade, name="B")
        self.student = models.Student.objects.create(name="Crew Member", admission="AB1", section=self.section)
        other = models.Student.objects.create(name="Private Student", admission="AB2", section=another_section)
        self.enrollment = models.Enrollment.objects.create(student=self.student, year=self.year, section=self.section)
        self.outside = models.Enrollment.objects.create(student=other, year=self.year, section=another_section)
        staff = models.Staff.objects.create(
            name="Class teacher", employee_number="EMP01", role="teacher", user=self.teacher,
        )
        subject = models.Subject.objects.create(name="Science")
        self.assignment = models.TeachingAssignment.objects.create(
            staff=staff, year=self.year, section=self.section, subject=subject,
        )
        models.PortalAccess.objects.create(user=self.guardian, student=self.student, relationship="guardian")
        models.PortalAccess.objects.create(user=self.learner, student=self.student, relationship="student")

    def test_gradebook_is_roster_scoped_and_publishes_to_linked_families(self):
        self.client.force_login(self.unassigned)
        class_url = reverse("teaching_class", args=[self.assignment.pk])
        self.assertEqual(self.client.get(class_url).status_code, 404)
        self.client.force_login(self.teacher)
        self.assertContains(self.client.get(reverse("classroom")), "Science")
        response = self.client.post(class_url, {
            "title": "Lab project", "due": self.today.isoformat(), "maximum": "100",
        })
        item = models.Coursework.objects.get()
        gradebook = reverse("coursework_gradebook", args=[item.pk])
        self.assertRedirects(response, gradebook)
        prefix = f"student-{self.enrollment.pk}"
        self.assertContains(self.client.post(gradebook, {
            "action": "scores", f"{prefix}-status": "graded", f"{prefix}-points": "103",
        }), "Enter points from")
        self.assertFalse(item.scores.exists())
        self.assertRedirects(self.client.post(gradebook, {
            "action": "scores", f"{prefix}-status": "graded", f"{prefix}-points": "83.5",
            f"student-{self.outside.pk}-status": "graded", f"student-{self.outside.pk}-points": "90",
        }), gradebook)
        self.assertEqual(item.scores.get().points, Decimal("83.50"))
        progress = reverse("student_progress", args=[self.student.pk])
        self.client.force_login(self.guardian)
        self.assertNotContains(self.client.get(progress), "Lab project")
        self.assertEqual(self.client.get(reverse("student_progress", args=[self.outside.student_id])).status_code, 404)
        self.client.force_login(self.teacher)
        self.assertRedirects(self.client.post(gradebook, {"action": "publish"}), gradebook)
        self.client.force_login(self.guardian)
        self.assertContains(self.client.get(progress), "Lab project")
        self.assertContains(self.client.get(progress), "83.5%")

    def test_period_register_keeps_daily_and_classroom_attendance_separate(self):
        room = models.Classroom.objects.create(name="Room 2")
        period = models.TimetableEntry.objects.create(
            assignment=self.assignment, classroom=room, weekday=self.today.isoweekday(),
            starts_at="10:00", ends_at="11:00",
        )
        self.client.force_login(self.teacher)
        route = reverse("period_register", args=[period.pk])
        self.assertContains(self.client.get(route), self.student.name)
        self.assertNotContains(self.client.get(route), self.outside.student.name)
        self.assertRedirects(self.client.post(route, {
            "day": self.today.isoformat(), f"student-{self.enrollment.pk}-status": "Late",
        }), f"{route}?day={self.today.isoformat()}")
        self.assertEqual(models.PeriodAttendance.objects.get().status, "Late")
        self.assertFalse(models.Attendance.objects.exists())

    def test_family_requests_and_reenrollment_approval(self):
        next_year = models.AcademicYear.objects.create(
            name="Next year", starts_on=self.year.ends_on + timedelta(days=1),
            ends_on=self.year.ends_on + timedelta(days=365), admissions_open=True,
        )
        endpoint = reverse("student_progress_action", args=[self.student.pk])
        progress = reverse("student_progress", args=[self.student.pk])
        self.client.force_login(self.guardian)
        self.assertRedirects(self.client.post(endpoint, {
            "action": "contact", "subject": "Enrollment question", "message": "Could we check next year?",
        }), progress)
        self.assertContains(self.client.get(progress), "Enrollment question")
        for _ in range(2):
            self.assertRedirects(self.client.post(endpoint, {"action": "reenroll", "year": next_year.pk}), progress)
        application = models.ReenrollmentRequest.objects.get()
        self.assertFalse(services.approve_reenrollment(application.pk))
        application.target_section = self.outside.section
        application.save(update_fields=["target_section"])
        self.assertTrue(services.approve_reenrollment(application.pk))
        self.assertFalse(services.approve_reenrollment(application.pk))
        self.assertTrue(models.Enrollment.objects.filter(student=self.student, year=next_year, section=self.outside.section).exists())
        self.student.refresh_from_db()
        self.assertEqual(self.student.section_id, self.section.pk)
        self.client.force_login(self.learner)
        self.assertNotContains(self.client.get(progress), "Enrollment question")
        self.assertEqual(self.client.post(endpoint, {"action": "reenroll", "year": next_year.pk}).status_code, 403)
        self.assertRedirects(self.client.post(endpoint, {
            "action": "career", "title": "Explore design", "pathway": "vocational", "next_step": "Find a program",
        }), progress)
        self.assertContains(self.client.get(progress), "Explore design")

    def test_attendance_watch_flags_only_students_below_threshold(self):
        admin = get_user_model().objects.create_superuser("admin", "admin@example.invalid")
        self.client.force_login(admin)
        for offset in range(5):
            for student, present_count in ((self.student, 3), (self.outside.student, 4)):
                models.Attendance.objects.create(
                    student=student, day=self.today - timedelta(days=offset),
                    status="Present" if offset < present_count else "Absent",
                )
        response = self.client.get(reverse("attendance_watch"))
        self.assertContains(response, self.student.name)
        self.assertNotContains(response, self.outside.student.name)
        self.assertContains(self.client.get(reverse("student_record", args=[self.student.pk])), self.year.name)
