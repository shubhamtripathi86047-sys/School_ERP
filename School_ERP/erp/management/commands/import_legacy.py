import sqlite3
from contextlib import closing
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from erp.models import Attendance, Exam, FeeCharge, FeePayment, Guardian, Student, Subject
from erp.views import section_for


class Command(BaseCommand):
    help = "Import the previous School ERP SQLite database into an empty Django ERP database."

    def add_arguments(self, parser):
        parser.add_argument("source", type=Path)

    def handle(self, *args, **options):
        source = options["source"].resolve()
        try:
            with closing(sqlite3.connect(source.as_uri() + "?mode=ro", uri=True)) as legacy:
                legacy.row_factory = sqlite3.Row
                rows = {
                    name: legacy.execute(query).fetchall()
                    for name, query in {
                        "students": "SELECT id, name, admission, grade, guardian, phone FROM students",
                        "attendance": "SELECT student, day, status FROM attendance",
                        "fees": "SELECT student, title, amount, due, paid FROM fees",
                        "exams": "SELECT title, grade, subject, day FROM exams",
                    }.items()
                }
        except sqlite3.Error as error:
            raise CommandError(f"Could not read {source}: {error}") from error

        with transaction.atomic():
            if any(model.objects.exists() for model in (Student, Attendance, FeeCharge, Exam)):
                raise CommandError("The target already has ERP records. Import into an empty database.")
            students = {}
            for row in rows["students"]:
                student = Student.objects.create(
                    name=row["name"], admission=row["admission"], section=section_for(row["grade"]),
                )
                Guardian.objects.create(student=student, name=row["guardian"], phone=row["phone"])
                students[row["id"]] = student
            for row in rows["attendance"]:
                Attendance.objects.create(student=students[row["student"]], day=row["day"], status=row["status"])
            for row in rows["fees"]:
                charge = FeeCharge.objects.create(
                    student=students[row["student"]], title=row["title"], amount=row["amount"], due=row["due"],
                )
                if row["paid"]:
                    FeePayment.objects.create(charge=charge)
            for row in rows["exams"]:
                subject, _ = Subject.objects.get_or_create(name=row["subject"])
                Exam.objects.create(
                    title=row["title"], section=section_for(row["grade"]), subject=subject, day=row["day"],
                )
        self.stdout.write(self.style.SUCCESS("Imported " + ", ".join(f"{len(items)} {name}" for name, items in rows.items())))

