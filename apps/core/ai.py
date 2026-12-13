from __future__ import annotations

import json
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from .models import AISettings

QUOTA_ERROR_CODES = {
    "billing_hard_limit_reached",
    "billing_not_active",
    "insufficient_funds",
    "insufficient_quota",
    "quota_exceeded",
    "resource_exhausted",
}


class AIServiceError(Exception):
    pass


class AIQuotaExhausted(AIServiceError):
    pass


class AIRateLimited(AIServiceError):
    pass


def _provider_error_code(body: bytes) -> str:
    try:
        payload = json.loads(body)
    except (json.JSONDecodeError, UnicodeDecodeError):
        return ""
    error = payload.get("error", {}) if isinstance(payload, dict) else {}
    if not isinstance(error, dict):
        return ""
    return str(error.get("code") or error.get("type") or "").lower()


def complete(
    config: AISettings,
    *,
    system_prompt: str,
    user_prompt: str,
    max_tokens: int,
) -> str:
    api_url = getattr(config, "effective_api_url", config.api_url)
    model = getattr(config, "effective_model", config.model)
    api_key = getattr(config, "effective_api_key", config.api_key)
    request_body = json.dumps(
        {
            "model": model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            "temperature": 0.35,
            "max_tokens": max_tokens,
        },
        ensure_ascii=False,
    ).encode("utf-8")
    request = Request(
        api_url,
        data=request_body,
        headers={
            "Accept": "application/json",
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        },
        method="POST",
    )

    try:
        with urlopen(request, timeout=20) as response:
            response_body = response.read()
    except HTTPError as error:
        code = _provider_error_code(error.read())
        if error.code == 402 or code in QUOTA_ERROR_CODES:
            raise AIQuotaExhausted from None
        if error.code == 429:
            raise AIRateLimited from None
        if error.code in (401, 403):
            raise AIServiceError(
                "The AI provider rejected its credentials. Contact the site administrator."
            ) from None
        raise AIServiceError(
            f"The AI provider request failed (HTTP {error.code})."
        ) from None
    except (TimeoutError, URLError):
        raise AIServiceError(
            "The AI provider is unavailable right now. Your CV was not changed."
        ) from None

    try:
        payload = json.loads(response_body)
        content = payload["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError, json.JSONDecodeError, UnicodeDecodeError):
        raise AIServiceError("The AI provider returned an unreadable response.") from None

    if not isinstance(content, str) or not content.strip():
        raise AIServiceError("The AI provider returned an empty response.")
    return content.strip()
