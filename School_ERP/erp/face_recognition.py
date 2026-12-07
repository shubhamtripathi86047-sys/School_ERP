from datetime import timedelta
from functools import lru_cache
from io import BytesIO
from pathlib import Path
import struct
from threading import Lock

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from .models import Attendance, FaceProfile, Section, Student


DETECTOR_FILE = "face_detection_yunet_2023mar.onnx"
RECOGNIZER_FILE = "face_recognition_sface_2021dec.onnx"
LOCAL_CONFIG = settings.BASE_DIR / "data" / "face-attendance"
MAX_FRAME_BYTES = 350_000
MIN_SIMILARITY = 0.55
MIN_MARGIN = 0.10
TEMPLATE_SIZE = 128
TEMPLATE_FORMAT = struct.Struct(f"<Q{TEMPLATE_SIZE}f")
CONSENT_VALIDITY = timedelta(days=365)


class FaceError(Exception):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


@lru_cache(maxsize=4)
def cipher(key):
    from cryptography.fernet import Fernet
    return Fernet(key)


def configuration():
    if not settings.FACE_ATTENDANCE_ENABLED:
        raise FaceError("Face attendance is disabled. Use the manual register.", 503)
    if settings.FACE_ATTENDANCE_KEY:
        key = settings.FACE_ATTENDANCE_KEY.encode("utf-8")
    elif settings.DEBUG:
        try:
            key = (LOCAL_CONFIG / "encryption.key").read_bytes().strip()
        except OSError:
            key = b""
    else:
        key = b""
    directory = Path(settings.FACE_ATTENDANCE_MODEL_DIR)
    try:
        import cv2  # noqa: F401
        import PIL  # noqa: F401
        crypto = cipher(key)
    except (ImportError, ValueError, UnicodeError) as error:
        raise FaceError("Face attendance setup is incomplete. Use the manual register.", 503) from error
    if not all((directory / name).is_file() for name in (DETECTOR_FILE, RECOGNIZER_FILE)):
        raise FaceError("Face attendance models are missing. Use the manual register.", 503)
    return directory, crypto


@lru_cache(maxsize=2)
def models(directory):
    import cv2
    try:
        detector = cv2.FaceDetectorYN.create(str(directory / DETECTOR_FILE), "", (640, 480), 0.88, 0.3, 500)
        recognizer = cv2.FaceRecognizerSF.create(str(directory / RECOGNIZER_FILE), "")
    except cv2.error as error:
        raise FaceError("Face recognition could not start. Use the manual register.", 503) from error
    return detector, recognizer, Lock()


def extract_template(frame, directory):
    import cv2
    import numpy as np
    from PIL import Image, UnidentifiedImageError

    try:
        with Image.open(BytesIO(frame), formats=["JPEG"]) as image:
            if not 240 <= image.width <= 640 or not 180 <= image.height <= 640:
                raise FaceError("Use a camera image between 240×180 and 640×640 pixels.")
            pixels = cv2.cvtColor(np.asarray(image.convert("RGB")), cv2.COLOR_RGB2BGR)
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError) as error:
        raise FaceError("The camera frame could not be read. Try again.") from error

    detector, recognizer, lock = models(directory)
    try:
        with lock:
            detector.setInputSize((pixels.shape[1], pixels.shape[0]))
            _, faces = detector.detect(pixels)
            if faces is None:
                raise FaceError("No clear face found. Face the camera in good lighting.")
            if len(faces) != 1:
                raise FaceError("Only one student should be in the camera frame.")
            if min(faces[0][2:4]) < 90:
                raise FaceError("Move closer to the camera and try again.")
            aligned = recognizer.alignCrop(pixels, faces[0])
            vector = recognizer.feature(aligned).ravel()
    except cv2.error as error:
        raise FaceError("The camera frame could not be analyzed. Try again.") from error
    length = np.linalg.norm(vector)
    if len(vector) != TEMPLATE_SIZE or not np.isfinite(length) or length <= 0:
        raise FaceError("The face could not be analyzed. Try again.")
    return tuple(float(component) for component in vector / length)


def similarity(a, b):
    return sum(left * right for left, right in zip(a, b, strict=True))


def profiles_in(section_id, today):
    return FaceProfile.objects.filter(student__section_id=section_id, expires_on__gte=today)


def scores(vector, profiles, crypto):
    from cryptography.fernet import InvalidToken

    for profile in profiles.iterator():
        try:
            owner, *saved = TEMPLATE_FORMAT.unpack(crypto.decrypt(bytes(profile.template)))
        except (InvalidToken, struct.error) as error:
            raise FaceError("Stored face profiles could not be verified. Use the manual register.", 503) from error
        if owner != profile.student_id:
            raise FaceError("Stored face profiles could not be verified. Use the manual register.", 503)
        yield similarity(vector, saved), profile


def select_match(vector, profiles, crypto):
    ranked = sorted(scores(vector, profiles, crypto), key=lambda candidate: candidate[0], reverse=True)
    if not ranked or ranked[0][0] < MIN_SIMILARITY:
        raise FaceError("No confident match in this section. Try again or ask staff to mark attendance.", 422)
    if len(ranked) > 1 and ranked[0][0] - ranked[1][0] < MIN_MARGIN:
        raise FaceError("The match is ambiguous. Ask staff to mark attendance.", 422)
    return ranked[0][1]


def enroll(student, vector, reference, user, crypto):
    with transaction.atomic():
        Section.objects.select_for_update().get(pk=student.section_id)
        today = timezone.localdate()
        peers = profiles_in(student.section_id, today).exclude(student=student)
        if any(score >= MIN_SIMILARITY for score, _ in scores(vector, peers, crypto)):
            raise FaceError("This face may already be enrolled in the section. Ask an administrator to review.", 409)
        FaceProfile.objects.update_or_create(student=student, defaults={
            "template": crypto.encrypt(TEMPLATE_FORMAT.pack(student.pk, *vector)),
            "consent_reference": reference,
            "enrolled_by": user,
            "expires_on": today + CONSENT_VALIDITY,
        })


def check_in(vector, section_id, crypto):
    day = timezone.localdate()
    candidates = profiles_in(section_id, day)
    match = select_match(vector, candidates, crypto)
    with transaction.atomic():
        # Recheck the profile while writing so a revoked or replaced template cannot mark attendance.
        profile = FaceProfile.objects.select_for_update().filter(pk=match.pk, expires_on__gte=day).first()
        if profile is None or profile.template != match.template or not Student.objects.filter(
            pk=profile.student_id, section_id=section_id,
        ).exists():
            raise FaceError("The enrollment changed. Ask staff to mark attendance.", 409)
        record, created = Attendance.objects.select_for_update().get_or_create(
            student_id=profile.student_id, day=day,
            defaults={"status": Attendance.Status.PRESENT, "source": Attendance.Source.FACE},
        )
        if record.status == Attendance.Status.ABSENT:
            raise FaceError("Staff have already marked an absence. Ask them to review the register.", 409)
    return created
