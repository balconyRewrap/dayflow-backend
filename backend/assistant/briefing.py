from zoneinfo import ZoneInfo

from drf_spectacular.utils import extend_schema
from planning.api import PlanOutput, RiskSerializer
from planning.risks import available_minutes, evaluate_risks
from planning.services import current_plan
from planning.validator import Snapshot
from rest_framework import serializers
from rest_framework.response import Response
from rest_framework.views import APIView
from study.api import CheckInSerializer, TaskSerializer, selected_date
from study.time_windows import encode_windows

from .learning import clear_history, learning_summary


class BriefingSerializer(serializers.Serializer):
    date = serializers.DateField()
    timezone = serializers.CharField()
    plan = PlanOutput()
    tasks = TaskSerializer(many=True)
    risks = RiskSerializer(many=True)
    availability_confirmed = serializers.BooleanField()
    available_minutes = serializers.IntegerField(allow_null=True)
    available_windows = serializers.ListField(child=serializers.DictField())
    check_in = CheckInSerializer(allow_null=True)
    suggested_budgets = serializers.DictField(child=serializers.IntegerField())
    history_hints = serializers.ListField(child=serializers.DictField())
    reminders_enabled = serializers.BooleanField()


class BriefingView(APIView):
    @extend_schema(responses=BriefingSerializer)
    def get(self, request, date=None):
        state = Snapshot(request.user, selected_date(date))
        account = state.account
        tasks = sorted(
            state.tasks.values(),
            key=lambda task: (
                task.deadline is None,
                task.deadline or state.now,
                task.pk,
            ),
        )
        return Response(
            {
                "date": state.day.isoformat(),
                "timezone": ZoneInfo(account.timezone).key,
                "plan": current_plan(state),
                "tasks": TaskSerializer(tasks[:30], many=True).data,
                "risks": evaluate_risks(account, state.now),
                "availability_confirmed": state.availability is not None,
                "available_minutes": available_minutes(state)
                if state.availability is not None
                else None,
                "available_windows": encode_windows(state.free),
                "check_in": CheckInSerializer(state.check_in).data
                if state.check_in
                else None,
                "suggested_budgets": {"low": 60, "normal": 120, "high": 180},
                "history_hints": learning_summary(account, state.now),
                "reminders_enabled": account.reminders_enabled,
            }
        )


class ClearLearningView(APIView):
    @extend_schema(request=None, responses={204: None})
    def post(self, request):
        clear_history(request.user.pk)
        return Response(status=204)
