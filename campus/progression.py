from dataclasses import dataclass

from django.db.models import Q,Max
from django.core.exceptions import ValidationError
from . import models as m
from .services import scope,audit

def legacy_requirements(assignment):
    curriculum=assignment.curriculum
    marks=dict(m.Result.objects.filter(enrolment__student_id=assignment.student_id,status="Released").values("enrolment__section__course_id").annotate(best=Max("mark")).values_list("enrolment__section__course_id","best"))
    recognised={r.course_id:r for r in assignment.creditrecognition_set.select_related("course")}
    details={"Curriculum version":curriculum.version,"Credit target":curriculum.credits}
    earned={};complete=True
    for req in curriculum.curriculumrequirement_set.select_related("course"):
        mark=marks.get(req.course_id)
        decision=recognised.get(req.course_id)
        met=decision is not None or mark is not None and mark>=req.minimum_mark
        evidence=f"{decision.kind} · {decision.reason}" if decision else f"best released mark {mark if mark is not None else '—'}"
        details[req.course.code]=f"{'Completed' if met else 'Outstanding'} · minimum {req.minimum_mark} · {evidence}"
        if met:earned[req.course_id]=req.course.credits
        else:complete=False
    details["Compulsory credits earned"]=sum(earned.values())
    for group in curriculum.electivegroup_set.prefetch_related("courses").order_by("pk"):
        eligible=[c for c in group.courses.all() if c.pk in recognised or marks.get(c.pk,-1)>=50]
        credits=sum(c.credits for c in eligible)
        details[f"Electives · {group.name}"]=f"{credits} / {group.minimum_credits} credits"
        complete=complete and credits>=group.minimum_credits
        for c in eligible:earned[c.pk]=c.credits
    for r in recognised.values():earned[r.course_id]=r.course.credits
    credits=sum(earned.values())
    details["Distinct credits applied"]=credits
    ready=complete and credits>=curriculum.credits
    details["Estimated eligibility"]="Requirements met" if ready else "Requirements outstanding"
    return details,ready


@dataclass(frozen=True)
class CourseEvidence:
    status: str
    description: str
    credits: int = 0
    source: tuple | None = None


def course_evidence(course, minimum, recognition, attempt, in_progress):
    if recognition:
        description = f"Decision {recognition.pk} · {recognition.kind} · {recognition.reason}"
        if recognition.kind in ("Waiver", "Exception"):
            return CourseEvidence("Excepted", f"{description} · zero credit")
        if recognition.source_course_id:
            source = ("course", recognition.source_course_id)
            description += f" · {recognition.source_course.code}"
        elif recognition.source_reference:
            source = ("transfer", recognition.source_reference.casefold().strip())
            description += f" · {recognition.source_reference}"
        else:
            source = ("recognition", recognition.pk)
        credits = recognition.awarded_credits if recognition.awarded_credits is not None else course.credits
        return CourseEvidence("Completed", description, credits, source)
    if not attempt:
        return CourseEvidence("In progress" if in_progress else "Outstanding", f"No released attempt · minimum {minimum}")
    description = f"Attempt {attempt.pk} · {attempt.mark} · minimum {minimum}"
    if attempt.mark >= minimum:
        return CourseEvidence("Completed", description, course.credits, ("course", course.pk))
    return CourseEvidence("Outstanding", description)


