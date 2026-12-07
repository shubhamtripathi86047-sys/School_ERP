from django.contrib.auth.models import Group, Permission
from django.core.management.base import BaseCommand
from django.db import transaction

from erp import models


ROLES = {
    "Admissions": (models.AdmissionApplication, models.Student, models.Guardian, models.Enrollment, models.PortalAccess, models.ReenrollmentRequest),
    "Academics": (
        models.AcademicYear, models.Term, models.Grade, models.Section, models.Subject, models.Student,
        models.TeachingAssignment, models.Classroom, models.TimetableEntry, models.Attendance,
        models.Homework, models.HomeworkSubmission, models.Exam, models.ExamResult,
    ),
    "Finance": (models.FeePlan, models.FeeAssessment, models.FeeCharge, models.FeePayment, models.ExpenseCategory, models.Expense),
    "Human resources": (models.Department, models.Staff, models.StaffEmployment, models.StaffAttendance, models.StaffLeave, models.PayrollRun, models.Payslip),
    "Library": (models.Book, models.BookCopy, models.BookLoan),
    "Transport": (models.TransportRoute, models.RouteStop, models.Vehicle, models.TransportAllocation),
    "Hostel": (models.Hostel, models.HostelRoom, models.HostelAllocation),
    "Inventory": (models.Supplier, models.InventoryItem, models.StockMovement),
    "Campus operations": (models.Announcement, models.SchoolEvent, models.DisciplineIncident, models.StudentCertificate, models.VisitorEntry),
}
READ_ONLY = {
    "Admissions": (models.AcademicYear, models.Section),
    "Academics": (models.Staff,),
    "Finance": (models.Student, models.Enrollment, models.AcademicYear, models.Section),
    "Library": (models.Student,),
    "Transport": (models.Student, models.Staff, models.AcademicYear),
    "Hostel": (models.Student, models.AcademicYear),
    "Campus operations": (models.Student, models.Staff, models.Section),
}


class Command(BaseCommand):
    help = "Add ERP permissions to standard staff groups while preserving custom grants."

    @transaction.atomic
    def handle(self, *args, **options):
        for name, definitions in ROLES.items():
            group, _ = Group.objects.get_or_create(name=f"ERP · {name}")
            codes = [f"{action}_{model._meta.model_name}" for model in definitions for action in ("view", "add", "change")]
            codes.extend(f"view_{model._meta.model_name}" for model in READ_ONLY.get(name, ()))
            group.permissions.add(*Permission.objects.filter(content_type__app_label="erp", codename__in=codes))
        self.stdout.write(self.style.SUCCESS(f"Configured {len(ROLES)} ERP staff groups."))
