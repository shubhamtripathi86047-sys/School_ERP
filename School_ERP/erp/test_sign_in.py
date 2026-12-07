from django.contrib.auth import SESSION_KEY, get_user_model
from django.test import Client, TestCase
from django.urls import reverse

from .models import Grade, PortalAccess, Section, Student


class SignInTests(TestCase):
    def setUp(self):
        users = get_user_model().objects
        self.staff = users.create_superuser("staff", "staff@example.invalid", "test-admin-password")
        self.family = users.create_user("parent", password="test-parent-password")
        grade = Grade.objects.create(name="8")
        section = Section.objects.create(name="A", grade=grade)
        student = Student.objects.create(name="Linked student", admission="LOGIN-1", section=section)
        PortalAccess.objects.create(user=self.family, student=student, relationship="guardian")

    def test_login_options_and_staff_sign_in(self):
        landing = self.client.get("/")
        self.assertContains(landing, "Bring your")
        self.assertContains(landing, "school-classroom.webp")
        self.assertContains(landing, reverse("staff_login"))
        self.assertContains(landing, reverse("portal_login"))
        chooser = self.client.get(reverse("sign_in"))
        self.assertContains(chooser, "Admin / Staff Login")
        self.assertContains(chooser, "Parent / Student Login")
        response = self.client.post(reverse("staff_login"), {
            "username": self.staff.username, "password": "test-admin-password",
            "next": "https://example.invalid/",
        })
        self.assertRedirects(response, "/")
        self.assertContains(self.client.get("/"), "Logout")

    def test_parent_cannot_use_staff_sign_in(self):
        response = self.client.post(reverse("staff_login"), {
            "username": self.family.username, "password": "test-parent-password",
        })
        self.assertEqual(response.status_code, 200)
        self.assertNotIn(SESSION_KEY, self.client.session)

    def test_parent_signs_in_and_signs_out(self):
        response = self.client.post(reverse("portal_login"), {
            "username": self.family.username, "password": "test-parent-password",
        })
        self.assertRedirects(response, reverse("portal"))
        self.assertContains(self.client.get(reverse("portal")), "Linked student")
        self.assertRedirects(self.client.get("/"), reverse("portal"))
        self.assertRedirects(self.client.post(reverse("sign_out")), reverse("sign_in"))
        self.assertNotIn(SESSION_KEY, self.client.session)
        self.assertEqual(self.client.get(reverse("portal")).status_code, 302)

    def test_logout_requires_a_post_with_csrf_token(self):
        browser = Client(enforce_csrf_checks=True)
        browser.force_login(self.staff)
        self.assertEqual(browser.get(reverse("sign_out")).status_code, 405)
        self.assertEqual(browser.post(reverse("sign_out")).status_code, 403)
        browser.get("/")
        csrf = browser.cookies["csrftoken"].value
        response = browser.post(reverse("sign_out"), {"csrfmiddlewaretoken": csrf})
        self.assertRedirects(response, reverse("sign_in"))
        self.assertNotIn(SESSION_KEY, browser.session)

    def test_django_admin_logout_uses_login_options(self):
        self.client.force_login(self.staff)
        self.assertRedirects(self.client.post(reverse("admin:logout")), reverse("sign_in"))
        self.assertNotIn(SESSION_KEY, self.client.session)
