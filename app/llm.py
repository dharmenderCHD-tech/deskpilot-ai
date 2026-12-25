import json
import re

import httpx


OPENAI_API_BASE_URL = "https://api.openai.com/v1"


class LLMUnavailableError(RuntimeError):
    pass


class LLMResponseError(RuntimeError):
    pass


class OpenAIProvider:
    def __init__(self, api_key, base_url, model):
        self.api_key = api_key
        self.base_url = (base_url or OPENAI_API_BASE_URL).rstrip("/")
        self.model = model

    def generate_structured(self, system_prompt, user_prompt):
        if not self.api_key:
            raise LLMUnavailableError("OPENAI_API_KEY is not configured")
        if self.base_url != OPENAI_API_BASE_URL:
            raise LLMUnavailableError(
                f"OPENAI_BASE_URL must be {OPENAI_API_BASE_URL}"
            )
        if not self.model:
            raise LLMUnavailableError("LLM_MODEL is not configured")
        try:
            response = httpx.post(
                f"{OPENAI_API_BASE_URL}/chat/completions",
                headers={"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json"},
                json={
                    "model": self.model,
                    "messages": [
                        {"role": "system", "content": system_prompt},
                        {"role": "user", "content": user_prompt},
                    ],
                    "response_format": {"type": "json_object"},
                },
                timeout=20,
            )
            response.raise_for_status()
            response_data = response.json()
            print(
                "Generated response:",
                response_data["choices"][0]["message"]["content"]
            )
        except httpx.HTTPStatusError as exc:
            message = self._api_error_message(exc.response)
            message = message.replace(self.api_key, "[REDACTED]")
            message = re.sub(r"(?i)bearer\s+\S+", "Bearer [REDACTED]", message)
            raise LLMUnavailableError(
                f"OpenAI API returned HTTP {exc.response.status_code}: {message}"
            ) from exc
        except httpx.RequestError as exc:
            raise LLMUnavailableError(
                f"Could not connect to OpenAI API ({type(exc).__name__})"
            ) from exc

        try:
            payload = response.json()
            content = payload["choices"][0]["message"]["content"]
            return json.loads(content)
        except (KeyError, IndexError, TypeError, json.JSONDecodeError) as exc:
            raise LLMResponseError("OpenAI API returned an invalid response") from exc

    @staticmethod
    def _api_error_message(response):
        try:
            error = response.json().get("error", {})
            message = error.get("message")
            code = error.get("code")
            if isinstance(message, str) and message.strip():
                return f"{message.strip()[:500]}" + (
                    f" (code: {code})" if isinstance(code, str) and code else ""
                )
        except (ValueError, AttributeError):
            pass
        return "The API rejected the request; check the configured model and API credentials."


def create_provider(app):
    return OpenAIProvider(
        app.config.get("OPENAI_API_KEY", ""),
        app.config.get("OPENAI_BASE_URL", OPENAI_API_BASE_URL),
        app.config.get("LLM_MODEL", ""),
    )
