import hashlib
import json

from config.api import Conflict
from django.core.serializers.json import DjangoJSONEncoder
from rest_framework.exceptions import ValidationError

from .models import IdempotentWrite


def idempotent_write(account, operation, key, payload, write):
    """Run inside the transaction holding the account lock."""
    if not key or len(key) > 128 or not key.isascii():
        raise ValidationError(
            {"Idempotency-Key": "Set a stable key of up to 128 ASCII characters."}
        )
    normalized = json.dumps(
        payload, sort_keys=True, separators=(",", ":"), cls=DjangoJSONEncoder
    )
    digest = hashlib.sha256(normalized.encode()).hexdigest()
    match = IdempotentWrite.objects.filter(
        owner=account, operation=operation, key=key
    ).first()
    if match:
        if match.digest != digest:
            raise Conflict(
                "This key was used with different data.", code="idempotency_conflict"
            )
        return match.result
    result = write()
    IdempotentWrite.objects.create(
        owner=account, operation=operation, key=key, digest=digest, result=result
    )
    return result
