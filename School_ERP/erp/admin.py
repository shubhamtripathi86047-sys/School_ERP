from django.contrib import admin, messages
from django.db import IntegrityError
from django.db.models import Sum
from django.utils import timezone

from . import models, services

admin.site.site_header = "School ERP Administration"
admin.site.site_title = "School ERP"
admin.site.index_title = "School records"


@admin.register(models.Student)
class StudentAdmin(admin.ModelAdmin):
    list_display = ("name", "admission", "section")
    search_fields = ("name", "admission")
    list_filter = ("section",)


@admin.register(models.AdmissionApplication)
class AdmissionAdmin(admin.ModelAdmin):
    list_display = ("applicant", "year", "section", "status", "submitted_at")
    list_filter = ("status", "year", "section")
    search_fields = ("applicant", "guardian_name", "phone")
    readonly_fields = ("student",)
    actions = ("enroll",)

    def get_readonly_fields(self, request, obj=None):
        return ("student", "status") if obj and obj.student_id else self.readonly_fields

    def formfield_for_choice_field(self, db_field, request, **kwargs):
        if db_field.name == "status":
            kwargs["choices"] = [choice for choice in db_field.choices if choice[0] != models.AdmissionApplication.Status.ENROLLED]
        return super().formfield_for_choice_field(db_field, request, **kwargs)

    @admin.action(description="Enroll accepted applicants", permissions=["enroll"])
    def enroll(self, request, queryset):
        enrolled = 0
        conflicts = 0
        for application_id in queryset.values_list("pk", flat=True):
            try:
                enrolled += services.enroll_application(application_id)
            except IntegrityError:
                conflicts += 1
        self.message_user(request, f"Enrolled {enrolled} accepted applicants.")
        if conflicts:
            self.message_user(request, f"{conflicts} admission numbers conflict with existing students.", messages.ERROR)

    def has_enroll_permission(self, request):
        return request.user.has_perms(["erp.change_admissionapplication", "erp.add_student", "erp.add_guardian", "erp.add_enrollment"])


@admin.register(models.FeePlan)
class FeePlanAdmin(admin.ModelAdmin):
    list_display = ("title", "year", "section", "amount", "due")
    list_filter = ("year", "section")
    actions = ("assess",)

    @admin.action(description="Generate charges for enrolled students", permissions=["assess"])
    def assess(self, request, queryset):
        total = sum(services.assess_fee_plan(pk) for pk in queryset.values_list("pk", flat=True))
        self.message_user(request, f"Generated {total} fee charges.")

    def has_assess_permission(self, request):
        return request.user.has_perms(["erp.change_feeplan", "erp.add_feecharge", "erp.add_feeassessment", "erp.view_enrollment"])


@admin.register(models.BookLoan)
class LoanAdmin(admin.ModelAdmin):
    list_display = ("copy", "borrower", "issued", "due", "returned")
    list_filter = ("returned", "due")
    search_fields = ("copy__barcode", "copy__book__title", "borrower__name", "borrower__admission")
    actions = ("return_copies",)

    @admin.action(description="Mark selected loans returned today", permissions=["change"])
    def return_copies(self, request, queryset):
        today = timezone.localdate()
        count = queryset.filter(returned__isnull=True, issued__lte=today).update(returned=today, active_copy=None)
        self.message_user(request, f"Returned {count} copies.")


@admin.register(models.InventoryItem)
class InventoryAdmin(admin.ModelAdmin):
    list_display = ("sku", "name", "balance", "reorder_level", "needs_reorder")
    search_fields = ("sku", "name")

    def get_queryset(self, request):
        return super().get_queryset(request).annotate(stock_balance=Sum("movements__quantity", default=0))

    @admin.display(ordering="stock_balance")
    def balance(self, obj):
        return obj.stock_balance

    @admin.display(boolean=True)
    def needs_reorder(self, obj):
        return obj.stock_balance <= obj.reorder_level


@admin.register(models.VisitorEntry)
class VisitorAdmin(admin.ModelAdmin):
    list_display = ("visitor", "purpose", "host", "entered_at", "exited_at")
    search_fields = ("visitor", "purpose")
    actions = ("check_out",)

    @admin.action(description="Record departure now", permissions=["change"])
    def check_out(self, request, queryset):
        count = queryset.filter(exited_at__isnull=True).update(exited_at=timezone.now())
        self.message_user(request, f"Checked out {count} visitors.")


@admin.register(models.StudentCertificate)
class CertificateAdmin(admin.ModelAdmin):
    list_display = ("number", "student", "kind", "issued", "print_link")
    search_fields = ("number", "student__name", "student__admission")

    @admin.display(description="Print")
    def print_link(self, obj):
        from django.urls import reverse
        from django.utils.html import format_html
        return format_html('<a href="{}">Open certificate</a>', reverse("certificate", args=[obj.pk]))


