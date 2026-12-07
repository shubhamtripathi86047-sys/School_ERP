from django.contrib import admin
from django.contrib.admin.forms import AdminAuthenticationForm
from django.contrib.auth.views import LoginView, LogoutView
from django.urls import path
from erp import classroom, face_views, operations, student_services, views

urlpatterns = [
    path("", views.home, name="home"),
    path("welcome/", views.public_home, name="public_home"),
    path("login/", views.sign_in, name="sign_in"),
    path("login/staff/", LoginView.as_view(
        template_name="portal_login.html", next_page="home",
        authentication_form=AdminAuthenticationForm, extra_context={"staff_login": True},
    ), name="staff_login"),
    path("logout/", LogoutView.as_view(), name="sign_out"),
    path("accounts/create/", views.create_account, name="create_account"),
    path("admin/", admin.site.urls),
    path("modules/", operations.modules, name="modules"),
    path("classroom/", classroom.classroom, name="classroom"),
    path("classroom/<int:pk>/", classroom.teaching_class, name="teaching_class"),
    path("classroom/coursework/<int:pk>/", classroom.coursework_gradebook, name="coursework_gradebook"),
    path("classroom/period/<int:pk>/", classroom.period_register, name="period_register"),
    path("admissions/", operations.admissions, name="admissions"),
    path("portal/login/", operations.portal_login, name="portal_login"),
    path("portal/logout/", LogoutView.as_view(), name="portal_logout"),
    path("portal/", operations.portal, name="portal"),
    path("portal/<int:student_id>/", operations.portal, name="portal_student"),
    path("portal/<int:student_id>/progress/", student_services.student_progress, name="student_progress"),
    path("portal/<int:student_id>/progress/update/", student_services.student_progress_action, name="student_progress_action"),
    path("students/<int:pk>/record/", student_services.student_record, name="student_record"),
    path("attendance/watch/", student_services.attendance_watch, name="attendance_watch"),
    path("portal/<int:student_id>/homework/<int:homework_id>/", operations.submit_homework, name="submit_homework"),
    path("reports/<slug:key>.csv", operations.export_report, name="export_report"),
    path("certificates/<int:pk>/", operations.certificate, name="certificate"),
    path("api/records", views.records),
    path("api/students", views.write_record, {"operation": views.save_student}),
    path("api/attendance", views.write_record, {"operation": views.save_attendance}),
    path("attendance/face/", face_views.camera, name="face_attendance"),
    path("api/attendance/face/scan", face_views.scan, name="face_scan"),
    path("api/attendance/face/profile", face_views.configure_profile, name="face_profile"),
    path("api/fees", views.write_record, {"operation": views.save_fee}),
    path("api/fee-payment", views.write_record, {"operation": views.save_payment}),
    path("api/exams", views.write_record, {"operation": views.save_exam}),
]


