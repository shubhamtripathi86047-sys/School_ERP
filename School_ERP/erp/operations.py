import csv

from django.contrib import messages

from django.contrib.admin.views.decorators import staff_member_required
from django.contrib.auth.decorators import login_required, permission_required
from django.core.exceptions import PermissionDenied
from django.db.models import Q, Sum
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from . import models
from .forms import PublicAdmissionForm


MODULES = {
    "Admissions and academics": [
        models.AdmissionApplication, models.Student, models.Guardian, models.AcademicYear, models.Term,
        models.Grade, models.Section, models.Subject, models.Enrollment, models.TeachingAssignment, models.PortalAccess, models.ReenrollmentRequest,
    ],
    "Classes and assessments": [
        models.Classroom, models.TimetableEntry, models.Attendance, models.Homework,
        models.HomeworkSubmission, models.Exam, models.ExamResult, models.CurriculumUnit,
        models.Coursework, models.CourseworkScore, models.PeriodAttendance,
    ],
    "Family and student support": [models.FamilyRequest, models.StudentSupportPlan, models.SupportReview, models.CareerGoal],
    "Fees and finance": [models.FeePlan, models.FeeAssessment, models.FeeCharge, models.FeePayment, models.ExpenseCategory, models.Expense],
    "Staff and payroll": [models.Department, models.Staff, models.StaffEmployment, models.StaffAttendance, models.StaffLeave, models.PayrollRun, models.Payslip],
    "Library": [models.Book, models.BookCopy, models.BookLoan],
    "Transport": [models.TransportRoute, models.RouteStop, models.Vehicle, models.TransportAllocation],
    "Hostel": [models.Hostel, models.HostelRoom, models.HostelAllocation],
    "Inventory": [models.Supplier, models.InventoryItem, models.StockMovement],
    "Campus and records": [models.Announcement, models.SchoolEvent, models.DisciplineIncident, models.StudentCertificate, models.VisitorEntry],
}


def may_view(user, model):
    opts = model._meta
    return user.has_perm(f"{opts.app_label}.view_{opts.model_name}")


@staff_member_required
@require_GET
def modules(request):
    groups = {}
    for group, classes in MODULES.items():
        visible = []
        for model in classes:
            opts = model._meta
            if may_view(request.user, model) or request.user.has_perm(f"{opts.app_label}.change_{opts.model_name}"):
                visible.append((opts.verbose_name_plural.capitalize(), reverse(f"admin:{opts.app_label}_{opts.model_name}_changelist")))
        if visible:
            groups[group] = visible
    reports = [(key, title) for key, (title, model, _, _) in REPORTS.items() if may_view(request.user, model)]
    return render(request, "modules.html", {"groups": groups, "reports": reports})


@require_http_methods(["GET", "POST"])
def admissions(request):
    open_years = models.AcademicYear.objects.filter(admissions_open=True).exists()
    form = PublicAdmissionForm(request.POST if request.method == "POST" else None)
    if open_years and request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Application received.")
        return redirect("admissions")
    return render(request, "admissions.html", {"form": form, "open_years": open_years})


def portal_login(request):
    from django.contrib.auth.views import LoginView
    return LoginView.as_view(template_name="portal_login.html", next_page="portal")(request)


def available_homework(student):
    today = timezone.localdate()
    return models.Homework.objects.filter(
        assignment__section_id=student.section_id,
        assignment__year__starts_on__lte=today,
        assignment__year__ends_on__gte=today,
    ).select_related("assignment__subject").order_by("due", "id")