@admin.register(models.Attendance)
class AttendanceAdmin(admin.ModelAdmin):
    list_display = ("student", "day", "status", "source")
    list_filter = ("day", "status")
    search_fields = ("student__name", "student__admission")


@admin.register(models.ExamResult)
class ResultAdmin(admin.ModelAdmin):
    list_display = ("student", "exam", "marks", "published")
    list_filter = ("published", "exam")
    actions = ("publish",)

    @admin.action(description="Publish selected results to the portal", permissions=["change"])
    def publish(self, request, queryset):
        count = queryset.update(published=True)
        self.message_user(request, f"Published {count} results.")


@admin.register(models.FeeAssessment)
class FeeAssessmentAdmin(admin.ModelAdmin):
    list_display = ("plan", "student", "charge")

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


admin.site.register([
    models.AcademicYear, models.Grade, models.Section, models.Subject,
    models.Guardian, models.Enrollment, models.TeachingAssignment, models.FeePayment,
    models.FeeCharge, models.Exam, models.Term, models.PortalAccess, models.Classroom,
    models.TimetableEntry, models.Homework, models.HomeworkSubmission, models.ExpenseCategory,
    models.Expense, models.Department, models.StaffEmployment, models.StaffLeave, models.Payslip,
    models.Book, models.BookCopy, models.TransportRoute, models.Vehicle, models.RouteStop,
    models.TransportAllocation, models.Hostel, models.HostelRoom, models.HostelAllocation,
    models.Supplier, models.StockMovement, models.Announcement, models.SchoolEvent, models.DisciplineIncident,
])

@admin.register(models.StaffAttendance)
class StaffAttendanceAdmin(admin.ModelAdmin):
    list_display = ("staff", "day", "status")
    list_filter = ("status", "day")
    search_fields = ("staff__name", "staff__employee_number")


@admin.register(models.PayrollRun)
class PayrollRunAdmin(admin.ModelAdmin):
    actions = ("prepare",)

    @admin.action(description="Create monthly payslips", permissions=["prepare"])
    def prepare(self, request, queryset):
        count = sum(services.prepare_payroll(pk) for pk in queryset.values_list("pk", flat=True))
        self.message_user(request, f"Created {count} payslips.")

    def has_prepare_permission(self, request):
        return request.user.has_perms(["erp.change_payrollrun", "erp.view_staffemployment", "erp.add_payslip"])


@admin.register(models.ReenrollmentRequest)
class ReenrollmentAdmin(admin.ModelAdmin):
    list_display = ("enrollment", "target_year", "target_section", "status", "submitted_at")
    list_filter = ("target_year", "status")
    readonly_fields = ("enrollment", "target_year", "requested_by", "status", "submitted_at")
    actions = ("approve_requests", "decline_requests")

    def has_add_permission(self, request):
        return False

    def get_readonly_fields(self, request, obj=None):
        if obj and obj.status != "pending":
            return (*self.readonly_fields, "target_section")
        return self.readonly_fields

    @admin.action(description="Approve and create enrollment", permissions=["approve"])
    def approve_requests(self, request, queryset):
        count = sum(services.approve_reenrollment(pk) for pk in queryset.values_list("pk", flat=True))
        self.message_user(request, f"Approved {count} requests. Pending requests need a valid target section and year.")

    def has_approve_permission(self, request):
        return request.user.has_perms(["erp.change_reenrollmentrequest", "erp.add_enrollment", "erp.change_student"])

    @admin.action(description="Decline pending requests", permissions=["change"])
    def decline_requests(self, request, queryset):
        count = queryset.filter(status="pending").update(status="declined")
        self.message_user(request, f"Declined {count} requests.")


@admin.register(models.FamilyRequest)
class FamilyRequestAdmin(admin.ModelAdmin):
    list_display = ("subject", "student", "submitted_at", "closed")
    list_filter = ("closed",)
    readonly_fields = ("sender", "student", "subject", "message", "submitted_at")

    def has_add_permission(self, request):
        return False


@admin.register(models.Coursework)
class CourseworkAdmin(admin.ModelAdmin):
    list_display = ("title", "teaching_assignment", "due", "maximum", "published")
    list_filter = ("published", "term")

    def get_readonly_fields(self, request, obj=None):
        return ("teaching_assignment", "maximum") if obj and obj.scores.exists() else ()


admin.site.register([
    models.CurriculumUnit, models.CourseworkScore, models.PeriodAttendance,
    models.StudentSupportPlan, models.SupportReview, models.CareerGoal,
])

@admin.register(models.Staff)
class StaffAdmin(admin.ModelAdmin):
    list_display = ("name", "employee_number", "role", "user")
    list_filter = ("role",)
    search_fields = ("name", "employee_number")

    def get_readonly_fields(self, request, obj=None):
        return () if request.user.is_superuser else ("user",)
