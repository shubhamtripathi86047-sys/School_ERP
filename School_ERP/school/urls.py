from django.contrib import admin
from django.contrib.auth.views import LogoutView
from django.urls import path
from erp import operations, views

urlpatterns = [
    path("", views.home, name="home"),
    path("admin/", admin.site.urls),
    path("modules/", operations.modules, name="modules"),
    path("admissions/", operations.admissions, name="admissions"),
    path("portal/login/", operations.portal_login, name="portal_login"),
    path("portal/logout/", LogoutView.as_view(next_page="portal_login"), name="portal_logout"),
    path("portal/", operations.portal, name="portal"),
    path("portal/<int:student_id>/", operations.portal, name="portal_student"),
    path("portal/<int:student_id>/homework/<int:homework_id>/", operations.submit_homework, name="submit_homework"),
    path("reports/<slug:key>.csv", operations.export_report, name="export_report"),
    path("certificates/<int:pk>/", operations.certificate, name="certificate"),
    path("api/records", views.records),
    path("api/students", views.write_record, {"operation": views.save_student}),
    path("api/attendance", views.write_record, {"operation": views.save_attendance}),
    path("api/fees", views.write_record, {"operation": views.save_fee}),
    path("api/fee-payment", views.write_record, {"operation": views.save_payment}),
    path("api/exams", views.write_record, {"operation": views.save_exam}),
]


