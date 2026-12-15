import json
import logging
import os

from django.db import transaction
from drf_spectacular.utils import extend_schema
from planning.api import ProposalOutput
from rest_framework import serializers
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView
from study.api import selected_date
from study.services import lock_account

from .dialogue import chat, conversation_for
from .scheduling import generate

logger = logging.getLogger(__name__)


class GenerateInput(serializers.Serializer):
    date = serializers.DateField()
    base_revision = serializers.IntegerField(min_value=0)


class GenerateOutput(serializers.Serializer):
    kind = serializers.ChoiceField(choices=["proposal", "clarification", "infeasible"])
    message = serializers.CharField()
    proposal = ProposalOutput(allow_null=True)


class GenerateView(APIView):
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "provider"
    replan = False

    @extend_schema(request=GenerateInput, responses=GenerateOutput)
    def post(self, request):
        data = GenerateInput(data=request.data)
        data.is_valid(raise_exception=True)
        day = selected_date(data.validated_data["date"].isoformat(), request.user)
        return Response(
            generate(
                request.user,
                day,
                data.validated_data["base_revision"],
                replan=self.replan,
            )
        )


class MessageInput(GenerateInput):
    message = serializers.CharField(max_length=4000)
    conversation_id = serializers.UUIDField(required=False)


class MessageOutput(GenerateOutput):
    kind = serializers.ChoiceField(
        choices=["proposal", "clarification", "infeasible", "explanation"]
    )
    conversation_id = serializers.UUIDField()


class MessageView(APIView):
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "provider"

    @extend_schema(request=MessageInput, responses=MessageOutput)
    def post(self, request):
        data = MessageInput(data=request.data)
        data.is_valid(raise_exception=True)
        values = data.validated_data
        day = selected_date(values["date"].isoformat(), request.user)
        request.user.request_id = getattr(request, "request_id", None)
        result = chat(
            request.user,
            day,
            values["base_revision"],
            values["message"],
            values.get("conversation_id"),
        )
        if os.getenv("DJANGO_SETTINGS_MODULE", "").endswith("development"):
            logger.warning(
                "assistant_http_response request_id=%s status=200 body=%s",
                getattr(request, "request_id", None),
                json.dumps(result, ensure_ascii=False, default=str),
            )
        return Response(result)


class ConversationOutput(serializers.Serializer):
    id = serializers.UUIDField()
    entries = serializers.ListField(child=serializers.DictField())


class ConversationView(APIView):
    @extend_schema(responses=ConversationOutput)
    def get(self, request, conversation_id):
        value = conversation_for(request.user, conversation_id)
        return Response(ConversationOutput(value).data)

    @extend_schema(responses={204: None})
    @transaction.atomic
    def delete(self, request, conversation_id):
        account = lock_account(request.user.pk)
        conversation_for(account, conversation_id).delete()
        return Response(status=204)
