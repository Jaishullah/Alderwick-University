import csv

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from campus.models import Registration


class Command(BaseCommand):
    help = "Preview term-specific cohort and class-year updates. Pass --apply to commit valid files."

    def add_arguments(self, parser):
        parser.add_argument("csv_path")
        parser.add_argument("--apply", action="store_true")

    @transaction.atomic
    def handle(self, *args, **options):
        seen, changes, errors = {}, [], []
        with open(options["csv_path"], encoding="utf-8-sig", newline="") as stream:
            reader = csv.DictReader(stream)
            if reader.fieldnames != ["student_id", "term_id", "cohort", "class_year"]:
                raise CommandError("Expected student_id,term_id,cohort,class_year headers.")
            for line, row in enumerate(reader, 2):
                try:
                    if None in row or None in row.values():
                        raise ValueError("expected four columns")
                    student = row["student_id"].strip()
                    if not row["term_id"].strip().isdigit():
                        raise ValueError("term_id must be a positive integer")
                    term = int(row["term_id"])
                    cohort = row["cohort"].strip()
                    if not 1 <= len(cohort) <= 60:
                        raise ValueError("cohort must contain 1 to 60 characters")
                    if not row["class_year"].strip().isdigit() or not 1 <= int(row["class_year"]) <= 30:
                        raise ValueError("class_year must be a whole number from 1 to 30")
                    key = (student, term)
                    if key in seen:
                        raise ValueError(f"duplicate student and term from line {seen[key]}")
                    seen[key] = line
                    record = Registration.objects.select_for_update().filter(
                        student__institutional_id=student, term_id=term).first()
                    if not record:
                        raise ValueError("no registration for this student_id and term_id")
                    year = int(row["class_year"])
                    if (record.cohort, record.class_year) != (cohort, year):
                        self.stdout.write(f"Line {line}, registration {record.pk}: {record.cohort or 'unknown'}/{record.class_year or 'unknown'} -> {cohort}/{year}")
                        record.cohort, record.class_year = cohort, year
                        changes.append(record)
                except ValueError as error:
                    errors.append(f"Line {line}: {error}")
        if errors:
            raise CommandError("\n".join(errors + ["Correct the listed rows and preview again. No changes committed."]))
        if options["apply"]:
            Registration.objects.bulk_update(changes, ["cohort", "class_year"])
        self.stdout.write(f"{'Applied' if options['apply'] else 'Preview'}: {len(changes)} changed registrations.")
