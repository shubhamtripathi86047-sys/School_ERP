from django.db import transaction

from . import models


@transaction.atomic
def enroll_application(application_id):
    application = models.AdmissionApplication.objects.select_for_update().get(pk=application_id)
    if application.status != models.AdmissionApplication.Status.ACCEPTED or application.student_id:
        return False
    student = models.Student.objects.create(
        admission=f"APP-{application.pk}",
        name=application.applicant,
        section=application.section,
        date_of_birth=application.birth_date,
    )
    models.Guardian.objects.create(
        student=student, name=application.guardian_name, phone=application.phone, email=application.email,
    )
    models.Enrollment.objects.create(student=student, year=application.year, section=application.section)
    application.student = student
    application.status = models.AdmissionApplication.Status.ENROLLED
    application.save(update_fields=["student", "status"])
    return True


@transaction.atomic
def assess_fee_plan(plan_id):
    plan = models.FeePlan.objects.select_for_update().get(pk=plan_id)
    enrollments = models.Enrollment.objects.filter(year_id=plan.year_id, section_id=plan.section_id)
    enrolled = enrollments.exclude(student_id__in=models.FeeAssessment.objects.filter(plan=plan).values("student_id"))
    count = 0
    for enrollment in enrolled.iterator():
        charge = models.FeeCharge.objects.create(
            student_id=enrollment.student_id, title=plan.title, amount=plan.amount, due=plan.due,
        )
        models.FeeAssessment.objects.create(plan=plan, student_id=enrollment.student_id, charge=charge)
        count += 1
    return count

@transaction.atomic
def prepare_payroll(run_id):
    from calendar import monthrange
    run = models.PayrollRun.objects.select_for_update().get(pk=run_id)
    last_day = run.month.replace(day=monthrange(run.month.year, run.month.month)[1])
    existing = models.Payslip.objects.filter(month=run.month).values("staff_id")
    employment = models.StaffEmployment.objects.filter(joined__lte=last_day).exclude(staff_id__in=existing)
    count = 0
    for contract in employment.iterator():
        _, created = models.Payslip.objects.get_or_create(
            staff_id=contract.staff_id, month=run.month, defaults={"base": contract.monthly_base},
        )
        count += created
    return count

@transaction.atomic
def approve_reenrollment(request_id):
    application = models.ReenrollmentRequest.objects.select_for_update().get(pk=request_id)
    if application.status != "pending" or application.target_section_id is None:
        return False
    if application.target_year.starts_on <= application.enrollment.year.ends_on:
        return False
    student = models.Student.objects.select_for_update().get(pk=application.enrollment.student_id)
    enrollment, created = models.Enrollment.objects.get_or_create(
        student=student, year=application.target_year, defaults={"section": application.target_section},
    )
    if not created and enrollment.section_id != application.target_section_id:
        return False
    from django.utils import timezone
    if application.target_year.starts_on <= timezone.localdate() <= application.target_year.ends_on:
        student.section = enrollment.section
        student.save(update_fields=["section"])
    application.status = "approved"
    application.save(update_fields=["status"])
    return True
