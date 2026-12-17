from datetime import date

from django import forms
from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.db import transaction
from django.shortcuts import render
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.debug import sensitive_post_parameters
from django.views.decorators.http import require_http_methods

from .models import ExternalReference
from .reference_delivery import code_for, digest, void_queued
from .services import audit


@transaction.atomic
def manage_invitation(actor, application, operation, values):
    if operation == "invite_external":
        email = values["email"].strip().lower()
        validate_email(email)
        if application.applicant.email and application.applicant.email.lower() == email:
            raise ValidationError("The applicant cannot provide this reference.")
        try:
            deadline = date.fromisoformat(values["deadline"])
        except ValueError as error:
            raise ValidationError("Enter a valid deadline.") from error
        if deadline < timezone.localdate():
            raise ValidationError("The deadline has passed.")
        invitation, created = ExternalReference.objects.get_or_create(
            application=application, email=email, defaults={"deadline": deadline})
        if not created:
            raise ValidationError("This referee already has an invitation for this application.")
    else:
        invitation = ExternalReference.objects.select_for_update().get(
            application=application, pk=values["invitation"])
        if invitation.status != "Requested":
            raise ValidationError("This invitation is closed.")
    if operation == "revoke_external":
        void_queued(invitation)
        invitation.revoked = True
        invitation.token_digest = None
    else:
        if not settings.REFERENCE_PORTAL_ORIGIN or not settings.REFERENCE_EMAIL_ENABLED:
            raise ValidationError("External reference delivery is not configured. Contact admissions IT.")
        void_queued(invitation)
        delivery = invitation.deliveries.create()
        invitation.token_digest = digest(code_for(delivery))
    invitation.save()
    audit(actor, operation, invitation)


class ReferenceForm(forms.Form):
    code = forms.CharField(max_length=100, widget=forms.PasswordInput)
    statement = forms.CharField(max_length=5000, widget=forms.Textarea)
    consent = forms.BooleanField(label="I agree to submit this confidential reference.")


@never_cache
@sensitive_post_parameters("code", "statement")
@require_http_methods(["GET", "POST"])
def submit(request):
    form = ReferenceForm(request.POST if request.method == "POST" else None)
    received = False
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            ref = ExternalReference.objects.select_for_update().filter(
                token_digest=digest(form.cleaned_data["code"])).first()
            if ref and ref.status == "Requested":
                ref.submission = form.cleaned_data["statement"]
                ref.submitted_at = timezone.now()
                ref.token_digest = None
                ref.save(update_fields=["submission", "submitted_at", "token_digest"])
                audit(None, "external reference submitted", ref)
                received = True
            else:
                form.add_error("code", "This invitation code is invalid or has closed.")
    response = render(request, "campus/external_reference.html", {"form":form, "received":received})
    response["Referrer-Policy"] = "no-referrer"
    return response
