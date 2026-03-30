"""LLM routing layer.

Dispatches tasks to either:
- Cloud provider (Anthropic Claude or OpenAI-compatible) — active default
- Local vLLM (OpenAI-compatible API) — plug in when your instance is running

Routing is config-driven per task type. To switch a task to local vLLM:
  1. Start your vLLM server (e.g. `vllm serve meta-llama/...`)
  2. Set routing.<task_type>: "local" in config.yaml
"""

from __future__ import annotations

import os
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from .config import LLMConfig


class LLMRouter:
    """Routes LLM completions to the appropriate provider based on task type."""

    def __init__(self, config: LLMConfig) -> None:
        self.config = config
        self._anthropic_client: Any = None
        self._openai_client: Any = None
        self._local_client: Any = None

    def get_provider(self, task_type: str) -> str:
        return self.config.routing.get(task_type, "cloud")

    def complete(
        self,
        task_type: str,
        messages: list[dict[str, str]],
        max_tokens: int = 1024,
        temperature: float = 0.1,
    ) -> str:
        """Run a chat completion, routing to the correct provider."""
        provider = self.get_provider(task_type)
        if provider == "local":
            return self._complete_local(messages, max_tokens, temperature)
        return self._complete_cloud(messages, max_tokens, temperature)

    # ------------------------------------------------------------------
    # Cloud dispatch
    # ------------------------------------------------------------------

    def _complete_cloud(
        self, messages: list[dict[str, str]], max_tokens: int, temperature: float
    ) -> str:
        if self.config.cloud_provider == "anthropic":
            return self._complete_anthropic(messages, max_tokens, temperature)
        return self._complete_openai_compat(
            messages, max_tokens, temperature,
            api_key_env=self.config.cloud_api_key_env,
            model=self.config.cloud_model,
            base_url=self.config.cloud_base_url,
            client_attr="_openai_client",
        )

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

    def _complete_openai_compat(
        self,
        messages: list[dict[str, str]],
        max_tokens: int,
        temperature: float,
        *,
        api_key_env: str,
        model: str,
        base_url: str | None,
        client_attr: str,
    ) -> str:
        from openai import OpenAI

        client = getattr(self, client_attr)
        if client is None:
            kwargs: dict[str, Any] = {"api_key": os.environ.get(api_key_env, "dummy")}
            if base_url:
                kwargs["base_url"] = base_url
            client = OpenAI(**kwargs)
            setattr(self, client_attr, client)

        response = client.chat.completions.create(
            model=model,
            messages=messages,  # type: ignore[arg-type]
            max_tokens=max_tokens,
            temperature=temperature,
        )
        return response.choices[0].message.content or ""

    # ------------------------------------------------------------------
    # Local vLLM dispatch
    # ------------------------------------------------------------------

    def _complete_local(
        self, messages: list[dict[str, str]], max_tokens: int, temperature: float
    ) -> str:
        return self._complete_openai_compat(
            messages, max_tokens, temperature,
            api_key_env="VLLM_API_KEY",  # vLLM doesn't require a real key
            model=self.config.local_model,
            base_url=self.config.local_url,
            client_attr="_local_client",
        )

    # ------------------------------------------------------------------
    # Health checks
    # ------------------------------------------------------------------

    def cloud_available(self) -> bool:
        """Return True if the cloud API key env var is set."""
        return bool(os.environ.get(self.config.cloud_api_key_env))

    def local_available(self) -> bool:
        """Return True if the local vLLM server responds to a health check."""
        try:
            import httpx
            r = httpx.get(f"{self.config.local_url}/models", timeout=2.0)
            return r.status_code == 200
        except Exception:
            return False