def requirements(assignment):
    curriculum = assignment.curriculum
    if curriculum.attempt_policy == m.Curriculum.Attempts.LEGACY:
        return legacy_requirements(assignment)

    released = m.Result.objects.filter(enrolment__student_id=assignment.student_id, status="Released")
    recent = ("-enrolment__section__term__starts", "-pk")
    ordering = ("-mark", *recent) if curriculum.attempt_policy == m.Curriculum.Attempts.BEST else recent
    attempts = {}
    for attempt in released.select_related("enrolment__section").order_by(*ordering):
        attempts.setdefault(attempt.enrolment.section.course_id, attempt)
    pending = set(m.Enrolment.objects.filter(student_id=assignment.student_id, status="Enrolled")
                  .exclude(result__status="Released").values_list("section__course_id", flat=True))
    recognitions = {item.course_id: item for item in assignment.creditrecognition_set.select_related("course", "source_course")}

    def evaluate(course, minimum):
        return course_evidence(course, minimum, recognitions.get(course.pk), attempts.get(course.pk), course.pk in pending)

    details = {
        "Curriculum version": curriculum.version,
        "Programme": curriculum.programme.name,
        "Entry cohort": curriculum.entry_cohort,
        "Policy effective from": curriculum.effective_from.isoformat() if curriculum.effective_from else "Unspecified",
        "Attempt policy": curriculum.get_attempt_policy_display(),
        "Elective allocation": curriculum.get_elective_allocation_display(),
        "Elective pass mark": curriculum.elective_pass_mark,
        "Credit target": curriculum.credits,
    }
    earned = {}

    def apply_credit(course, evidence):
        if evidence.credits and evidence.source not in earned:
            earned[evidence.source] = evidence.credits
            details[f"Credit source · {course.code}"] = f"{evidence.credits} credits · {evidence.description}"

    complete = True
    considered = set()
    for rule in curriculum.curriculumrequirement_set.select_related("course").order_by("course__code", "pk"):
        evidence = evaluate(rule.course, rule.minimum_mark)
        details[rule.course.code] = f"{evidence.status} · {evidence.description}"
        complete &= evidence.status in ("Completed", "Excepted")
        apply_credit(rule.course, evidence)
        considered.add(rule.course_id)
    details["Compulsory credits earned"] = sum(earned.values())

    allocated = set()
    exclusive = curriculum.elective_allocation == m.Curriculum.Allocation.EXCLUSIVE
    for group in curriculum.electivegroup_set.prefetch_related("courses").order_by("pk"):
        group_credits = 0
        group_sources = set()
        for course in sorted(group.courses.all(), key=lambda item: (item.code, item.pk)):
            evidence = evaluate(course, curriculum.elective_pass_mark)
            status = evidence.status
            considered.add(course.pk)
            apply_credit(course, evidence)
            if evidence.credits:
                if evidence.source in group_sources or exclusive and evidence.source in allocated:
                    status = "Eligible · credit source already allocated"
                elif exclusive and group_credits >= group.minimum_credits:
                    status = "Eligible · group already met"
                else:
                    status = "Allocated"
                    group_credits += evidence.credits
                    group_sources.add(evidence.source)
                    allocated.add(evidence.source)
            details[f"Elective evidence · {group.name} · {course.code}"] = f"{status} · {evidence.description}"
        details[f"Electives · {group.name}"] = f"{group_credits} / {group.minimum_credits} credits"
        complete &= group_credits >= group.minimum_credits

    for recognition in sorted(recognitions.values(), key=lambda item: item.pk):
        if recognition.course_id not in considered:
            evidence = evaluate(recognition.course, curriculum.elective_pass_mark)
            details[f"Recognition · {recognition.course.code}"] = f"{evidence.status} · {evidence.description}"
            apply_credit(recognition.course, evidence)

    if curriculum.require_thesis:
        thesis = m.ThesisAttempt.objects.filter(review_id=assignment.thesis_review_id,
            review__student_id=assignment.student_id).exclude(outcome="")
        latest = thesis.order_by("-submitted", "-pk").first()
        passed = bool(latest and latest.outcome == "Passed")
        details["Thesis"] = f"{'Completed' if passed else 'Outstanding'} · Thesis attempt {latest.pk} · {latest.outcome}" if latest else "Outstanding · no released thesis outcome"
        complete &= passed

    credits = sum(earned.values())
    details["Distinct credits applied"] = credits
    details["Credit shortfall"] = max(0, curriculum.credits - credits)
    ready = complete and credits >= curriculum.credits
    details["Estimated eligibility"] = "Requirements met" if ready else "Requirements outstanding"
    return details, ready


