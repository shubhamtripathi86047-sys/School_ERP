from django.contrib.admin.models import LogEntry
from django.contrib.auth import authenticate, get_user_model
from django.contrib.auth.models import Group
from django.test import Client, TestCase
from django.urls import reverse

from .models import Grade, PortalAccess, Section, Student


class AccountCreationTests(TestCase):
    def setUp(self):
        self.users = get_user_model().objects
        self.admin = self.users.create_superuser("owner", "owner@example.invalid", "test-owner-password")
        self.url = reverse("create_account")
        self.password = "KiteShelf42!Safe"
        grade = Grade.objects.create(name="8")
        section = Section.objects.create(name="A", grade=grade)
        self.student = Student.objects.create(name="Portal Student", admission="AC-1", section=section)

    def payload(self, **values):
        return {
            "username": "new_account", "role": "parent", "student": self.student.pk,
            "password1": self.password, "password2": self.password, **values,
        }

    def test_only_superusers_can_open_or_submit_the_form(self):
        response = self.client.get(self.url)
        self.assertEqual(response.url, reverse("staff_login") + "?next=" + self.url)
        for name, is_staff in (("ordinary", False), ("limited_staff", True)):
            self.client.force_login(self.users.create_user(name, is_staff=is_staff))
            self.assertEqual(self.client.get(self.url).status_code, 403)
            self.assertEqual(self.client.post(self.url, self.payload(role="admin")).status_code, 403)
        self.assertFalse(self.users.filter(username="new_account").exists())

    def test_new_parent_and_student_can_sign_in_to_their_linked_portal(self):
        self.client.force_login(self.admin)
        for role, relationship in (("parent", "guardian"), ("student", "student")):
            username = f"custom_{role}"
            self.assertRedirects(self.client.post(self.url, self.payload(username=username, role=role)), self.url)
            user = authenticate(username=username, password=self.password)
            self.assertIsNotNone(user)
            self.assertNotEqual(user.password, self.password)
            self.assertFalse(user.is_staff)
            self.assertTrue(PortalAccess.objects.filter(user=user, student=self.student, relationship=relationship).exists())
            portal = Client()
            self.assertRedirects(portal.post(reverse("portal_login"), {
                "username": username, "password": self.password,
            }), reverse("portal"))
            self.assertContains(portal.get(reverse("portal")), self.student.name)
        self.assertEqual(LogEntry.objects.filter(user=self.admin, action_flag=1).count(), 2)

    def test_staff_permissions_and_administrator_role(self):
        self.client.force_login(self.admin)
        group = Group.objects.create(name="ERP Test Finance")
        self.assertRedirects(self.client.post(self.url, self.payload(
            role="staff", student="", staff_groups=[group.pk],
        )), self.url)
        staff = self.users.get(username="new_account")
        self.assertTrue(staff.is_staff)
        self.assertFalse(staff.is_superuser)
        self.assertEqual(list(staff.groups.all()), [group])
        self.assertRedirects(self.client.post(self.url, self.payload(
            username="new_admin", role="admin", student="",
        )), self.url)
        new_admin = authenticate(username="new_admin", password=self.password)
        self.assertTrue(new_admin.is_staff and new_admin.is_superuser)

    def test_invalid_or_duplicate_credentials_do_not_write_accounts(self):
        self.client.force_login(self.admin)
        self.assertContains(self.client.post(self.url, self.payload(student="")), "Choose the student")
        result = self.client.post(self.url, self.payload(password2="unmatched"))
        self.assertEqual(result.context["form"].errors.as_data()["password2"][0].code, "password_mismatch")
        result = self.client.post(self.url, self.payload(password1="12345678", password2="12345678"))
        self.assertIn("password_entirely_numeric", {error.code for error in result.context["form"].errors.as_data()["password2"]})
        self.assertNotContains(result, "12345678")
        result = self.client.post(self.url, self.payload(username="OWNER"))
        self.assertContains(result, "already exists")
        self.assertEqual(self.users.count(), 1)

    def test_form_requires_csrf(self):
        browser = Client(enforce_csrf_checks=True)
        browser.force_login(self.admin)
        self.assertEqual(browser.post(self.url, self.payload()).status_code, 403)
