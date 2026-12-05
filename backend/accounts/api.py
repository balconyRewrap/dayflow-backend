from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from django.contrib.auth.password_validation import validate_password
from django.db import IntegrityError, transaction
from drf_spectacular.utils import extend_schema
from rest_framework import serializers, status
from rest_framework.exceptions import AuthenticationFailed
from rest_framework.generics import CreateAPIView, RetrieveUpdateAPIView
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView
from rest_framework_simplejwt.exceptions import TokenError
from rest_framework_simplejwt.serializers import TokenRefreshSerializer
from rest_framework_simplejwt.token_blacklist.models import OutstandingToken
from rest_framework_simplejwt.tokens import RefreshToken
from rest_framework_simplejwt.views import TokenObtainPairView, TokenRefreshView

from .models import Account


class AccountSerializer(serializers.ModelSerializer):
    rest_minutes = serializers.IntegerField(min_value=0, max_value=120, required=False)
    reminder_minutes = serializers.IntegerField(
        min_value=5, max_value=180, required=False
    )

    class Meta:
        model = Account
        fields = (
            "id",
            "email",
            "timezone",
            "rest_minutes",
            "use_history",
            "provider_processing_acknowledged",
            "reminders_enabled",
            "reminder_minutes",
            "morning_reminder_time",
            "planning_revision",
        )
        read_only_fields = ("id", "email", "planning_revision")

    def validate_timezone(self, value):
        try:
            ZoneInfo(value)
        except (ValueError, ZoneInfoNotFoundError) as error:
            raise serializers.ValidationError("Use a valid IANA timezone.") from error
        return value


class RegisterSerializer(AccountSerializer):
    email = serializers.EmailField()
    password = serializers.CharField(
        write_only=True, max_length=128, trim_whitespace=False
    )

    class Meta(AccountSerializer.Meta):
        fields = ("id", "email", "password", "timezone")
        read_only_fields = ("id",)
        extra_kwargs = {"timezone": {"required": False}}

    def validate(self, attrs):
        attrs["email"] = attrs["email"].strip().lower()
        validate_password(attrs["password"], Account(email=attrs["email"]))
        return attrs

    def create(self, validated_data):
        try:
            with transaction.atomic():
                return Account.objects.create_user(**validated_data)
        except IntegrityError as error:
            raise serializers.ValidationError(
                {"email": "An account already uses this email."}
            ) from error


class RegisterView(CreateAPIView):
    permission_classes = [AllowAny]
    serializer_class = RegisterSerializer
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "auth"


class LoginView(TokenObtainPairView):
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "auth"


class LockedRefreshSerializer(TokenRefreshSerializer):
    @transaction.atomic
    def validate(self, attrs):
        token = RefreshToken(attrs["refresh"])
        if (
            not Account.objects.select_for_update()
            .filter(pk=token["user_id"], is_active=True)
            .first()
        ):
            raise AuthenticationFailed("Sign in again.")
        return super().validate(attrs)


class RefreshView(TokenRefreshView):
    serializer_class = LockedRefreshSerializer
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "auth"


class LogoutInput(serializers.Serializer):
    refresh = serializers.CharField(max_length=4096)


class DeleteAccountInput(serializers.Serializer):
    password = serializers.CharField(
        max_length=128, trim_whitespace=False, write_only=True
    )
    confirm = serializers.BooleanField()


class LogoutView(APIView):
    @extend_schema(request=LogoutInput, responses={204: None})
    @transaction.atomic
    def post(self, request):
        data = LogoutInput(data=request.data)
        data.is_valid(raise_exception=True)
        Account.objects.select_for_update().get(pk=request.user.pk)
        try:
            token = RefreshToken(data.validated_data["refresh"])
        except TokenError as error:
            raise serializers.ValidationError(
                {"refresh": "Refresh token is invalid."}
            ) from error
        if token["user_id"] != str(request.user.pk):
            raise serializers.ValidationError({"refresh": "Refresh token is invalid."})
        token.blacklist()
        return Response(status=status.HTTP_204_NO_CONTENT)


class AccountView(RetrieveUpdateAPIView):
    serializer_class = AccountSerializer
    http_method_names = ["get", "patch", "delete", "head", "options"]

    def get_object(self):
        return self.request.user

    @transaction.atomic
    def perform_update(self, serializer):
        account = Account.objects.select_for_update().get(pk=self.request.user.pk)
        serializer.instance = account
        serializer.save(planning_revision=account.planning_revision + 1)

    @extend_schema(
        request=DeleteAccountInput,
        responses={204: None},
        description=(
            "Permanently delete the authenticated account and its data. "
            "Send an application/json body with confirm set to true and password "
            "set to the current account password."
        ),
    )
    @transaction.atomic
    def delete(self, request):
        data = DeleteAccountInput(data=request.data)
        data.is_valid(raise_exception=True)
        account = Account.objects.select_for_update().get(pk=request.user.pk)
        if not data.validated_data["confirm"] or not account.check_password(
            data.validated_data["password"]
        ):
            raise serializers.ValidationError(
                {"confirm": "Confirm deletion with your current password."}
            )
        OutstandingToken.objects.filter(user=account).delete()
        account.delete()
        return Response(status=204)
