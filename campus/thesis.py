from django.core.exceptions import ValidationError
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from . import models as m
from .services import audit

def options(user,review,registrar):
    from .portal import action,choices
    ops=[]
    fields={}
    attempt=review.thesisattempt_set.order_by("-pk").first()
    student=review.student.user_id==user.pk
    supervisor=review.supervisor.user_id==user.pk
    if student and review.stage in ("Released","Corrections"):
        ops.append(action("thesis","Submit thesis reference",{"manuscript":"Institutional manuscript reference"}))
    if attempt:
        fields["Manuscript reference"]=attempt.manuscript_reference
        if attempt.examiner_id: fields["Examiner"]=attempt.examiner.name
        if attempt.viva: fields["Viva"]=attempt.viva.isoformat()
        if attempt.released_feedback: fields["Viva outcome"]=attempt.outcome+" · "+attempt.released_feedback
        examiner=attempt.examiner_id and attempt.examiner.user_id==user.pk
        if examiner or registrar:
            if attempt.private_review: fields["Private examiner review"]=attempt.private_review
        if supervisor and review.stage=="Thesis submitted":
            ops.append(action("recommend","Recommend for examination",{"recommendation":"Supervisor recommendation"}))
        if registrar and review.stage=="Recommended":
            permitted=m.Staff.objects.filter(active=True).exclude(pk=review.supervisor_id).exclude(user=review.student.user)
            if permitted.exists():ops.append(action("examiner","Assign examiner",{"examiner":choices(permitted)}))
        if examiner and review.stage=="Examiner assigned":
            ops.append(action("examine","Submit private review",{"review":"Private examination notes"}))
        if registrar and review.stage=="Examined":
            ops.append(action("viva","Schedule viva",{"when":"Future date and time with UTC offset"}))
        if examiner and review.stage=="Viva scheduled" and attempt.viva<=timezone.now():
            ops.append(action("outcome","Release viva decision",{"decision":[{"id":x,"label":x} for x in ("Passed","Corrections","Failed")],"feedback":"Decision shared with student"}))
    return fields,ops

def change(user,review,op,data):
    if op=="thesis":
        attempt=m.ThesisAttempt.objects.create(review=review,manuscript_reference=data["manuscript"])
        review.stage="Thesis submitted"
    else:
        attempt=review.thesisattempt_set.latest("pk")
        if op=="recommend":
            attempt.recommendation=data["recommendation"]
            review.stage="Recommended"
        elif op=="examiner":
            attempt.examiner_id=int(data["examiner"])
            review.stage="Examiner assigned"
        elif op=="examine":
            attempt.private_review=data["review"]
            review.stage="Examined"
        elif op=="viva":
            try: when=parse_datetime(data["when"])
            except ValueError: when=None
            if not when or timezone.is_naive(when) or when<=timezone.now():raise ValidationError("Enter a future time with a UTC offset.")
            attempt.viva=when
            review.stage="Viva scheduled"
        else:
            attempt.outcome=data["decision"]
            attempt.released_feedback=data["feedback"]
            review.stage=attempt.outcome
            m.Notice.objects.create(recipient=review.student.user,title="Your examination decision is available.")
        attempt.save()
    review.save(update_fields=["stage"])
    audit(user,op,attempt)
