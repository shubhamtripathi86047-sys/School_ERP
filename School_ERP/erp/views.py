from datetime import date
import json

from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.admin.views.decorators import staff_member_required
from django.contrib.auth.decorators import login_required
from django.db import IntegrityError, transaction
from django.core.exceptions import PermissionDenied
from django.views.decorators.cache import never_cache
from django.http import JsonResponse
from django.shortcuts import redirect, render
from django.urls import reverse
from django.views.decorators.http import require_GET, require_POST, require_http_methods
from django.views.decorators.debug import sensitive_post_parameters

from .forms import AccountCreationForm

from .models import Attendance, Exam, FeeCharge, FeePayment, Grade, Guardian, Section, Student, Subject


DASHBOARD_PERMISSIONS = (
    "erp.view_student", "erp.view_guardian", "erp.view_attendance",
    "erp.view_feecharge", "erp.view_feepayment", "erp.view_exam",
)


class InputError(ValueError):
    pass


def field(data, name, optional=False):
    value = data.get(name)
    value = value.strip() if isinstance(value, str) else ""
    if len(value) > 100 or (not value and not optional):
        raise InputError(f"Check the {name} field.")
    return value


def day_value(value):
    try:
        result = date.fromisoformat(value)
        if result.isoformat() == value:
            return result
    except (ValueError, TypeError):
        pass
    raise InputError("Enter a valid date.")


def section_for(label):
    grade, _, section = label.partition(" ")
    grade_object, _ = Grade.objects.get_or_create(name=grade)
    return Section.objects.get_or_create(grade=grade_object, name=section.strip())[0]


def record_by_id(model, value):
    if type(value) is not int or not 0 < value <= 2**63 - 1:
        raise model.DoesNotExist
    return model.objects.get(pk=value)


@never_cache
@require_GET
def sign_in(request):
    return render(request, "sign_in.html")


@never_cache
@require_GET
def public_home(request):
    return render(request, "public_home.html")


@never_cache
@require_GET
def home(request):
    if not request.user.is_authenticated:
        return public_home(request)
    if not request.user.is_staff:
        return redirect("portal")
    if not request.user.has_perms(DASHBOARD_PERMISSIONS):
        return redirect("modules")
    return render(request, "index.html")


@staff_member_required
@never_cache
@require_GET
def records(request):
    if not request.user.has_perms(DASHBOARD_PERMISSIONS):
        raise PermissionDenied
    try:
        day = day_value(request.GET.get("day"))
    except InputError as error:
        return JsonResponse({"error": str(error)}, status=400)
    students = Student.objects.select_related("section__grade", "guardian")
    fees = FeeCharge.objects.select_related("payment")
    exams = Exam.objects.select_related("section__grade", "subject")
    return JsonResponse({
        "students": [
            {"id": student.pk, "name": student.name, "admission": student.admission,
             "record_url": reverse("student_record", args=[student.pk]),
             "grade": str(student.section), "guardian": getattr(getattr(student, "guardian", None), "name", ""),
             "phone": getattr(getattr(student, "guardian", None), "phone", "")}
            for student in students
        ],
        "attendance": list(Attendance.objects.filter(day=day).values("student", "status", "source")),
        "fees": [
            {"id": fee.pk, "student": fee.student_id, "title": fee.title,
             "amount": fee.amount, "due": fee.due, "paid": hasattr(fee, "payment")}
            for fee in fees
        ],
        "exams": [
            {"id": exam.pk, "title": exam.title, "grade": str(exam.section),
             "subject": exam.subject.name, "day": exam.day}
            for exam in exams
        ],
    })


def save_student(data):
    values = {
        "name": field(data, "name"),
        "admission": field(data, "admission").upper(),
        "section": section_for(field(data, "grade")),
    }
    student_id = data.get("id")
    duplicates = Student.objects.filter(admission=values["admission"])
    if type(student_id) is int and 0 < student_id <= 2**63 - 1:
        duplicates = duplicates.exclude(pk=student_id)
    if duplicates.exists():
        raise IntegrityError
    if student_id is None:
        student = Student.objects.create(**values)
    else:
        student = record_by_id(Student, student_id)
        for key, value in values.items():
            setattr(student, key, value)
        student.save(update_fields=values)
    Guardian.objects.update_or_create(student=student, defaults={
        "name": field(data, "guardian"), "phone": field(data, "phone", optional=True),
    })


