from __future__ import annotations

import json
import time
import urllib.error
import urllib.request
from typing import Any, Protocol


class LLMError(RuntimeError):
    """Raised when an LLM request cannot be completed."""


class LLMClient(Protocol):
    def complete(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]],
    ) -> dict[str, Any]: ...


class OpenAICompatibleClient:
    """Small dependency-free client for compatible Chat Completions APIs."""

    def __init__(
        self,
        base_url: str,
        api_key: str,
        model: str,
        timeout_seconds: float = 60,
        max_retries: int = 3,
        thinking: str | None = None,
        reasoning_effort: str | None = None,
    ) -> None:
        if not base_url.strip():
            raise ValueError("LLM_BASE_URL 不能为空。")
        if not api_key.strip():
            raise ValueError("LLM_API_KEY 不能为空。")
        if not model.strip():
            raise ValueError("LLM_MODEL 不能为空。")
        self.usage = []
        self.attempts = 0
        self.url = f"{base_url.rstrip('/')}/chat/completions"
        self.api_key = api_key
        self.model = model
        self.timeout_seconds = timeout_seconds
        self.max_retries = max(1, max_retries)
        if thinking not in {None, "enabled", "disabled"}:
            raise ValueError("LLM_THINKING 只能是 enabled 或 disabled。")
        if reasoning_effort not in {None, "none", "low", "high", "max"}:
            raise ValueError("LLM_REASONING_EFFORT 只能是 none、low、high 或 max。")
        self.thinking = thinking
        self.reasoning_effort = reasoning_effort

    def complete(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]],
    ) -> dict[str, Any]:
        payload = {
            "model": self.model,
            "messages": messages,
            "tools": tools,
            "tool_choice": "auto",
        }
        if self.thinking is not None:
            payload["thinking"] = {"type": self.thinking}
        if self.reasoning_effort is not None:
            payload["reasoning_effort"] = self.reasoning_effort
        if self.thinking != "enabled":
            payload["temperature"] = 0.1
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")

        last_error: Exception | None = None
        for attempt in range(self.max_retries):
            self.attempts += 1
            request = urllib.request.Request(
                self.url,
                data=body,
                method="POST",
                headers={
                    "Authorization": f"Bearer {self.api_key}",
                    "Content-Type": "application/json",
                },
            )
            try:
                with urllib.request.urlopen(request, timeout=self.timeout_seconds) as response:
                    response_data = json.loads(response.read().decode("utf-8"))
                message = self._extract_message(response_data)
                usage = response_data.get("usage") or {}
                total = usage.get("total_tokens") if isinstance(usage, dict) else None
                self.usage.append(total if isinstance(total, int) else None)
                return message
            except urllib.error.HTTPError as exc:
                last_error = LLMError(f"模型接口返回 HTTP {exc.code}")
                if exc.code != 429 and exc.code < 500:
                    break
            except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
                last_error = LLMError(f"模型接口请求失败：{exc}")

            if attempt + 1 < self.max_retries:
                time.sleep(0.5 * (2**attempt))

        raise last_error or LLMError("模型接口请求失败。")

    @staticmethod
    def _extract_message(payload: dict[str, Any]) -> dict[str, Any]:
        try:
            message = payload["choices"][0]["message"]
        except (KeyError, IndexError, TypeError) as exc:
            raise LLMError("模型响应缺少 choices[0].message。") from exc
        if not isinstance(message, dict):
            raise LLMError("模型响应中的 message 格式不正确。")
        normalized = {
            "role": "assistant",
            "content": OpenAICompatibleClient._normalize_content(message.get("content")),
            "tool_calls": message.get("tool_calls") or [],
        }
        reasoning_content = message.get("reasoning_content")
        if reasoning_content is not None:
            normalized["reasoning_content"] = reasoning_content
        return normalized

    @staticmethod
    def _normalize_content(content: Any) -> str:
        if content is None:
            return ""
        if isinstance(content, str):
            return content
        if isinstance(content, list):
            pieces = []
            for item in content:
                if isinstance(item, dict) and isinstance(item.get("text"), str):
                    pieces.append(item["text"])
            return "\n".join(pieces)
        return str(content)


class DemoReviewClient:
    """Select deterministic local AST checks without network access."""
