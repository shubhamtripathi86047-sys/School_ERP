from datetime import timedelta

from django import forms
from django.contrib import messages
from django.contrib.admin.views.decorators import staff_member_required
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_http_methods

from . import models


def assigned_classes(user):
    classes = models.TeachingAssignment.objects.select_related("staff", "section__grade", "subject", "year")
    return classes if user.is_superuser else classes.filter(staff__user=user, staff__role=models.Staff.Role.TEACHER)


def class_roster(assignment):
    return models.Enrollment.objects.filter(year=assignment.year, section=assignment.section).select_related(
        "student",
    ).order_by("student__name", "student__admission")


class CourseworkForm(forms.ModelForm):
    class Meta:
        model = models.Coursework
        fields = ["title", "term", "curriculum_unit", "due", "maximum", "instructions"]
        widgets = {"due": forms.DateInput(attrs={"type": "date"}), "instructions": forms.Textarea(attrs={"rows": 3})}

    def __init__(self, assignment, data=None):
        super().__init__(data=data, instance=models.Coursework(teaching_assignment=assignment))
        self.fields["term"].queryset = models.Term.objects.filter(year=assignment.year)
        self.fields["curriculum_unit"].queryset = models.CurriculumUnit.objects.filter(teaching_assignment=assignment)


class ScoreForm(forms.Form):
    status = forms.ChoiceField(choices=[("", "Unmarked"), *models.CourseworkScore.Status.choices], required=False)
    points = forms.DecimalField(max_digits=7, decimal_places=2, min_value=0, required=False)
    feedback = forms.CharField(max_length=250, required=False)

    def __init__(self, maximum, **kwargs):
        super().__init__(**kwargs)
        self.fields["points"].max_value = maximum
        self.fields["points"].widget.attrs["max"] = maximum
        self.maximum = maximum

    def clean(self):
        data = super().clean()
        points, status = data.get("points"), data.get("status")
        if status == models.CourseworkScore.Status.GRADED:
            if "points" not in self.errors and (points is None or points > self.maximum):
                self.add_error("points", f"Enter points from 0 to {self.maximum}.")
        elif points is not None:
            self.add_error("points", "Enter points only for a graded entry.")
        if not status and data.get("feedback"):
            self.add_error("status", "Choose a status to save feedback.")
        return data


class PeriodMarkForm(forms.Form):
    status = forms.ChoiceField(choices=[("", "Unmarked"), *models.Attendance.Status.choices], required=False)


def roster_rows(assignment, existing, request, form_class, **kwargs):
    records = {record.enrollment_id: record for record in existing}
    rows = []
    for enrollment in class_roster(assignment):
        previous = records.get(enrollment.pk)
        initial = {name: getattr(previous, name) for name in form_class.base_fields} if previous else {}
        prefix = f"student-{enrollment.pk}"
        data = request.POST if request.method == "POST" and f"{prefix}-status" in request.POST else None
        form = form_class(prefix=prefix, initial=initial, data=data, **kwargs)
        rows.append((enrollment, form))
    return rows


def save_roster(rows, model, **scope):
    bound = [(enrollment, form) for enrollment, form in rows if form.is_bound]
    if not all([form.is_valid() for _, form in bound]):
        return False
    for enrollment, form in bound:
        if form.cleaned_data["status"]:
            model.objects.update_or_create(enrollment=enrollment, **scope, defaults=form.cleaned_data)
        else:
            model.objects.filter(enrollment=enrollment, **scope).delete()
    return True


@staff_member_required
@never_cache
@require_GET
def classroom(request):
    classes = assigned_classes(request.user)
    if not request.user.is_superuser and not classes.exists():
        raise PermissionDenied
    return render(request, "classroom.html", {"assignments": classes})


@staff_member_required
@never_cache
@require_http_methods(["GET", "POST"])
def teaching_class(request, pk):
    assignment = get_object_or_404(assigned_classes(request.user), pk=pk)
    form = CourseworkForm(assignment, request.POST if request.method == "POST" else None)
    if request.method == "POST" and form.is_valid():
        item = form.save()
        messages.success(request, "Draft coursework created.")
        return redirect("coursework_gradebook", pk=item.pk)
    return render(request, "teaching_class.html", {
        "assignment": assignment, "form": form,
        "items": models.Coursework.objects.filter(teaching_assignment=assignment),
        "periods": models.TimetableEntry.objects.filter(assignment=assignment).select_related("classroom"),
        "roster": class_roster(assignment),
    })


@staff_member_required
@never_cache
@require_http_methods(["GET", "POST"])
def coursework_gradebook(request, pk):
    queryset = models.Coursework.objects.filter(teaching_assignment__in=assigned_classes(request.user)).select_related(
        "teaching_assignment__section__grade", "teaching_assignment__subject", "teaching_assignment__year",
    )
    with transaction.atomic():
        if request.method == "POST":
            # Lock the coursework row before reading or updating its marks.
            get_object_or_404(models.Coursework.objects.select_for_update().filter(
                teaching_assignment__in=assigned_classes(request.user),
            ), pk=pk)
        item = get_object_or_404(queryset, pk=pk)
        rows = roster_rows(item.teaching_assignment, item.scores.all(), request, ScoreForm, maximum=item.maximum)
        if request.method == "POST":
            action = request.POST.get("action")
            if action in ("publish", "unpublish"):
                item.published = action == "publish"
                item.save(update_fields=["published"])
                messages.success(request, "Coursework published." if item.published else "Coursework returned to draft.")
                return redirect("coursework_gradebook", pk=pk)
            if action == "scores" and save_roster(rows, models.CourseworkScore, coursework=item):
                messages.success(request, "Scores saved.")
                return redirect("coursework_gradebook", pk=pk)
    return render(request, "coursework_gradebook.html", {"item": item, "rows": rows})


class PeriodDateForm(forms.Form):
    day = forms.DateField(widget=forms.DateInput(attrs={"type": "date"}), input_formats=["%Y-%m-%d"])

    def __init__(self, period, data):
        super().__init__(data=data)
        self.period = period

    def clean_day(self):
        day = self.cleaned_data["day"]
        year = self.period.assignment.year
        if day.isoweekday() != self.period.weekday or not year.starts_on <= day <= year.ends_on:
            raise forms.ValidationError("Choose a date in this academic year on the period's weekday.")
        if day > timezone.localdate():
            raise forms.ValidationError("Attendance can be recorded for today or a past date.")
        return day


@staff_member_required
@never_cache
@require_http_methods(["GET", "POST"])
def period_register(request, pk):
    queryset = models.TimetableEntry.objects.filter(assignment__in=assigned_classes(request.user))
    with transaction.atomic():
        if request.method == "POST":
            queryset = queryset.select_for_update()
        period = get_object_or_404(queryset, pk=pk)
        reference_day = min(timezone.localdate(), period.assignment.year.ends_on)
        meeting_day = reference_day - timedelta(days=(reference_day.isoweekday() - period.weekday) % 7)
        day_form = PeriodDateForm(period, request.POST if request.method == "POST" else {
            "day": request.GET.get("day", meeting_day.isoformat()),
        })
        rows = []
        if day_form.is_valid():
            day = day_form.cleaned_data["day"]
            rows = roster_rows(
                period.assignment, models.PeriodAttendance.objects.filter(period=period, day=day),
                request, PeriodMarkForm,
            )
            if request.method == "POST" and save_roster(rows, models.PeriodAttendance, period=period, day=day):
                messages.success(request, "Period attendance saved.")
                return redirect(f"{request.path}?day={day.isoformat()}")
    return render(request, "period_register.html", {"period": period, "day_form": day_form, "rows": rows})
