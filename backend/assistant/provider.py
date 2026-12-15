import os

from openai import APIConnectionError, APIStatusError, OpenAI
from rest_framework.exceptions import APIException, PermissionDenied

LLM_TIMEOUT_SECONDS = 60


class ProviderUnavailable(APIException):
    status_code = 503
    default_code = "provider_unavailable"
    default_detail = "The provider is unavailable. Try again or continue manually."


class InvalidProviderOutput(APIException):
    status_code = 502
    default_code = "invalid_provider_output"
    default_detail = "The provider could not produce a verified response."


def require_acknowledgment(account):
    if not account.provider_processing_acknowledged:
        raise PermissionDenied(
            "Acknowledge external processing before using AI or transcription."
        )


def get_client(feature, timeout):
    key = os.getenv(f"DAYFLOW_{feature}_API_KEY") or os.getenv("OPENAI_API_KEY")
    if not key:
        raise ProviderUnavailable()
    return OpenAI(api_key=key, timeout=timeout, max_retries=0)


def transcribe_file(filename, content, media_type):
    try:
        with get_client("STT", 25) as client:
            response = client.audio.transcriptions.create(
                model=os.getenv("DAYFLOW_STT_MODEL", "gpt-transcribe"),
                file=(filename, content, media_type),
            )
    except (APIConnectionError, APIStatusError) as error:
        raise ProviderUnavailable() from error
    transcript = (getattr(response, "text", "") or "").strip()
    if not transcript or len(transcript) > 4000:
        raise InvalidProviderOutput(
            "No usable transcript. Try again or type your message."
        )
    return transcript
