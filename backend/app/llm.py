"""Groq client wrapper returning schema-constrained JSON.

The API key is read from the environment and never logged or returned. Any
failure is raised as LLMError with a short, key-free reason so the pipeline can
switch to its degraded or offline path.
"""
from __future__ import annotations

import json
from typing import Callable, Protocol

from .config import GroqSettings, groq_settings


class LLMError(Exception):
    def __init__(self, kind: str, detail: str = ""):
        super().__init__(f"{kind}: {detail}" if detail else kind)
        self.kind = kind          # not_configured | api_error | timeout | rate_limited | invalid_json | refused


class StructuredLLM(Protocol):
    model: str

    def __call__(self, prompt: str, schema_name: str, schema: dict) -> dict: ...


class GroqLLM:
    """Callable: (prompt, schema_name, schema) → parsed JSON object."""

    def __init__(self, settings: GroqSettings | None = None):
        self.settings = settings or groq_settings()
        self.model = self.settings.model
        self._client = None

    def _get_client(self):
        if not self.settings.configured:
            raise LLMError("not_configured", "GROQ_API_KEY is not set")
        if self._client is None:
            from groq import Groq
            self._client = Groq(api_key=self.settings.api_key, timeout=self.settings.timeout_s, max_retries=1)
        return self._client

    def __call__(self, prompt: str, schema_name: str, schema: dict) -> dict:
        import groq
        client = self._get_client()
        s = self.settings
        try:
            resp = client.chat.completions.create(
                model=s.model,
                # Groq recommends putting all instructions in the user message for reasoning models.
                messages=[{"role": "user", "content": prompt}],
                temperature=s.temperature,
                max_completion_tokens=s.max_completion_tokens,
                response_format={"type": "json_schema",
                                 "json_schema": {"name": schema_name, "strict": True, "schema": schema}},
                extra_body={"reasoning_effort": s.reasoning_effort, "include_reasoning": False},
            )
        except groq.APITimeoutError as e:
            raise LLMError("timeout", type(e).__name__) from None
        except groq.RateLimitError as e:
            raise LLMError("rate_limited", type(e).__name__) from None
        except groq.APIStatusError as e:
            raise LLMError("api_error", f"HTTP {e.status_code}") from None
        except groq.APIError as e:
            raise LLMError("api_error", type(e).__name__) from None
        content = resp.choices[0].message.content if resp.choices else None
        if not content:
            raise LLMError("invalid_json", "empty response")
        try:
            data = json.loads(content)
        except json.JSONDecodeError:
            raise LLMError("invalid_json", "response is not JSON") from None
        if not isinstance(data, dict):
            raise LLMError("invalid_json", "response is not a JSON object")
        return data


def fake_llm(responses: dict[str, object] | Callable[[str, str], object], model: str = "fake-model"):
    """Test double. `responses` maps schema_name → dict (or Exception to raise),
    or is a function (prompt, schema_name) → dict | Exception."""
    class _Fake:
        def __init__(self):
            self.model = model
            self.calls: list[tuple[str, str]] = []

        def __call__(self, prompt, schema_name, schema):
            self.calls.append((schema_name, prompt))
            r = responses(prompt, schema_name) if callable(responses) else responses[schema_name]
            if isinstance(r, list):
                r = r.pop(0) if len(r) > 1 else r[0]
            if isinstance(r, Exception):
                raise r
            return json.loads(json.dumps(r))
    return _Fake()
