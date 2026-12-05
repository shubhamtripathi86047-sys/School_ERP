from django import forms
from . import models


class PublicAdmissionForm(forms.ModelForm):
    class Meta:
        model = models.AdmissionApplication
        fields = ["applicant", "guardian_name", "phone", "email", "birth_date", "year", "section"]
        widgets = {"birth_date": forms.DateInput(attrs={"type": "date"})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["year"].queryset = models.AcademicYear.objects.filter(admissions_open=True)
