"""LLM routing layer.

Default: local vLLM (Qwen3-14B-AWQ on 3090) for scoring/parsing/extraction.
Fallback: Anthropic Claude for heavy generation tasks (resume tailoring, cover letters).

Routing is config-driven per task type — change routing.<task> in config.yaml.

Qwen3 notes:
- Model supports a thinking mode that emits <think>...</think> before the answer.
  We suppress it via extra_body for structured tasks (faster, fewer tokens).
- If thinking tokens slip through anyway, _strip_thinking() cleans them.
- Keep max_tokens modest (400) and descriptions truncated (1500 chars) for 3090.
"""

from __future__ import annotations

import logging
import os
import re
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from .config import LLMConfig

logger = logging.getLogger(__name__)


class LLMRouter:
    """Routes LLM completions to the appropriate provider based on task type."""

    def __init__(self, config: LLMConfig) -> None:
        self.config = config
        self._anthropic_client: Any = None
        self._openai_client: Any = None   # cloud OpenAI-compat
        self._local_client: Any = None    # local vLLM

    def get_provider(self, task_type: str) -> str:
        return self.config.routing.get(task_type, "local")

    def complete(
        self,
        task_type: str,
        messages: list[dict[str, str]],
        max_tokens: int | None = None,
        temperature: float = 0.0,
    ) -> str:
        """Run a chat completion, routing to the correct provider.

        max_tokens defaults to local_max_tokens for local, 1024 for cloud.
        """
        provider = self.get_provider(task_type)
        if provider == "local":
            mt = max_tokens if max_tokens is not None else self.config.local_max_tokens
            return self._complete_local(messages, mt, temperature)
        mt = max_tokens if max_tokens is not None else 1024
        return self._complete_cloud(messages, mt, temperature)

    # ------------------------------------------------------------------
    # Local vLLM (primary)
    # ------------------------------------------------------------------

    def _complete_local(
        self, messages: list[dict[str, str]], max_tokens: int, temperature: float
    ) -> str:
        from openai import OpenAI

        if self._local_client is None:
            self._local_client = OpenAI(
                base_url=self.config.local_url,
                api_key=os.environ.get("VLLM_API_KEY", "dummy"),
            )

        # Suppress Qwen3 thinking tokens for structured tasks — keeps output clean
        # and saves tokens on the 3090. Falls back gracefully if server ignores it.
        extra_body: dict[str, Any] = {
            "chat_template_kwargs": {"enable_thinking": False},
        }

        response = self._local_client.chat.completions.create(
            model=self.config.local_model,
            messages=messages,  # type: ignore[arg-type]
            max_tokens=max_tokens,
            temperature=temperature,
            extra_body=extra_body,
        )
        raw = response.choices[0].message.content or ""
        return _strip_thinking(raw)

    # ------------------------------------------------------------------
    # Cloud (fallback / heavy tasks)
    # ------------------------------------------------------------------

    def _complete_cloud(
        self, messages: list[dict[str, str]], max_tokens: int, temperature: float
    ) -> str:
        if self.config.cloud_provider == "anthropic":
            return self._complete_anthropic(messages, max_tokens, temperature)
        return self._complete_openai_cloud(messages, max_tokens, temperature)

    def _complete_anthropic(
        self, messages: list[dict[str, str]], max_tokens: int, temperature: float
    ) -> str:
        import anthropic

        if self._anthropic_client is None:
            api_key = os.environ.get(self.config.cloud_api_key_env)
            self._anthropic_client = anthropic.Anthropic(api_key=api_key)

        system = next((m["content"] for m in messages if m["role"] == "system"), None)
        chat_messages = [
            {"role": m["role"], "content": m["content"]}
            for m in messages
            if m["role"] != "system"
        ]

        kwargs: dict[str, Any] = {
            "model": self.config.cloud_model,
            "max_tokens": max_tokens,
            "messages": chat_messages,
        }
        if system:
            kwargs["system"] = system

        response = self._anthropic_client.messages.create(**kwargs)
        return response.content[0].text

    def _complete_openai_cloud(
        self, messages: list[dict[str, str]], max_tokens: int, temperature: float
    ) -> str:
        from openai import OpenAI

        if self._openai_client is None:
            kwargs: dict[str, Any] = {
                "api_key": os.environ.get(self.config.cloud_api_key_env, "dummy"),
            }
            if self.config.cloud_base_url:
                kwargs["base_url"] = self.config.cloud_base_url
            self._openai_client = OpenAI(**kwargs)

        response = self._openai_client.chat.completions.create(
            model=self.config.cloud_model,
            messages=messages,  # type: ignore[arg-type]
            max_tokens=max_tokens,
            temperature=temperature,
        )
        return response.choices[0].message.content or ""

    # ------------------------------------------------------------------
    # Health checks
    # ------------------------------------------------------------------

    def local_available(self) -> bool:
        """Return True if the local vLLM server is reachable and serving models."""
        try:
            import httpx
            r = httpx.get(f"{self.config.local_url}/models", timeout=3.0)
            return r.status_code == 200
        except Exception:
            return False

    def cloud_available(self) -> bool:
        """Return True if the cloud API key env var is set."""
        return bool(os.environ.get(self.config.cloud_api_key_env))

    def status(self) -> str:
        """Human-readable status string for display."""
        local_ok = self.local_available()
        cloud_ok = self.cloud_available()
        parts = []
        if local_ok:
            parts.append(f"local ({self.config.local_model})")
        if cloud_ok:
            parts.append(f"cloud ({self.config.cloud_provider}/{self.config.cloud_model})")
        if not parts:
            return "unavailable — keyword fallback active"
        return " + ".join(parts)


# ---------------------------------------------------------------------------
# Qwen3 thinking-token cleanup
# ---------------------------------------------------------------------------

_THINK_RE = re.compile(r"<think>.*?</think>", re.DOTALL | re.IGNORECASE)


def _strip_thinking(text: str) -> str:
    """Remove <think>...</think> blocks that Qwen3 may emit even when disabled."""
    return _THINK_RE.sub("", text).strip()
