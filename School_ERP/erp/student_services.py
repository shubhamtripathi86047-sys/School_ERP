from datetime import timedelta
from decimal import Decimal

from django import forms
from django.contrib import messages
from django.contrib.admin.views.decorators import staff_member_required
from django.contrib.auth.decorators import login_required, permission_required
from django.core.exceptions import PermissionDenied
from django.db.models import Count, Exists, OuterRef, Prefetch, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_POST

from . import models


class FamilyRequestForm(forms.ModelForm):
    class Meta:
        model = models.FamilyRequest
        fields = ["subject", "message"]
        widgets = {"message": forms.Textarea(attrs={"rows": 3})}


class CareerGoalForm(forms.ModelForm):
    class Meta:
        model = models.CareerGoal
        fields = ["title", "pathway", "next_step", "target_date"]
        widgets = {"next_step": forms.Textarea(attrs={"rows": 3}), "target_date": forms.DateInput(attrs={"type": "date"})}


def progress_data(student):
    enrollments = student.enrollment_set.all()
    classes = models.TeachingAssignment.objects.filter(Exists(enrollments.filter(
        year_id=OuterRef("year_id"), section_id=OuterRef("section_id"),
    )))
    scores = models.CourseworkScore.objects.filter(enrollment__in=enrollments, coursework__published=True).select_related(
        "coursework__teaching_assignment__subject", "coursework__teaching_assignment__year", "coursework__term",
    ).order_by("-coursework__due", "-id")
    groups = {}
    for score in scores:
        if score.status == models.CourseworkScore.Status.EXCUSED:
            continue
        item = score.coursework
        assignment = item.teaching_assignment
        key = (assignment.pk, item.term_id)
        summary = groups.setdefault(key, {
            "subject": assignment.subject, "year": assignment.year, "term": item.term,
            "possible": Decimal(0), "points": Decimal(0),
        })
        summary["possible"] += item.maximum
        summary["points"] += score.points or Decimal(0)
    for summary in groups.values():
        summary["percentage"] = (100 * summary["points"] / summary["possible"]).quantize(Decimal("0.1"))
    units = models.CurriculumUnit.objects.filter(
        published=True,
        teaching_assignment__section_id=student.section_id,
        teaching_assignment__year__starts_on__lte=timezone.localdate(),
        teaching_assignment__year__ends_on__gte=timezone.localdate(),
    ).select_related("teaching_assignment__subject")
    period_attendance = models.PeriodAttendance.objects.filter(enrollment__in=enrollments).select_related(
        "period__assignment__subject",
    ).order_by("-day", "-id")[:30]
    items = models.Coursework.objects.filter(published=True, teaching_assignment__in=classes).select_related(
        "teaching_assignment__subject",
    ).prefetch_related(Prefetch("scores", queryset=models.CourseworkScore.objects.filter(
        enrollment__in=enrollments,
    ), to_attr="student_scores"))
    published_work = [(item, next(iter(item.student_scores), None)) for item in items]
    return published_work, groups.values(), units, period_attendance


@login_required(login_url="portal_login")
@never_cache
@require_GET
def student_progress(request, student_id):
    link = get_object_or_404(models.PortalAccess.objects.select_related("student__section__grade"), user=request.user, student_id=student_id)
    student = link.student
    scores, averages, units, period_attendance = progress_data(student)
    current = student.enrollment_set.select_related("year", "section__grade").order_by("-year__starts_on", "-pk").first()
    years = models.AcademicYear.objects.filter(admissions_open=True, starts_on__gt=current.year.ends_on) if current else models.AcademicYear.objects.none()
    return render(request, "student_progress.html", {
        "link": link, "scores": scores, "averages": averages, "units": units, "period_attendance": period_attendance,
        "family_form": FamilyRequestForm(), "career_form": CareerGoalForm(), "years": years,
        "requests": models.FamilyRequest.objects.filter(student=student, sender=request.user).order_by("-submitted_at"),
        "enrollment_requests": models.ReenrollmentRequest.objects.filter(enrollment__student=student, requested_by=request.user).select_related("target_year").order_by("-submitted_at"),
        "career_goals": models.CareerGoal.objects.filter(student=student).order_by("completed", "target_date", "pk"),
    })


@login_required(login_url="portal_login")
@require_POST
def student_progress_action(request, student_id):
    link = get_object_or_404(models.PortalAccess, user=request.user, student_id=student_id)
    action = request.POST.get("action")
    if action == "contact":
        form = FamilyRequestForm(request.POST, instance=models.FamilyRequest(student_id=student_id, sender=request.user))
        success = "Message sent to the school office."
    elif action == "career" and link.relationship == "student":
        form = CareerGoalForm(request.POST, instance=models.CareerGoal(student_id=student_id))
        success = "Career goal saved."
    elif action == "reenroll" and link.relationship == "guardian":
        current = link.student.enrollment_set.select_related("year").order_by("-year__starts_on", "-pk").first()
        if current is None:
            messages.error(request, "There is no existing enrollment. Contact the school office.")
        else:
            available = models.AcademicYear.objects.filter(admissions_open=True, starts_on__gt=current.year.ends_on)
            year = forms.ModelChoiceField(queryset=available)
            try:
                target = year.clean(request.POST.get("year"))
            except forms.ValidationError:
                messages.error(request, "Select a year currently open for enrollment.")
            else:
                _, created = models.ReenrollmentRequest.objects.get_or_create(
                    enrollment=current, target_year=target, defaults={"requested_by": request.user},
                )
                messages.success(request, "Re-enrollment request sent." if created else "A request is already on file for that year.")
        return redirect("student_progress", student_id=student_id)
    else:
        raise PermissionDenied
    if form.is_valid():
        form.save()
        messages.success(request, success)
    else:
        for errors in form.errors.values():
            for error in errors:
                messages.error(request, error)
    return redirect("student_progress", student_id=student_id)


@staff_member_required
@permission_required("erp.view_student", raise_exception=True)
@never_cache
@require_GET
def student_record(request, pk):
    student = get_object_or_404(models.Student.objects.select_related("section__grade"), pk=pk)
    enrollments = student.enrollment_set.select_related("year", "section__grade").order_by("-year__starts_on") if request.user.has_perm("erp.view_enrollment") else ()
    guardian = getattr(student, "guardian", None) if request.user.has_perm("erp.view_guardian") else None
    attendance = models.Attendance.objects.filter(student=student).order_by("-day")[:30] if request.user.has_perm("erp.view_attendance") else ()
    return render(request, "student_record.html", {
        "student": student, "enrollments": enrollments, "guardian": guardian, "attendance": attendance,
    })


@staff_member_required
@permission_required(("erp.view_student", "erp.view_attendance"), raise_exception=True)
@never_cache
@require_GET
def attendance_watch(request):
    end = timezone.localdate()
    start = end - timedelta(days=29)
    rows = (
        models.Attendance.objects.filter(day__range=(start, end))
        .values("student_id", "student__name", "student__admission", "student__section__grade__name", "student__section__name")
        .annotate(total=Count("pk"), attended=Count("pk", filter=Q(status__in=[models.Attendance.Status.PRESENT, models.Attendance.Status.LATE])))
        .filter(total__gte=5)
    )
    flagged = [(row, round(100 * row["attended"] / row["total"], 1)) for row in rows if 4 * row["attended"] < 3 * row["total"]]
    flagged.sort(key=lambda result: (result[1], result[0]["student__name"]))
    return render(request, "attendance_watch.html", {"flagged": flagged, "start": start, "end": end})
