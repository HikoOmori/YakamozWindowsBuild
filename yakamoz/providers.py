"""
Model-bağımsız LLM sağlayıcı katmanı.
=====================================

Tasarım ilkesi: **Tek bir ortak arayüz, birden fazla protokol.**

    LLMProvider.chat(messages, tools) -> (metin, tool_calls)

Hangi motoru takarsan tak (Ollama, LM Studio, llama.cpp, vLLM, OpenAI, Anthropic)
YAKAMOZ aynı sözleşmeyi görür. Böylece "odak" modele değil, edebi Türkçe
kimliğine ve yeteneklere kayar.

Araç çağrımları (tool calling) motor tarafından desteklenmiyorsa,
`ToolCallParser` modelin metnine gömülü JSON bloklarını ayıklayarak
aynı yeteneği yalnızca metin üzerinden de sağlar (fallback).
"""

from __future__ import annotations

import json
import re
import uuid
from dataclasses import dataclass, field
from typing import Any, Iterable

import requests

from .config import ProviderProfile


# ---------------------------------------------------------------------------
# Ortak veri tipleri
# ---------------------------------------------------------------------------
@dataclass
class ToolCall:
    id: str
    name: str
    arguments: dict[str, Any]

    @staticmethod
    def new(name: str, arguments: dict[str, Any] | None = None) -> "ToolCall":
        return ToolCall(id=f"call_{uuid.uuid4().hex[:8]}", name=name, arguments=arguments or {})


@dataclass
class ChatResult:
    """Bir model turunun sonucu."""
    content: str = ""
    tool_calls: list[ToolCall] = field(default_factory=list)
    model: str = ""
    raw: dict[str, Any] = field(default_factory=dict)


class ProviderError(RuntimeError):
    """Motor ile konuşulamadığında fırlatılır; sunucu bunu kullanıcıya anlaşılır dille iletir."""


# ---------------------------------------------------------------------------
# Fallback: metne gömülü araç çağrısı ayıklayıcı
# ---------------------------------------------------------------------------
class ToolCallParser:
    """
    Araç çağrısını native desteklemeyen modeller için iki güvenli yol sunar:

    1. Modelin JSON ürettiği ```tool ... ``` kod bloğu:
           ```tool
           {"name": "shell_calistir", "arguments": {"komut": "ls -la"}}
           ```
    2. {"tool": "...", "arguments": {...}} biçiminde çıplak JSON nesnesi.
    """

    _BLOCK = re.compile(r"```(?:tool|json)\s*(\{.*?\})\s*```", re.DOTALL)

    @classmethod
    def extract(cls, text: str) -> tuple[str, list[ToolCall]]:
        calls: list[ToolCall] = []

        def _grab(payload: str) -> None:
            try:
                data = json.loads(payload)
            except json.JSONDecodeError:
                return
            name = data.get("name") or data.get("tool")
            args = data.get("arguments") or data.get("params") or {}
            if isinstance(args, str):
                try:
                    args = json.loads(args)
                except json.JSONDecodeError:
                    args = {"input": args}
            if name:
                calls.append(ToolCall.new(name, args))

        # 1) kod blokları
        for match in cls._BLOCK.finditer(text):
            _grab(match.group(1))

        if calls:
            temiz = cls._BLOCK.sub("", text).strip()
            return temiz, calls

        # 2) çıplak JSON
        for match in re.finditer(r"\{[^{}]*\"(?:name|tool)\"\s*:.*?\}", text, re.DOTALL):
            _grab(match.group(0))
            if calls:
                break

        return text, calls