@never_cache
@login_required(login_url="portal_login")
@require_GET
def portal(request, student_id=None):
    links = models.PortalAccess.objects.filter(user=request.user).select_related("student__section__grade")
    if student_id is not None:
        link = get_object_or_404(links, student_id=student_id)
    else:
        link = links.order_by("student__name").first()
    context = {"links": links, "link": link}
    if link:
        student = link.student
        today = timezone.localdate()
        submissions = {row.homework_id: row for row in models.HomeworkSubmission.objects.filter(student=student)}
        context.update({
            "timetable": models.TimetableEntry.objects.filter(
                assignment__section_id=student.section_id, assignment__year__starts_on__lte=today,
                assignment__year__ends_on__gte=today,
            ).select_related("assignment__subject", "classroom"),
            "homework": [(item, submissions.get(item.pk), item.due >= today) for item in available_homework(student)],
            "attendance": models.Attendance.objects.filter(student=student).order_by("-day")[:30],
            "exams": models.Exam.objects.filter(section=student.section, day__gte=today).select_related("subject"),
            "results": models.ExamResult.objects.filter(student=student, published=True).select_related("exam__subject").order_by("-exam__day"),
            "fees": models.FeeCharge.objects.filter(student=student).select_related("payment"),
            "announcements": models.Announcement.objects.filter(published=True).filter(
                Q(section=student.section) | Q(section__isnull=True),
            ).order_by("-created_at")[:10],
            "events": models.SchoolEvent.objects.filter(day__gte=today).order_by("day")[:10],
            "loans": models.BookLoan.objects.filter(borrower=student, returned__isnull=True).select_related("copy__book"),
            "transport": models.TransportAllocation.objects.filter(student=student, year__starts_on__lte=today, year__ends_on__gte=today).select_related("stop__route", "vehicle").first(),
            "hostel": models.HostelAllocation.objects.filter(student=student, year__starts_on__lte=today, year__ends_on__gte=today).select_related("room__hostel").first(),
        })
    return render(request, "portal.html", context)


@login_required(login_url="portal_login")
@require_POST
def submit_homework(request, student_id, homework_id):
    link = get_object_or_404(models.PortalAccess.objects.select_related("student"), user=request.user, student_id=student_id)
    if link.relationship != "student":
        raise PermissionDenied
    homework = get_object_or_404(available_homework(link.student), pk=homework_id)
    response = request.POST.get("response", "").strip()
    if homework.due < timezone.localdate():
        messages.error(request, "The submission deadline has passed.")
    elif not response or len(response) > 5000:
        messages.error(request, "Enter a response between 1 and 5,000 characters.")
    else:
        models.HomeworkSubmission.objects.update_or_create(student=link.student, homework=homework, defaults={"response": response})
        messages.success(request, "Homework submitted.")
    return redirect("portal_student", student_id=student_id)


def attendance_rows():
    return models.Attendance.objects.order_by("-day").values_list("day", "student__admission", "status").iterator()


def fee_rows():
    return models.FeeCharge.objects.values_list("student__admission", "title", "due", "amount", "payment__paid_at").iterator()


def result_rows():
    return models.ExamResult.objects.values_list("student__admission", "exam__title", "marks", "exam__maximum_marks", "published").iterator()


def inventory_rows():
    return models.InventoryItem.objects.annotate(balance=Sum("movements__quantity", default=0)).values_list("sku", "name", "balance", "reorder_level").iterator()


REPORTS = {
    "attendance": ("Attendance", models.Attendance, ("Date", "Admission", "Status"), attendance_rows),
    "fees": ("Fee ledger", models.FeeCharge, ("Admission", "Charge", "Due", "Paise", "Paid at"), fee_rows),
    "results": ("Exam results", models.ExamResult, ("Admission", "Exam", "Marks", "Maximum", "Published"), result_rows),
    "inventory": ("Stock balances", models.InventoryItem, ("SKU", "Item", "Balance", "Reorder level"), inventory_rows),
}


def csv_cell(value):
    if isinstance(value, str) and (value.startswith(("\t", "\n", "\r")) or value.lstrip().startswith(("=", "+", "-", "@"))):
        return "'" + value
    return value


@staff_member_required
@never_cache
@require_GET
def export_report(request, key):
    from django.http import Http404
    if key not in REPORTS:
        raise Http404
    _, model, headers, rows = REPORTS[key]
    if not may_view(request.user, model):
        raise PermissionDenied
    response = HttpResponse(content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = f'attachment; filename="{key}.csv"'
    writer = csv.writer(response)
    writer.writerow(headers)
    for row in rows():
        writer.writerow(map(csv_cell, row))
    return response


@staff_member_required
@permission_required("erp.view_studentcertificate", raise_exception=True)
@never_cache
@require_GET
def certificate(request, pk):
    issued = get_object_or_404(models.StudentCertificate.objects.select_related("student__section__grade"), pk=pk)
    return render(request, "certificate.html", {"certificate": issued})


