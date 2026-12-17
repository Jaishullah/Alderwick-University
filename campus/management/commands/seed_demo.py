from datetime import timedelta
from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management import BaseCommand, CommandError, call_command
from django.db import transaction
from django.utils.timezone import localdate, now
from campus import models as m

class Command(BaseCommand):
    help = "Load fictional Alderwick records into an empty development workspace."
    def add_arguments(self, parser):
        parser.add_argument("--reset", action="store_true", help="Erase all data from this local demo database before seeding.")
    def handle(self, *args, **options):
        if not settings.DEBUG:
            raise CommandError("Demo seed requires development settings.")
        users=get_user_model().objects
        if options["reset"]:
            call_command("flush",interactive=False,verbosity=0)
        if users.exists() or m.Campus.objects.exists():
            raise CommandError("The database is already populated. Use a fresh database or --reset for disposable demo data.")
        with transaction.atomic():
            self.seed(users)
        self.stdout.write(self.style.SUCCESS("Demo data loaded. Demo password: Alderwick-Demo-2026"))
    def seed(self, users):
        today=localdate()
        before=today-timedelta(days=3)
        north=m.Campus.objects.create(name="North Campus")
        city=m.Campus.objects.create(name="City Campus")
        engineering=m.Faculty.objects.create(name="Engineering and Sciences",campus=north)
        arts=m.Faculty.objects.create(name="Arts and Humanities",campus=city)
        computing=m.Department.objects.create(name="Computer Science",faculty=engineering)
        maths=m.Department.objects.create(name="Mathematics",faculty=engineering)
        history=m.Department.objects.create(name="History",faculty=arts)
        program=m.Programme.objects.create(name="BSc Computer Science",department=computing,level="UG")
        m.Programme.objects.create(name="MA Global History",department=history,level="PG")
        m.Curriculum.objects.create(programme=program,version="2026",credits=120)
        term=m.Term.objects.create(name="Michaelmas",academic_year=str(today.year),starts=before,ends=today+timedelta(days=90),
                                   registration_opens=before,registration_closes=today+timedelta(days=14))
        accounts={}
        for username in ("applicant","student","student2","faculty","registrar","head","dean","librarian","finance","security","hr","leader","administrator"):
            accounts[username]=users.create_user(username=username,password="Alderwick-Demo-2026",
                is_staff=username=="administrator",is_superuser=username=="administrator")
        for role in ("registrar","head","dean","librarian","finance","security","hr","leader"):
            m.Grant.objects.create(user=accounts[role],role=role,campus=north if role in ("librarian","dean") else None,
                                   department=computing if role=="head" else None)
        people={}
        for username,name,title,supervisor,specialty in [
            ("leader","Prof. Marian Reed","Vice-Chancellor",None,"University governance"),
            ("registrar","Elena Morgan","Registrar","leader","Student administration"),
            ("dean","Prof. Asha Singh","Dean of Engineering","leader","Applied mathematics"),
            ("head","Dr. Amina Ahmed","Head of Department","dean","Cybersecurity"),
            ("faculty","Dr. Nikhil Patel","Assistant Professor","head","Cybersecurity, AI, Data Structures"),
            ("librarian","Hana Wood","Campus Librarian","registrar","Academic collections"),
            ("security","Sam Davis","Campus Security Officer","registrar","Campus operations"),
            ("finance","Cassie Wong","Finance Officer","registrar","Student finance"),
            ("hr","Luis Silva","HR Officer","registrar","Staff appointments"),
        ]:
            employee=m.Staff.objects.create(name=name,user=accounts[username],employee_id=f"EMP-{username.upper()}",
                expertise=specialty, supervision="AI thesis supervision" if username=="faculty" else "",languages="English")
            people[username]=employee
            m.Appointment.objects.create(staff=employee,title=title,department=computing if username in ("head","faculty") else None,
                starts=before,supervisor=people.get(supervisor))
        m.Appointment.objects.create(staff=people["head"],title="Professor",department=computing,starts=before,supervisor=people["dean"])
        for i,username in enumerate(("student","student2"),start=1):
            student=m.Student.objects.create(name=("Maya Chen","Omar Farouk")[i-1],user=accounts[username],institutional_id=f"STU-DEMO{i}")
            m.Affiliation.objects.create(student=student,programme=program,starts=before)
            m.Registration.objects.create(student=student,term=term)
        m.Application.objects.create(name="Amira Rahman",applicant=accounts["applicant"],programme=program,term=term,status="Offer sent")
        course=m.Course.objects.create(name="Data Structures",code="CS301",department=computing)
        room=m.Room.objects.create(name="Turing 103",campus=north,capacity=25)
        section=m.Section.objects.create(name="Data Structures — lecture A",course=course,term=term,campus=north,
             instructor=people["faculty"],kind="Lecture",capacity=1)
        section.partners.add(maths)
        m.Section.objects.create(name="Data Structures — lab B",course=course,term=term,campus=north,
             instructor=people["faculty"],kind="Lab",capacity=18)
        start=now()+timedelta(days=5)
        m.Meeting.objects.create(section=section,room=room,starts=start,ends=start+timedelta(hours=1))
        branch=m.Branch.objects.create(name="North Library",campus=north)
        branch2=m.Branch.objects.create(name="City Library",campus=city)
        for i,(title,author,subject,isbn) in enumerate([
            ("Introduction to Algorithms","Thomas H. Cormen et al.","Computer Science","9780262046305"),
            ("The Cambridge Companion to the History of the Book","Leslie Howsam","History","9781107625099"),
            ("Introduction to Linear Algebra","Gilbert Strang","Mathematics","9780980232776")],start=1):
            book=m.Book.objects.create(name=title,author=author,subject=subject,isbn=isbn)
            for j,library in enumerate((branch,branch2),start=1):
                m.Copy.objects.create(book=book,branch=library,barcode=f"ALD-{i:02d}-{j:02d}",shelf=f"A-{i}")
        m.LoanPolicy.objects.create(borrower_type="student")
        m.LoanPolicy.objects.create(borrower_type="staff",max_loans=10,loan_days=28)
        m.Invoice.objects.create(name="Michaelmas tuition instalment",student=m.Student.objects.get(user=accounts["student"]),
            term=term,amount="2500.00",due=today+timedelta(days=30))
        m.Event.objects.create(name="Course registration closes",term=term,campus=north,date=term.registration_closes)
        m.Event.objects.create(name="Academic advising day",term=term,campus=city,date=today+timedelta(days=21))
        m.Duty.objects.create(name="Evening campus patrol",staff=people["security"],campus=north,
            starts=start,ends=start+timedelta(hours=4),location="North Gate")