def records(user):
    from .portal import card,action,choices
    allowed=scope(user,"registrar","curriculum__programme__department__faculty__campus_id","curriculum__programme__department_id")
    managed=set(m.CurriculumAssignment.objects.filter(allowed).values_list("pk",flat=True))
    rows=[]
    for a in m.CurriculumAssignment.objects.filter(Q(student__user=user)|Q(pk__in=managed)|Q(adviser__user=user)).select_related("curriculum__programme","student","graduation"):
        grad=getattr(a,"graduation",None)
        if grad and grad.status in ("Award confirmed", "Ceremony booked") and grad.snapshot:
            info, ready = grad.snapshot.copy(), True
        else:
            info, ready = requirements(a)
        info["Student"]=a.student.name
        ops=[]
        if a.pk in managed:
            courses = choices(m.Course.objects.order_by("code", "pk"))
            common = {"course": courses, "reason": "Approval reason shared with student"}
            if a.curriculum.attempt_policy == m.Curriculum.Attempts.LEGACY:
                ops.append(action("recognise", "Approve credit recognition", {
                    **common, "kind": [{"id": kind, "label": kind} for kind in ("Transfer credit", "Substitution", "Exception")],
                }))
            else:
                ops.extend([
                    action("recognise_transfer", "Approve transfer equivalence", {**common, "source_reference": "External evidence reference"}),
                    action("recognise_substitution", "Approve a course substitution", {**common, "source_course": courses}),
                    action("waive", "Waive requirement without credit", common),
                ])
        if not grad and a.student.user_id==user.pk:ops.append(action("graduate","Apply for graduation"))
        if grad:
            info["Award decision"]=grad.status
            if grad.decision:info["Decision reason"]=grad.decision
            if grad.ceremony:info["Ceremony"]=grad.ceremony
            if grad.status=="Applied" and a.pk in managed and a.student.user_id!=user.pk:
                if ready:ops.append(action("award","Confirm award",{"decision":"Formal award decision"}))
                ops.append(action("return","Return application",{"decision":"Outstanding requirement"}))
            if grad.status=="Returned" and a.student.user_id==user.pk:
                ops.append(action("resubmit","Resubmit graduation application"))
            if grad.status=="Award confirmed" and a.student.user_id==user.pk and a.curriculum.ceremony:
                ops.append(action("book","Book ceremony"))
        rows.append(card(a.pk,a.curriculum.programme.name,info,ops))
    return rows

def update(user,pk,op,fields):
    a=m.CurriculumAssignment.objects.select_related("curriculum").get(pk=pk)
    if op in ("recognise", "recognise_transfer", "recognise_substitution", "waive"):
        if len(fields["reason"]) > 250:
            raise ValidationError("Shorten the reason.")
        defaults = {"reason": fields["reason"], "approved_by": user}
        if op == "recognise":
            defaults["kind"] = fields["kind"]
        elif op == "waive":
            defaults.update(kind="Waiver", awarded_credits=0)
        elif op == "recognise_transfer":
            source = fields["source_reference"].strip()
            if not source or len(source) > 100:
                raise ValidationError("Enter an evidence reference of up to 100 characters.")
            defaults.update(kind="Transfer credit", source_reference=source)
        else:
            source = fields["source_course"]
            if source == fields["course"]:
                raise ValidationError("Choose a different source course for the substitution.")
            defaults.update(kind="Substitution", source_course_id=source)
        r, created = m.CreditRecognition.objects.get_or_create(assignment=a, course_id=fields["course"], defaults=defaults)
        if not created:
            raise ValidationError("A recognition decision already exists for this course.")
    elif op=="graduate":r=m.Graduation.objects.create(assignment=a)
    else:
        r=m.Graduation.objects.get(assignment=a)
        if op=="award":
            details,ready=requirements(a)
            if not ready:raise ValidationError("Degree requirements remain outstanding.")
            r.status="Award confirmed";r.snapshot=details;r.awarded_by=user;r.decision=fields["decision"]
        elif op=="book":r.ceremony=a.curriculum.ceremony;r.status="Ceremony booked"
        elif op=="resubmit":r.status="Applied"
        else:r.status="Returned";r.decision=fields["decision"]
        r.save()
    audit(user,op,r)
