import base64
import binascii
import json

from django.contrib.admin.views.decorators import staff_member_required
from django.core.cache import cache
from django.core.exceptions import PermissionDenied
from django.http import JsonResponse
from django.shortcuts import render
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_POST

from . import face_recognition as face
from .models import FaceProfile, Section, Student
from .views import record_by_id


MARK = "erp.mark_face_attendance"
ENROLL = ("erp.add_faceprofile", "erp.view_student")
REVOKE = ("erp.delete_faceprofile", "erp.view_student")
MAX_REQUEST_BYTES = face.MAX_FRAME_BYTES * 4 // 3 + 2048


@staff_member_required
@never_cache
@require_GET
def camera(request):
    can_mark = request.user.has_perm(MARK)
    can_enroll = request.user.has_perms(ENROLL)
    can_revoke = request.user.has_perms(REVOKE)
    if not (can_mark or can_enroll or can_revoke):
        raise PermissionDenied
    setup_error = ""
    try:
        face.configuration()
    except face.FaceError as error:
        setup_error = str(error)

    response = render(request, "face_attendance.html", {
        "can_mark": can_mark,
        "can_enroll": can_enroll,
        "can_revoke": can_revoke,
        "sections": Section.objects.select_related("grade") if can_mark else (),
        "students": Student.objects.select_related("section__grade", "face_profile") if can_enroll or can_revoke else (),
        "setup_error": setup_error,
        "today": timezone.localdate(),
    })
    response["Permissions-Policy"] = "camera=(self), microphone=()"
    return response


def payload(request):
    if request.content_type != "application/json":
        raise face.FaceError("Expected a camera request in JSON.", 415)
    size = request.META.get("CONTENT_LENGTH") or ""
    if not size.isascii() or not size.isdecimal() or len(size) > 6 or not 0 < int(size) <= MAX_REQUEST_BYTES:
        raise face.FaceError("The camera request size is invalid.", 413)
    try:
        data = json.loads(request.body)
    except (ValueError, UnicodeDecodeError) as error:
        raise face.FaceError("Invalid camera request.") from error
    if not isinstance(data, dict):
        raise face.FaceError("Invalid camera request.")
    return data


def frame_bytes(data):
    try:
        frame = base64.b64decode(data.get("frame", ""), validate=True)
    except (ValueError, TypeError, binascii.Error) as error:
        raise face.FaceError("Invalid camera frame.") from error
    if not 0 < len(frame) <= face.MAX_FRAME_BYTES:
        raise face.FaceError("The camera frame is empty or too large.")
    return frame


def response_error(error):
    return JsonResponse({"message": str(error)}, status=error.status)


@staff_member_required
@never_cache
@require_POST
def scan(request):
    if not request.user.has_perm(MARK):
        raise PermissionDenied
    if not cache.add(f"face-attendance-scan-{request.user.pk}", 1, 2):
        return JsonResponse({"message": "Wait a moment before trying again."}, status=429)
    try:
        data = payload(request)
        section = record_by_id(Section, data.get("section"))
        directory, crypto = face.configuration()
        created = face.check_in(face.extract_template(frame_bytes(data), directory), section.pk, crypto)
    except Section.DoesNotExist:
        return JsonResponse({"message": "Select a valid class section."}, status=400)
    except face.FaceError as error:
        return response_error(error)
    message = "Attendance marked Present for today." if created else "Attendance was already recorded for today."
    return JsonResponse({"message": message, "created": created})


@staff_member_required
@never_cache
@require_POST
def configure_profile(request):
    try:
        data = payload(request)
        action = data.get("action")
        if action == "revoke":
            if not request.user.has_perms(REVOKE):
                raise PermissionDenied
            student = record_by_id(Student, data.get("student"))
            FaceProfile.objects.filter(student=student).delete()
            return JsonResponse({"message": "Face profile removed. The student can still use manual attendance."})
        if action != "enroll":
            raise face.FaceError("Select a face profile action.")
        if not request.user.has_perms(ENROLL):
            raise PermissionDenied
        reference = data.get("consent_reference")
        if data.get("consent_confirmed") is not True or not isinstance(reference, str) or not 1 <= len(reference.strip()) <= 100:
            raise face.FaceError("Confirm verified guardian consent and enter its record reference.")
        student = record_by_id(Student, data.get("student"))
        directory, crypto = face.configuration()
        face.enroll(student, face.extract_template(frame_bytes(data), directory), reference.strip(), request.user, crypto)
    except Student.DoesNotExist:
        return JsonResponse({"message": "Select a valid student."}, status=400)
    except face.FaceError as error:
        return response_error(error)
    return JsonResponse({"message": "Face enrollment saved."})
