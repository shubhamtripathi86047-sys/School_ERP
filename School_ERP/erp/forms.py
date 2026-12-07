from django import forms
from django.contrib.admin.models import ADDITION, LogEntry
from django.contrib.auth.forms import UserCreationForm
from django.contrib.auth.models import Group
from django.db import transaction

from . import models


class PublicAdmissionForm(forms.ModelForm):
    class Meta:
        model = models.AdmissionApplication
        fields = ["applicant", "guardian_name", "phone", "email", "birth_date", "year", "section"]
        widgets = {"birth_date": forms.DateInput(attrs={"type": "date"})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["year"].queryset = models.AcademicYear.objects.filter(admissions_open=True)


class AccountCreationForm(UserCreationForm):
    PORTAL_ROLES = {"parent": "guardian", "student": "student"}

    role = forms.ChoiceField(label="Account type", choices=[
        ("", "Select an account type"),
        ("parent", "Parent"),
        ("student", "Student"),
        ("staff", "Staff"),
        ("admin", "Administrator (full access)"),
    ])
    student = forms.ModelChoiceField(
        queryset=models.Student.objects.all(), required=False,
        label="Linked student", help_text="Required for Parent and Student accounts.",
    )
    staff_groups = forms.ModelMultipleChoiceField(
        queryset=Group.objects.filter(name__startswith="ERP ").order_by("name"), required=False,
        label="Staff permissions", widget=forms.CheckboxSelectMultiple,
        help_text="Choose the modules this staff member should be able to access.",
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["username"].label = "User ID"

    def clean(self):
        data = super().clean()
        role = data.get("role")
        if role in self.PORTAL_ROLES and not data.get("student") and "student" not in self.errors:
            self.add_error("student", "Choose the student this account should be linked to.")
        if data.get("student") and role not in self.PORTAL_ROLES:
            self.add_error("student", "Only Parent and Student accounts can be linked here.")
        if data.get("staff_groups") and role != "staff":
            self.add_error("staff_groups", "Staff permission groups are only for Staff accounts.")
        return data

    @transaction.atomic
    def create_account(self, actor):
        role = self.cleaned_data["role"]
        user = self.save(commit=False)
        user.is_staff = role in ("staff", "admin")
        user.is_superuser = role == "admin"
        user.save()
        if role in self.PORTAL_ROLES:
            models.PortalAccess.objects.create(
                user=user, student=self.cleaned_data["student"], relationship=self.PORTAL_ROLES[role],
            )
        elif role == "staff":
            user.groups.set(self.cleaned_data["staff_groups"])
        LogEntry.objects.log_actions(
            user_id=actor.pk, queryset=[user], action_flag=ADDITION,
            change_message=f"Created {role} account from the ERP account form.",
        )
        return user
