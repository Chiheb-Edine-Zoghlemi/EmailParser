import logging
import time
from typing import TypeVar

from pydantic import BaseModel

from app.core.config import get_settings

logger = logging.getLogger(__name__)
ModelType = TypeVar("ModelType", bound=BaseModel)


class GeminiConfigurationError(RuntimeError):
    pass


class GeminiClient:
    """Thin structured-output wrapper around the official Google Gen AI SDK."""

    def __init__(self, client=None) -> None:
        self.settings = get_settings()
        self._client = client

    def _get_client(self):
        if not self.settings.gemini_api_key:
            raise GeminiConfigurationError("GEMINI_API_KEY is not configured in the backend environment.")
        if not self.settings.gemini_model:
            raise GeminiConfigurationError("GEMINI_MODEL is not configured in the backend environment.")
        if self._client is None:
            from google import genai

            self._client = genai.Client(api_key=self.settings.gemini_api_key)
        return self._client

    def generate(
        self,
        prompt: str,
        response_schema: type[ModelType],
        *,
        max_output_tokens: int = 4096,
    ) -> ModelType:
        from google.genai import types

        client = self._get_client()
        last_error: Exception | None = None
        for attempt in range(3):
            try:
                response = client.models.generate_content(
                    model=self.settings.gemini_model,
                    contents=prompt,
                    config=types.GenerateContentConfig(
                        response_mime_type="application/json",
                        response_schema=response_schema,
                        temperature=0.1,
                        max_output_tokens=max_output_tokens,
                    ),
                )
                parsed = getattr(response, "parsed", None)
                if isinstance(parsed, response_schema):
                    return parsed
                if parsed is not None:
                    return response_schema.model_validate(parsed)
                response_text = getattr(response, "text", None)
                if not response_text:
                    raise ValueError("Gemini returned an empty structured response.")
                return response_schema.model_validate_json(response_text)
            except Exception as exc:
                last_error = exc
                status_code = getattr(exc, "code", None)
                try:
                    status_code = int(status_code)
                except (TypeError, ValueError):
                    status_code = None
                if status_code is not None and 400 <= status_code < 500 and status_code not in {408, 429}:
                    break
                if attempt == 2:
                    break
                logger.warning("Gemini request failed; retrying attempt %s", attempt + 2)
                time.sleep(2**attempt)
        raise RuntimeError("Gemini could not produce a valid structured response.") from last_error