# ---------------------------------------------------------------------------
# Ortak arayüz
# ---------------------------------------------------------------------------
class LLMProvider:
    """Tüm sağlayıcıların uyduğu sözleşme."""

    kind = "base"

    def __init__(self, profile: ProviderProfile):
        self.profile = profile
        self.model = profile.model

    # --- alt sınıflar uygular ---
    def _raw_chat(self, messages: list[dict], tools: list[dict] | None, stream: bool) -> dict:
        raise NotImplementedError

    def list_models(self) -> list[str]:
        """Motorda yüklü modelleri listeler (mümkünse)."""
        return []

    # --- ortak davranış ---
    def chat(
        self,
        messages: list[dict],
        tools: list[dict] | None = None,
        stream: bool = False,
    ) -> ChatResult:
        if not self.model:
            raise ProviderError(
                "Model adı tanımlı değil. `yakamoz.config.json` içindeki "
                f"'{self.profile.name}' profilinin `model` alanını doldur "
                "(veya arayüzden bir model seç)."
            )
        try:
            data = self._raw_chat(messages, tools, stream)
        except requests.exceptions.ConnectionError as exc:
            raise ProviderError(
                f"'{self.profile.name}' motoruna ulaşılamadı ({self.profile.base_url}). "
                "Motor açık mı?"
            ) from exc
        except requests.exceptions.ReadTimeout as exc:
            raise ProviderError(
                f"'{self.profile.name}' yanıt vermedi (zaman aşımı). Model ilk yüklemede "
                "yavaş olabilir; tekrar deneyin."
            ) from exc

        result = self._parse(data)
        # Native araç çağrısı yoksa metne gömülü blokları ara
        if not result.tool_calls and result.content:
            temiz, calls = ToolCallParser.extract(result.content)
            if calls:
                result.content = temiz
                result.tool_calls = calls
        return result

    def _parse(self, data: dict) -> ChatResult:
        raise NotImplementedError

    def ping(self) -> bool:
        try:
            self.list_models()
            return True
        except Exception:
            return False


# ---------------------------------------------------------------------------
# OpenAI-uyumlu sağlayıcı: LM Studio, llama.cpp, vLLM, OpenAI, Groq, OpenRouter...
# ---------------------------------------------------------------------------
class OpenAIProvider(LLMProvider):
    kind = "openai"

    @property
    def _headers(self) -> dict[str, str]:
        headers = {"Content-Type": "application/json"}
        if self.profile.api_key:
            headers["Authorization"] = f"Bearer {self.profile.api_key}"
        return headers

    def list_models(self) -> list[str]:
        r = requests.get(f"{self.profile.base_url.rstrip('/')}/models",
                         headers=self._headers, timeout=5)
        r.raise_for_status()
        return [m.get("id", "") for m in r.json().get("data", [])]

    def _raw_chat(self, messages, tools, stream) -> dict:
        payload: dict[str, Any] = {
            "model": self.model,
            "messages": messages,
            "stream": False,
            "temperature": self.profile.temperature,
            "max_tokens": self.profile.max_tokens,
        }
        if tools and self.profile.supports_tools:
            payload["tools"] = tools
            payload["tool_choice"] = "auto"
        r = requests.post(f"{self.profile.base_url.rstrip('/')}/chat/completions",
                          headers=self._headers, json=payload,
                          timeout=(10, 300))
        r.raise_for_status()
        return r.json()

    def _parse(self, data: dict) -> ChatResult:
        choice = (data.get("choices") or [{}])[0]
        msg = choice.get("message", {}) or {}
        calls: list[ToolCall] = []
        for tc in msg.get("tool_calls") or []:
            fn = tc.get("function", {}) or {}
            args = fn.get("arguments")
            if isinstance(args, str):
                try:
                    args = json.loads(args)
                except json.JSONDecodeError:
                    args = {"input": args}
            calls.append(ToolCall(id=tc.get("id") or f"call_{uuid.uuid4().hex[:8]}",
                                  name=fn.get("name", ""), arguments=args or {}))
        return ChatResult(
            content=msg.get("content") or "",
            tool_calls=calls,
            model=data.get("model", self.model),
            raw=data,
        )


# ---------------------------------------------------------------------------
# Ollama sağlayıcısı
# ---------------------------------------------------------------------------
class OllamaProvider(LLMProvider):
    kind = "ollama"

    def list_models(self) -> list[str]:
        r = requests.get(f"{self.profile.base_url.rstrip('/')}/api/tags", timeout=5)
        r.raise_for_status()
        return [m.get("name", "") for m in r.json().get("models", [])]

    def _raw_chat(self, messages, tools, stream) -> dict:
        normalized = []
        for message in messages:
            content = message.get("content")
            if not isinstance(content, list):
                normalized.append(message); continue
            text_parts = [str(part.get("text", "")) for part in content if part.get("type") == "text"]
            images = []
            for part in content:
                if part.get("type") == "image_url":
                    url = part.get("image_url", {}).get("url", "")
                    if "," in url: images.append(url.split(",", 1)[1])
            converted = {key: value for key, value in message.items() if key != "content"}
            converted["content"] = "\n".join(text_parts)
            if images: converted["images"] = images
            normalized.append(converted)
        payload: dict[str, Any] = {
            "model": self.model,
            "messages": normalized,
            "stream": False,
            "options": {
                "temperature": self.profile.temperature,
                "num_predict": self.profile.max_tokens,
            },
        }
        if tools and self.profile.supports_tools:
            payload["tools"] = tools
        r = requests.post(f"{self.profile.base_url.rstrip('/')}/api/chat",
                          json=payload, timeout=(10, 300))
        r.raise_for_status()
        return r.json()

    def _parse(self, data: dict) -> ChatResult:
        msg = data.get("message", {}) or {}
        calls: list[ToolCall] = []
        for tc in msg.get("tool_calls") or []:
            fn = tc.get("function", {}) or {}
            args = fn.get("arguments", {})
            if isinstance(args, str):
                try:
                    args = json.loads(args)
                except json.JSONDecodeError:
                    args = {"input": args}
            calls.append(ToolCall.new(fn.get("name", ""), args))
        return ChatResult(
            content=msg.get("content") or "",
            tool_calls=calls,
            model=data.get("model", self.model),
            raw=data,
        )


