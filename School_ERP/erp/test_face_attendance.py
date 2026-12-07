import base64
from datetime import timedelta
from importlib.util import find_spec
from unittest import skipUnless
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import Client, TestCase
from django.urls import reverse
from django.utils import timezone

from . import face_recognition as face, models


@skipUnless(find_spec("cryptography"), "Install requirements-face.txt to test face attendance.")
class FaceAttendanceTests(TestCase):
    def setUp(self):
        cache.clear()
        self.user = get_user_model().objects.create_superuser("camera", email="camera@example.invalid")
        self.client.force_login(self.user)
        grade = models.Grade.objects.create(name="8")
        self.section = models.Section.objects.create(grade=grade, name="A")
        self.other_section = models.Section.objects.create(grade=grade, name="B")
        self.student = models.Student.objects.create(name="Student", admission="CAM-1", section=self.section)
        self.vector = (1.0,) + (0.0,) * 127
        from cryptography.fernet import Fernet

        self.crypto = Fernet(Fernet.generate_key())
        dependencies = patch("erp.face_views.face.configuration", return_value=(None, self.crypto))
        engine = patch("erp.face_views.face.extract_template", return_value=self.vector)
        dependencies.start()
        self.extract = engine.start()
        self.addCleanup(engine.stop)
        self.addCleanup(dependencies.stop)

    def post(self, route, **data):
        data.setdefault("frame", base64.b64encode(b"stub JPEG").decode())
        return self.client.post(reverse(route), data, content_type="application/json")

    def enroll(self, student=None, **kwargs):
        return self.post("face_profile", **{
            "action": "enroll", "student": (student or self.student).pk,
            "consent_reference": "CONSENT-1", "consent_confirmed": True, **kwargs,
        })

    def scan(self, section=None):
        cache.clear()
        return self.post("face_scan", section=(section or self.section).pk)

    def test_supervised_check_in_uses_existing_register_and_is_idempotent(self):
        self.assertContains(self.client.get(reverse("face_attendance")), "Start camera")
        self.assertEqual(self.enroll().status_code, 200)
        self.assertTrue(self.scan().json()["created"])
        self.assertFalse(self.scan().json()["created"])
        self.assertEqual(models.Attendance.objects.count(), 1)
        record = models.Attendance.objects.get(student=self.student)
        self.assertEqual(record.source, models.Attendance.Source.FACE)
        self.assertEqual(record.day, timezone.localdate())
        self.assertEqual(record.status, models.Attendance.Status.PRESENT)
        self.client.post("/api/attendance", {
            "day": record.day.isoformat(), "entries": [{"student": self.student.pk, "status": "Present"}],
        }, content_type="application/json")
        record.refresh_from_db()
        self.assertEqual(record.source, models.Attendance.Source.FACE)

    def test_consent_required_and_removal_disables_future_check_in(self):
        self.assertEqual(self.enroll(consent_confirmed=False).status_code, 400)
        self.extract.assert_not_called()
        self.assertEqual(self.enroll().status_code, 200)
        profile = models.FaceProfile.objects.get(student=self.student)
        self.assertNotEqual(bytes(profile.template), face.TEMPLATE_FORMAT.pack(self.student.pk, *self.vector))
        self.assertEqual(self.post("face_profile", action="revoke", student=self.student.pk).status_code, 200)
        self.assertEqual(self.scan().status_code, 422)
        self.assertFalse(models.Attendance.objects.exists())

    def test_wrong_section_and_unmatched_frames_do_not_mark_attendance(self):
        self.assertEqual(self.enroll().status_code, 200)
        self.assertEqual(self.scan(self.other_section).status_code, 422)
        self.extract.return_value = (0.0, 1.0) + (0.0,) * 126
        self.assertEqual(self.scan().status_code, 422)
        self.assertFalse(models.Attendance.objects.exists())

    def test_expiry_and_existing_manual_absence(self):
        self.assertEqual(self.enroll().status_code, 200)
        today = timezone.localdate()
        models.Attendance.objects.create(student=self.student, day=today, status=models.Attendance.Status.ABSENT)
        self.assertEqual(self.scan().status_code, 409)
        self.assertEqual(models.Attendance.objects.get().status, models.Attendance.Status.ABSENT)
        models.FaceProfile.objects.update(expires_on=today - timedelta(days=1))
        self.assertEqual(self.scan().status_code, 422)

    def test_ambiguous_match_rejected(self):
        second = models.Student.objects.create(name="Another", admission="CAM-2", section=self.section)
        vectors = [
            (0.60, 0.80) + (0.0,) * 126,
            (0.59, 0.0, (1 - 0.59**2)**0.5) + (0.0,) * 125,
        ]
        for student, vector in zip((self.student, second), vectors):
            face.enroll(student, vector, "CONSENT-1", self.user, self.crypto)
        self.assertEqual(self.scan().status_code, 422)
        self.assertFalse(models.Attendance.objects.exists())

    def test_requires_kiosk_permission_and_csrf(self):
        other = get_user_model().objects.create_user("other", is_staff=True)
        self.client.force_login(other)
        self.assertEqual(self.client.get(reverse("face_attendance")).status_code, 403)
        self.assertEqual(self.scan().status_code, 403)
        browser = Client(enforce_csrf_checks=True)
        browser.force_login(self.user)
        self.assertEqual(browser.post(reverse("face_scan"), {}, content_type="application/json").status_code, 403)
