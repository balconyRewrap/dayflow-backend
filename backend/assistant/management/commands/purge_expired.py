from datetime import timedelta

from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone
from planning.models import IdempotentWrite, PlanProposal
from rest_framework_simplejwt.token_blacklist.models import OutstandingToken

from assistant.models import Conversation


class Command(BaseCommand):
    help = "Remove expired credentials and retained assistant details. Preserve study history."

    @transaction.atomic
    def handle(self, *args, **options):
        now = timezone.now()
        cutoff = now - timedelta(days=30)
        for query in (
            OutstandingToken.objects.filter(expires_at__lt=now),
            Conversation.objects.filter(updated_at__lt=cutoff),
            PlanProposal.objects.filter(expires_at__lt=cutoff),
            IdempotentWrite.objects.filter(created_at__lt=cutoff),
        ):
            query.delete()
        self.stdout.write("Expired credentials and retained details purged.")
