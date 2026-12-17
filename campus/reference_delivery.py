"""Committed invitation delivery with a short worker lease and bounded retries."""

from base64 import urlsafe_b64encode
from datetime import timedelta
from hashlib import sha256
from uuid import uuid4

from django.conf import settings
from django.core.mail import EmailMessage
from django.db import connection, transaction
from django.db.models import Q
from django.utils.crypto import salted_hmac
from django.utils.timezone import now
from django.views.decorators.debug import sensitive_variables

from .models import ExternalReference, ReferenceDelivery
from .services import audit


State = ReferenceDelivery.State
OPEN_STATES = (State.QUEUED, State.SENDING)
RETRY_AFTER = tuple(timedelta(seconds=seconds) for seconds in (60, 300, 1800))
MAX_ATTEMPTS = len(RETRY_AFTER) + 1
LEASE = timedelta(minutes=2)


def digest(code):
    return sha256(code.strip().encode()).hexdigest()


def code_for(delivery):
    key = settings.REFERENCE_DELIVERY_KEY or settings.SECRET_KEY
    mac = salted_hmac("alderwick.external-reference", f"{delivery.invitation_id}:{delivery.nonce}",
                      secret=key, algorithm="sha256").digest()
    return urlsafe_b64encode(mac).rstrip(b"=").decode("ascii")


def void_queued(invitation):
    invitation.deliveries.filter(state__in=OPEN_STATES).update(
        state=State.SUPERSEDED, lease_token=None, lease_until=None,
    )


@transaction.atomic
def claim(delivery_id):
    reference_id = ReferenceDelivery.objects.values_list("invitation_id", flat=True).get(pk=delivery_id)
    invitation = ExternalReference.objects.select_for_update().get(pk=reference_id)
    delivery = invitation.deliveries.select_for_update().get(pk=delivery_id)
    timestamp = now()
    due = (delivery.state == State.QUEUED and delivery.available_at <= timestamp
           or delivery.state == State.SENDING and delivery.lease_until <= timestamp)
    if not due:
        return None
    if invitation.status != "Requested" or invitation.token_digest != digest(code_for(delivery)):
        delivery.state = State.SUPERSEDED
    elif delivery.attempts >= MAX_ATTEMPTS:
        delivery.state = State.FAILED
        delivery.error_category = "lease_expired"
        audit(None, "reference delivery failed", delivery, delivery.error_category)
    else:
        delivery.state = State.SENDING
        delivery.attempts += 1
        delivery.lease_token = uuid4()
        delivery.lease_until = timestamp + LEASE
        delivery.save(update_fields=["state", "attempts", "lease_token", "lease_until"])
        return delivery.lease_token
    delivery.lease_token = None
    delivery.lease_until = None
    delivery.save(update_fields=["state", "lease_token", "lease_until", "error_category"])
    return None


@transaction.atomic
def acknowledge(delivery_id, lease_token, accepted):
    reference_id = ReferenceDelivery.objects.values_list("invitation_id", flat=True).get(pk=delivery_id)
    invitation = ExternalReference.objects.select_for_update().get(pk=reference_id)
    delivery = invitation.deliveries.select_for_update().get(pk=delivery_id)
    if delivery.state != State.SENDING or delivery.lease_token != lease_token:
        return False
    delivery.lease_token = None
    delivery.lease_until = None
    timestamp = now()
    if accepted:
        delivery.state = State.ACCEPTED
        delivery.accepted_at = timestamp
        delivery.error_category = ""
        audit(None, "reference transport accepted", delivery)
    elif delivery.attempts >= MAX_ATTEMPTS:
        delivery.state = State.FAILED
        delivery.error_category = "transport"
        audit(None, "reference delivery failed", delivery, delivery.error_category)
    else:
        delivery.state = State.QUEUED
        delivery.error_category = "transport"
        delivery.available_at = timestamp + RETRY_AFTER[delivery.attempts - 1]
    delivery.save(update_fields=["state", "lease_token", "lease_until", "accepted_at", "error_category", "available_at"])
    return True


@sensitive_variables("code", "message")
def send(delivery_id, lease_token):
    delivery = ReferenceDelivery.objects.select_related("invitation").filter(
        pk=delivery_id, state=State.SENDING, lease_token=lease_token,
    ).first()
    if not delivery:
        return False
    invitation = delivery.invitation
    code = code_for(delivery)
    if invitation.status != "Requested" or invitation.token_digest != digest(code):
        return False
    message = EmailMessage(
        "Alderwick University reference request",
        f"Submit your confidential reference by {invitation.deadline} at "
        f"{settings.REFERENCE_PORTAL_ORIGIN.rstrip('/')}/reference/.\nInvitation code: {code}",
        settings.DEFAULT_FROM_EMAIL, [invitation.email],
        headers={"Message-ID": f"<reference-{delivery.nonce.hex}@alderwick.invalid>"},
    )
    try:
        return message.send() == 1
    except Exception:
        # Transport exceptions can contain recipient addresses or message text.
        return False


def dispatch(limit=100):
    if connection.in_atomic_block:
        raise RuntimeError("Reference delivery runs outside database transactions.")
    if not settings.REFERENCE_EMAIL_ENABLED or not settings.REFERENCE_PORTAL_ORIGIN:
        return 0
    timestamp = now()
    pending = list(ReferenceDelivery.objects.filter(
        Q(state=State.QUEUED, available_at__lte=timestamp) |
        Q(state=State.SENDING, lease_until__lte=timestamp),
    ).order_by("available_at", "pk").values_list("pk", flat=True)[:limit])
    attempted = 0
    for delivery_id in pending:
        lease_token = claim(delivery_id)
        if lease_token:
            accepted = send(delivery_id, lease_token)
            acknowledge(delivery_id, lease_token, accepted)
            attempted += 1
    return attempted