# ---------------------------------------------------------------------------
# Anthropic sağlayıcısı
# ---------------------------------------------------------------------------
class AnthropicProvider(LLMProvider):
    kind = "anthropic"

    def list_models(self) -> list[str]:
        r = requests.get(f"{self.profile.base_url.rstrip('/')}/v1/models",
                         headers=self._headers, timeout=5)
        r.raise_for_status()
        return [m.get("id", "") for m in r.json().get("data", [])]

    @property
    def _headers(self) -> dict[str, str]:
        return {
            "x-api-key": self.profile.api_key,
            "anthropic-version": "2023-06-01",
            "Content-Type": "application/json",
        }

    def _split_system(self, messages: list[dict]) -> tuple[str, list[dict]]:
        system = "\n\n".join(m["content"] for m in messages if m["role"] == "system")
        convo = []
        for m in messages:
            if m["role"] == "system":
                continue
            role = "assistant" if m["role"] == "assistant" else "user"
            content = m["content"]
            if isinstance(content, list):
                converted = []
                for part in content:
                    if part.get("type") == "text":
                        converted.append({"type": "text", "text": part.get("text", "")})
                    elif part.get("type") == "image_url":
                        url = part.get("image_url", {}).get("url", "")
                        if url.startswith("data:") and ";base64," in url:
                            header, data = url.split(",", 1); media_type = header[5:].split(";", 1)[0]
                            converted.append({"type": "image", "source": {"type": "base64", "media_type": media_type, "data": data}})
                content = converted
            convo.append({"role": role, "content": content})
        return system, convo

    def _raw_chat(self, messages, tools, stream) -> dict:
        system, convo = self._split_system(messages)
        payload: dict[str, Any] = {
            "model": self.model,
            "system": system,
            "messages": convo,
            "max_tokens": self.profile.max_tokens,
            "temperature": self.profile.temperature,
        }
        if tools and self.profile.supports_tools:
            payload["tools"] = [
                {"name": t["function"]["name"],
                 "description": t["function"].get("description", ""),
                 "input_schema": t["function"].get("parameters", {"type": "object", "properties": {}})}
                for t in tools
            ]
        r = requests.post(f"{self.profile.base_url.rstrip('/')}/v1/messages",
                          headers=self._headers, json=payload, timeout=(10, 300))
        r.raise_for_status()
        return r.json()

    def _parse(self, data: dict) -> ChatResult:
        text_parts, calls = [], []
        for block in data.get("content", []):
            if block.get("type") == "text":
                text_parts.append(block.get("text", ""))
            elif block.get("type") == "tool_use":
                calls.append(ToolCall.new(block.get("name", ""), block.get("input", {})))
        return ChatResult(content="\n".join(text_parts), tool_calls=calls,
                          model=data.get("model", self.model), raw=data)


# ---------------------------------------------------------------------------
# Fabrika
# ---------------------------------------------------------------------------
_REGISTRY: dict[str, type[LLMProvider]] = {
    "openai": OpenAIProvider,
    "ollama": OllamaProvider,
    "anthropic": AnthropicProvider,
}


def build_provider(profile: ProviderProfile) -> LLMProvider:
    """Profilin `kind` alanına göre doğru sağlayıcıyı üretir."""
    cls = _REGISTRY.get(profile.kind)
    if cls is None:
        raise ProviderError(
            f"Bilinmeyen sağlayıcı türü: '{profile.kind}'. "
            f"Desteklenenler: {', '.join(_REGISTRY)}"
        )
    return cls(profile)