def save_attendance(data):
    day = day_value(data.get("day"))
    entries = data.get("entries")
    if not isinstance(entries, list):
        raise InputError("Invalid attendance entries.")
    for entry in entries:
        if not isinstance(entry, dict) or entry.get("status") not in Attendance.Status.values:
            raise InputError("Invalid attendance status.")
        student = record_by_id(Student, entry.get("student"))
        record, created = Attendance.objects.select_for_update().get_or_create(
            student=student, day=day, defaults={"status": entry["status"]},
        )
        if not created and record.status != entry["status"]:
            record.status = entry["status"]
            record.source = Attendance.Source.MANUAL
            record.save(update_fields=["status", "source"])


def save_fee(data):
    student = record_by_id(Student, data.get("student"))
    amount = data.get("amount")
    if type(amount) is not int or not 1 <= amount <= 100_000_000:
        raise InputError("Enter a valid fee amount.")
    FeeCharge.objects.create(student=student, title=field(data, "title"), amount=amount, due=day_value(data.get("due")))


def save_payment(data):
    charge = record_by_id(FeeCharge, data.get("id"))
    FeePayment.objects.get_or_create(charge=charge)


def save_exam(data):
    subject, _ = Subject.objects.get_or_create(name=field(data, "subject"))
    Exam.objects.create(title=field(data, "title"), section=section_for(field(data, "grade")),
                        subject=subject, day=day_value(data.get("day")))


@staff_member_required
@require_POST
def write_record(request, operation):
    if request.content_type != "application/json":
        return JsonResponse({"error": "Expected JSON."}, status=415)
    try:
        data = json.loads(request.body)
        if not isinstance(data, dict):
            raise InputError("Expected a JSON object.")
        permissions = WRITE_PERMISSIONS.get(operation)
        if operation is save_student:
            action = "add" if data.get("id") is None else "change"
            permissions = (f"erp.{action}_student", "erp.add_guardian", "erp.change_guardian",
                           "erp.add_grade", "erp.add_section")
        if not request.user.has_perms(permissions):
            return JsonResponse({"error": "Your account cannot make this change."}, status=403)
        with transaction.atomic():
            operation(data)
    except (InputError, json.JSONDecodeError, UnicodeDecodeError) as error:
        return JsonResponse({"error": str(error)}, status=400)
    except (Student.DoesNotExist, FeeCharge.DoesNotExist):
        return JsonResponse({"error": "Record not found."}, status=404)
    except IntegrityError:
        message = "Admission number already exists." if operation is save_student else "Record conflicts with existing data."
        return JsonResponse({"error": message}, status=409)
    return JsonResponse({"ok": True})



WRITE_PERMISSIONS = {
    save_attendance: ("erp.add_attendance", "erp.change_attendance", "erp.view_student"),
    save_fee: ("erp.add_feecharge", "erp.view_student"),
    save_payment: ("erp.add_feepayment", "erp.view_feecharge"),
    save_exam: ("erp.add_exam", "erp.add_subject", "erp.add_grade", "erp.add_section"),
}


@sensitive_post_parameters("password1", "password2")
@login_required(login_url="staff_login")
@never_cache
@require_http_methods(["GET", "POST"])
def create_account(request):
    if not request.user.is_staff or not request.user.is_superuser:
        raise PermissionDenied
    form = AccountCreationForm(request.POST if request.method == "POST" else None)
    if request.method == "POST" and form.is_valid():
        try:
            user = form.create_account(request.user)
        except IntegrityError:
            if not get_user_model().objects.filter(username__iexact=form.cleaned_data["username"]).exists():
                raise
            form.add_error("username", "This User ID is already in use.")
        else:
            messages.success(request, f"Account created for {user.get_username()}.")
            return redirect("create_account")
    return render(request, "create_account.html", {"form": form})
