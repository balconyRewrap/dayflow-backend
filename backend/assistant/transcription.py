import hashlib
import json
import logging
import math
import subprocess
import tempfile
import wave
from io import BytesIO
from pathlib import Path

from config.api import Conflict
from django.core.cache import cache
from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.exceptions import (
    APIException,
    UnsupportedMediaType,
    ValidationError,
)
from rest_framework.parsers import MultiPartParser
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from . import provider

MAX_BYTES = 25 * 1024 * 1024
MAX_SECONDS = 300
logger = logging.getLogger(__name__)


class AudioTooLarge(APIException):
    status_code = 413
    default_code = "upload_too_large"
    default_detail = "Upload at most 25 MiB of audio."


def validated_media(upload):
    if upload.size > MAX_BYTES:
        raise AudioTooLarge()
    content = upload.read(MAX_BYTES + 1)
    if len(content) > MAX_BYTES:
        raise AudioTooLarge()
    media_type = upload.content_type
    if media_type in {"audio/wav", "audio/x-wav"} and content[:4] == b"RIFF":
        try:
            with wave.open(BytesIO(content)) as audio:
                frames = audio.getnframes()
                duration = frames / audio.getframerate()
                if 0 < duration <= MAX_SECONDS:
                    expected = frames * audio.getnchannels() * audio.getsampwidth()
                    if len(audio.readframes(frames)) != expected:
                        raise wave.Error("Truncated frames")
        except (wave.Error, EOFError, ZeroDivisionError) as error:
            raise ValidationError({"audio": "The WAV file is invalid."}) from error
        filename, media_type = "recording.wav", "audio/wav"
    elif (
        media_type in {"audio/mp4", "audio/m4a", "audio/x-m4a"}
        and content[4:8] == b"ftyp"
    ):
        duration = probe_aac(content)
        filename, media_type = "recording.m4a", "audio/mp4"
    else:
        raise UnsupportedMediaType(media_type or "unknown", "Use M4A/AAC or WAV audio.")
    if not math.isfinite(duration) or not 0 < duration <= MAX_SECONDS:
        raise ValidationError(
            {"audio": "Audio duration must be between zero and 300 seconds."}
        )
    return filename, content, media_type


def probe_aac(content):
    with tempfile.TemporaryDirectory(prefix="dayflow-audio-") as directory:
        path = Path(directory) / "recording.m4a"
        path.write_bytes(content)
        try:
            report = subprocess.run(
                [
                    "ffprobe",
                    "-v",
                    "error",
                    "-protocol_whitelist",
                    "file",
                    "-f",
                    "mov",
                    "-show_entries",
                    "format=duration:stream=codec_name,codec_type",
                    "-of",
                    "json",
                    str(path),
                ],
                capture_output=True,
                check=True,
                timeout=20,
            )
            result = json.loads(report.stdout)
            if result["streams"] != [{"codec_name": "aac", "codec_type": "audio"}]:
                raise ValueError("Expected one AAC stream")
            return float(result["format"]["duration"])
        except FileNotFoundError as error:
            raise provider.ProviderUnavailable(
                "M4A validation is unavailable. Use WAV or typed input."
            ) from error
        except subprocess.TimeoutExpired as error:
            logger.warning(
                "assistant_audio_probe_timeout timeout_seconds=%s", error.timeout
            )
            raise provider.ProviderUnavailable(
                "Audio validation timed out. Retry the recording or use typed input."
            ) from error
        except (subprocess.SubprocessError, ValueError, KeyError) as error:
            stderr = getattr(error, "stderr", None) or b""
            logger.warning(
                "assistant_audio_probe_rejected error=%r stderr=%r",
                error,
                stderr[:1000],
            )
            raise ValidationError({"audio": "The M4A file is invalid."}) from error


class Upload(serializers.Serializer):
    audio = serializers.FileField()


class Transcript(serializers.Serializer):
    transcript = serializers.CharField()


class TranscribeView(APIView):
    parser_classes = [MultiPartParser]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "provider"

    def handle_exception(self, exc):
        response = super().handle_exception(exc)
        if response.status_code == 400:
            logger.warning(
                "assistant_transcribe_rejected request_id=%s content_type=%s length=%s detail=%s",
                self.request.request_id,
                self.request.content_type,
                self.request.META.get("CONTENT_LENGTH"),
                getattr(exc, "detail", None),
            )
        return response

    @extend_schema(request=Upload, responses=Transcript)
    def post(self, request):
        provider.require_acknowledgment(request.user)
        try:
            if int(request.META.get("CONTENT_LENGTH") or "0") > MAX_BYTES + 64 * 1024:
                raise AudioTooLarge()
        except ValueError as error:
            raise ValidationError({"audio": "Invalid upload length."}) from error
        data = Upload(data=request.data)
        data.is_valid(raise_exception=True)
        upload = data.validated_data["audio"]
        try:
            filename, content, media_type = validated_media(upload)
        finally:
            upload.close()
        digest = hashlib.sha256(content).hexdigest()
        lock_key = f"transcription:{request.user.pk}:{digest}"
        if not cache.add(lock_key, True, 40):
            raise Conflict(
                "This audio is already being transcribed.",
                code="transcription_in_progress",
            )
        try:
            return Response(
                {"transcript": provider.transcribe_file(filename, content, media_type)}
            )
        finally:
            cache.delete(lock_key)
