"""
Agent Orkestrasyonu
===================

Ajan, kullanıcı mesajını alır; edebi Türkçe kimliğiyle harmanlar; model gerekiyorsa
araç çağırır, sonuçları toplar ve nihai cevabı *aynı sesle* yazar.

Araç onayı burada yönetilir: `agent.adim(...)` bir jeneratör döndürür; dışarıya
sırasıyla şu olayları fışkırır:
    {"tip": "cevap",   "metin": ...}                 -> nihai cevap hazır
    {"tip": "onay",    "arac": ..., "arguman": ..., "gerekce": ...,
                       "bekleyen": {...}}            -> kullanıcı onayı bekleniyor
    {"tip": "arac",    "arac": ..., "sonuc": ...}    -> araç çalıştı, bilgi amaçlı
    {"tip": "hata",    "metin": ...}                 -> motor/bağlantı hatası
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any, Generator

from .config import Config
from .culture import baglam as kultur_baglam
from .memory import context as bellek_baglam
from .persona import build_system_prompt
from .providers import ChatResult, LLMProvider, ProviderError, ToolCall, build_provider
from .security import audit as kalkan_kaydet, evaluate as kalkan_degerlendir
from .tools import Tool, build_tools, needs_approval, tool_schemas


@dataclass
class BekleyenOnay:
    """Onay bekleyen bir araç çağrısının durumu."""
    call: ToolCall
    messages: list[dict] = field(default_factory=list)


class YakamozAgent:
    """
    Tek bir kullanıcı oturumunun beyni. Hafızayı RAM'de tutar (sunucu kalıcılığı ayrı).
    """

    def __init__(self, username: str, config: Config, provider: LLMProvider | None = None):
        self.username = username
        self.config = config
        self.provider = provider or build_provider(config.provider)
        self.tools: dict[str, Tool] = build_tools(config)
        self.history: list[dict] = []
        self._bekleyen: BekleyenOnay | None = None

    # ------------------------------------------------------------------
    # Sistem talimatı her zaman edebi Türkçe kimliğinden üretilir
    # ------------------------------------------------------------------
    def _sistem_talimati(self, extra_context: str = "") -> str:
        return build_system_prompt(
            username=self.username,
            tool_names=list(self.tools.keys()),
            native_tools=self.provider.profile.supports_tools,
            permission_mode=self.config.permission_mode,
            network_mode=self.config.network_mode,
            workspace=str(self.tools[next(iter(self.tools))].workspace) if self.tools else "",
            extra_context=extra_context,
        )

    def _ensure_system(self) -> None:
        if not self.history or self.history[0].get("role") != "system":
            self.history.insert(0, {"role": "system", "content": self._sistem_talimati()})

    def _kisalt(self) -> None:
        """Sistem talimatını koruyup konuşmayı max_history'de tutar."""
        if len(self.history) > self.config.max_history:
            self.history = [self.history[0]] + self.history[-(self.config.max_history - 1):]

    @staticmethod
    def _metin(content: Any) -> str:
        if isinstance(content, list):
            return "\n".join(str(part.get("text", "")) for part in content if part.get("type") == "text").strip()
        return str(content)

    # ------------------------------------------------------------------
    # Ana akış
    # ------------------------------------------------------------------
    def akis(self, mesaj: str | list[dict],) -> Generator[dict[str, Any], Any, None]:
        """
        Kullanıcı mesajını işler ve olayları üretir.
        Onay gerektiğinde durur; `.onayla_ve_devam()` ile kaldığı yerden sürer.
        """
        self._ensure_system()
        self.history.append({"role": "user", "content": mesaj})

        yield from self._tur_dongusu()

    def onayla_ve_devam(self, onay: bool) -> Generator[dict[str, Any], Any, None]:
        """Bekleyen araç çağrısını onaylar/reddeder ve döngüye geri döner."""
        if not self._bekleyen:
            yield {"tip": "hata", "metin": "Onay bekleyen bir işlem yok."}
            return

        bekleyen = self._bekleyen
        self._bekleyen = None
        call = bekleyen.call
        self.history = bekleyen.messages

        if onay:
            sonuc = self._calistir(call)
            karar = kalkan_degerlendir(call.name, call.arguments, self.config)
            kalkan_kaydet(call.name, call.arguments, karar, "approved_and_executed")
            yield {"tip": "arac", "arac": call.name, "arguman": call.arguments, "sonuc": sonuc}
            self.history.append({
                "role": "tool",
                "tool_call_id": call.id,
                "name": call.name,
                "content": sonuc,
            })
        else:
            karar = kalkan_degerlendir(call.name, call.arguments, self.config)
            kalkan_kaydet(call.name, call.arguments, karar, "rejected")
            yield {"tip": "arac", "arac": call.name, "arguman": call.arguments,
                   "sonuc": "Kullanıcı bu işlemi reddetti."}
            self.history.append({
                "role": "tool",
                "tool_call_id": call.id,
                "name": call.name,
                "content": "Kullanıcı bu aracı çalıştırmayı reddetti. Alternatif bir yol öner veya kullanıcıya sor.",
            })

        yield from self._tur_dongusu()

    # ------------------------------------------------------------------
    # İç döngü
    # ------------------------------------------------------------------
    def _tur_dongusu(self) -> Generator[dict[str, Any], Any, None]:
        son_kullanici = next((self._metin(m.get("content", "")) for m in reversed(self.history) if m.get("role") == "user"), "")
        if self.history and self.history[0].get("role") == "system":
            cultural = kultur_baglam(str(son_kullanici))
            memory = bellek_baglam(str(son_kullanici))
            extra = "\n\n".join(part for part in (cultural, memory) if part)
            self.history[0]["content"] = self._sistem_talimati(extra)
        for _ in range(self.config.max_tool_iterations):
            try:
                sonuc: ChatResult = self.provider.chat(
                    self.history,
                    tools=tool_schemas(self.tools),
                )
            except ProviderError as exc:
                yield {"tip": "hata", "metin": str(exc)}
                return
            except Exception as exc:  # beklenmedik hata
                yield {"tip": "hata", "metin": f"Beklenmeyen hata: {exc}"}
                return

            # Araç çağrısı yok -> nihai cevap
            if not sonuc.tool_calls:
                cevap = sonuc.content.strip() or "(boş yanıt)"
                self.history.append({"role": "assistant", "content": cevap})
                self._kisalt()
                yield {"tip": "cevap", "metin": cevap}
                return

            # Asistanın araç isteğini geçmişe yaz (OpenAI şeması)
            self.history.append({
                "role": "assistant",
                "content": sonuc.content or "",
                "tool_calls": [
                    {
                        "id": c.id,
                        "type": "function",
                        "function": {"name": c.name, "arguments": json.dumps(c.arguments, ensure_ascii=False)},
                    }
                    for c in sonuc.tool_calls
                ],
            })

            # Araçları sırayla ele al; onay gereken ilkiyle dur ve bekle
            for call in sonuc.tool_calls:
                arac = self.tools.get(call.name)
                if arac is None:
                    self.history.append({
                        "role": "tool", "tool_call_id": call.id, "name": call.name,
                        "content": f"'{call.name}' diye bir araç yok. Mevcut araçlar: {', '.join(self.tools)}",
                    })
                    continue

                karar = kalkan_degerlendir(call.name, call.arguments, self.config)
                if not karar.allowed:
                    sonuc_metni = f"Yakamoz Kalkan engelledi: {karar.reason}"
                    kalkan_kaydet(call.name, call.arguments, karar, "blocked")
                    self.history.append({"role": "tool", "tool_call_id": call.id, "name": call.name, "content": sonuc_metni})
                    yield {"tip": "kalkan", "arac": call.name, "risk": karar.risk, "sonuc": sonuc_metni}
                    continue

                if karar.requires_approval or needs_approval(arac, self.config):
                    # Durumu sakla, onay iste
                    self._bekleyen = BekleyenOnay(call=call, messages=list(self.history))
                    kalkan_kaydet(call.name, call.arguments, karar, "approval_requested")
                    yield {
                        "tip": "onay",
                        "arac": arac.name,
                        "arguman": call.arguments,
                        "gerekce": self._gerekce(arac, call),
                    }
                    return

                sonuc_metni = self._calistir(call)
                yield {"tip": "arac", "arac": call.name, "arguman": call.arguments, "sonuc": sonuc_metni}
                self.history.append({
                    "role": "tool", "tool_call_id": call.id, "name": call.name,
                    "content": sonuc_metni,
                })

        # Döngü sınırı aşıldı
        yield {"tip": "hata", "metin": "Araç döngüsü sınırına ulaşıldı; işlem durduruldu."}

    # ------------------------------------------------------------------
    def _calistir(self, call: ToolCall) -> str:
        arac = self.tools.get(call.name)
        if arac is None:
            return f"Bilinmeyen araç: {call.name}"
        try:
            return arac.run(**call.arguments)
        except TypeError as exc:
            return f"Araç parametreleri hatalı ({call.name}): {exc}"
        except PermissionError as exc:
            return f"Yetki reddi: {exc}"
        except Exception as exc:
            return f"Araç çalışırken hata ({call.name}): {exc}"

    @staticmethod
    def _gerekce(arac: Tool, call: ToolCall) -> str:
        ozet = ", ".join(f"{k}={v!r}" for k, v in call.arguments.items())
        return f"'{arac.name}' aracı çalıştırılmak isteniyor ({arac.danger} yetkisi). Parametreler: {ozet}"

    # ------------------------------------------------------------------
    @property
    def onay_bekliyor(self) -> bool:
        return self._bekleyen is not None
