import base64
import binascii
from pathlib import PurePath
from django.core.exceptions import ValidationError
from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from django.db.models import Q
from django.views.decorators.cache import never_cache
from rest_framework.decorators import api_view,permission_classes
from rest_framework.permissions import IsAuthenticated
from . import models as m
from .views import admissions_scope


def attach(application,filename,encoded):
    formats={".txt":"text/plain",".pdf":"application/pdf",".png":"image/png",".jpg":"image/jpeg",".jpeg":"image/jpeg"}
    extension=PurePath(filename).suffix.lower()
    if extension not in formats or len(filename)>120 or PurePath(filename).name!=filename or any(ord(c)<32 or c in '\\/"' for c in filename):
        raise ValidationError("Use a simple TXT, PDF, PNG or JPEG filename.")
    try: data=base64.b64decode(encoded,validate=True)
    except (ValueError,binascii.Error): raise ValidationError("Invalid attachment encoding.")
    if not data or len(data)>1048576: raise ValidationError("Maximum attachment size is 1 MiB.")
    if extension==".txt":
        try: text=data.decode("utf-8")
        except UnicodeError: raise ValidationError("Choose a UTF-8 plain text file.")
        if len(data)>65536 or any(ord(c)<32 and c not in "\r\n\t" for c in text):
            raise ValidationError("Choose plain text up to 64 KiB.")
    else:
        signatures={".pdf":b"%PDF-",".png":bytes.fromhex("89504e470d0a1a0a"),".jpg":bytes.fromhex("ffd8ff"),".jpeg":bytes.fromhex("ffd8ff")}
        if not data.startswith(signatures[extension]):raise ValidationError("File content does not match the extension.")
    if application.applicationfile_set.count()>=10: raise ValidationError("Ten attachments per application.")
    m.ApplicationFile.objects.create(application=application,filename=filename,data=data,media_type=formats[extension],
                                     scan_status="Approved" if extension==".txt" else "Pending")


@never_cache
@api_view(["GET"])
@permission_classes([IsAuthenticated])
def download(request,pk):
    allowed=m.Application.objects.filter(Q(applicant=request.user)|(admissions_scope(request.user)&~Q(status="Draft")))
    doc=get_object_or_404(m.ApplicationFile.objects.filter(application__in=allowed,scan_status="Approved"),pk=pk)
    response=HttpResponse(bytes(doc.data),content_type=doc.media_type)
    from django.utils.http import content_disposition_header
    response["Content-Disposition"]=content_disposition_header(True,doc.filename)
    response["X-Content-Type-Options"]="nosniff"
    return response


def issue(request,actor):
    snapshot={"Student":request.student.name,"Student ID":request.student.institutional_id,"Programme":request.programme.name}
    if request.category=="Transcript":
        for g in m.Result.objects.filter(enrolment__student=request.student,status="Released").select_related("enrolment__section__course","enrolment__section__term"):
            sec=g.enrolment.section
            snapshot[f"{sec.term.name} · {sec.course.code} · section {sec.pk}"]=f"{g.mark}% · result {g.pk}, revision {g.graderevision_set.count()}"
    else:
        snapshot["Confirmed registrations"]=", ".join(str(r.term) for r in request.student.registration_set.filter(active=True).select_related("term"))
    m.IssuedRecord.objects.get_or_create(request=request,defaults={"issued_by":actor,"snapshot":snapshot})
