from datetime import date
from decimal import Decimal,InvalidOperation
from django.core.exceptions import ValidationError
from django.db.models import Sum
from . import models as m,services

def update(user,invoice_id,op,fields):
    invoice=m.Invoice.objects.get(pk=invoice_id)
    try:
        amount=Decimal(fields["amount"])
        valid=amount.is_finite() and 0<amount<=Decimal("99999999.99") and amount.quantize(Decimal(".01"))==amount
    except InvalidOperation: valid=False
    if not valid: raise ValidationError("Enter a positive GBP amount with at most two decimal places.")
    if op=="instalment":
        try: due=date.fromisoformat(fields["due"])
        except ValueError: raise ValidationError("Enter a valid due date.")
        entry=invoice.instalment_set.filter(due=due).first()
        if entry:
            if entry.amount!=amount: raise ValidationError("An instalment already exists on that date.")
            return
        planned=invoice.instalment_set.aggregate(total=Sum("amount"))["total"] or 0
        if planned+amount>invoice.amount: raise ValidationError("Instalments exceed the invoiced charge.")
        entry=invoice.instalment_set.create(amount=amount,due=due)
    else:
        if len(fields["reference"])>80 or len(fields["reason"])>250: raise ValidationError("Shorten the reference or reason.")
        match=dict(invoice=invoice,amount=amount,kind=fields["kind"],reason=fields["reason"])
        entry=m.LedgerAdjustment.objects.filter(reference=fields["reference"]).first()
        if entry:
            if any(getattr(entry,k)!=v for k,v in match.items()): raise ValidationError("Reference already used.")
            return
        if fields["kind"]!="Additional charge" and amount>services.balance(invoice): raise ValidationError("Credit exceeds the unpaid balance.")
        entry,added=m.LedgerAdjustment.objects.get_or_create(reference=fields["reference"],defaults={**match,"recorded_by":user})
        if not added:
            if any(getattr(entry,k)!=v for k,v in match.items()): raise ValidationError("Reference already used.")
            return
    services.audit(user,op,entry)
