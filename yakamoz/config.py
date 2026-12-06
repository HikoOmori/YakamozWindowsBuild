"""
YAKAMOZ yapılandırma katmanı.

Hiçbir model adı artık koda gömülü değildir. Her şey `yakamoz.config.json`
dosyasından (yoksa ortam değişkenlerinden, yoksa güvenli varsayılanlardan) okunur.
Böylece "odak" model değil, edebi Türkçe üslubudur; model ise değiştirilebilir bir
motordur (Ollama / LM Studio / llama.cpp / OpenAI-uyumlu / Anthropic ...).
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field, asdict
from pathlib import Path
import sys
from typing import Any

def _find_runtime_dir() -> Path:
    """Find the project root both from source and a standalone Nuitka bundle."""
    module_path = Path(__file__).resolve()
    candidates = [
        module_path.parent.parent,
        module_path.parent,
        Path(sys.argv[0]).resolve().parent,
        Path(sys.argv[0]).resolve().parent.parent,
    ]
    for candidate in candidates:
        if (candidate / "assets").is_dir() and (candidate / "YakamozStudioRules.md").is_file():
            return candidate
    return module_path.parent.parent


BASE_DIR = _find_runtime_dir()
CONFIG_PATH = BASE_DIR / "yakamoz.config.json"
PERSONA_PATH = BASE_DIR / "persona.md"
USERDATA_DIR = BASE_DIR / "UserData"
SKILLS_DIR = BASE_DIR / "Skills"
SKILLS_STATE_PATH = BASE_DIR / "skills.json"


# ---------------------------------------------------------------------------
# Sağlayıcı (provider) profilleri
# ---------------------------------------------------------------------------
# Her profil, farklı bir motoru *aynı* arayüze bağlar. Model adı profilde tutulur,
# koda gömülmez. `kind` alanı hangi protokolün konuşulacağını belirler:
#   "openai"      -> /v1/chat/completions (LM Studio, llama.cpp, vLLM, OpenAI, Groq...)
#   "ollama"      -> /api/chat             (Ollama)
#   "anthropic"   -> /v1/messages          (Claude)
@dataclass
class ProviderProfile:
    name: str = "Yerel Motor"
    kind: str = "openai"                      # openai | ollama | anthropic
    base_url: str = "http://localhost:1234/v1"
    model: str = ""
    api_key: str = ""                          # yerel motorlarda boş olabilir
    temperature: float = 0.5
    max_tokens: int = 700
    supports_tools: bool = True                # model araç (function calling) destekliyor mu?

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _default_profiles() -> dict[str, ProviderProfile]:
    """Kutudan çıkan hazır profiller. Hepsi 'yerel makinem' mantığıyla kurgulandı."""
    return {
        "lmstudio": ProviderProfile(
            name="LM Studio (yerel)",
            kind="openai",
            base_url="http://localhost:1234/v1",
            model="",
            supports_tools=True,
        ),
        "ollama": ProviderProfile(
            name="Ollama (yerel)",
            kind="ollama",
            base_url="http://localhost:11434",
            model="",
            supports_tools=True,
        ),
        "llamacpp": ProviderProfile(
            name="llama.cpp / vLLM (yerel)",
            kind="openai",
            base_url="http://localhost:8080/v1",
            model="",
            supports_tools=False,
        ),
    }


@dataclass
class Config:
    # Aktif profil adı (profiles içinden bir anahtar)
    active_provider: str = "lmstudio"
    profiles: dict[str, ProviderProfile] = field(default_factory=_default_profiles)

    # --- Yetki (sistem erişimi) ayarları ---
    # "read_only"  : sadece okuma/arama araçları çalışır, sistem değiştirilemez
    # "ask"        : tehlikeli araçlar için onay istenir (önerilen)
    # "full"       : tüm araçlar onay beklemeden çalışır (dikkat!)
    permission_mode: str = "ask"

    # Yerel modelin internet araçlarını kullanma biçimi: blocked | ask | allowed
    network_mode: str = "ask"

    # İnternet isteğinin taşıma yolu: kalkan | proxy | direct
    network_route: str = "kalkan"

    # Yakamoz Kalkan ve arama sağlayıcısı ayarları
    kalkan_mode: str = "balanced"                 # strict | balanced | permissive
    network_tools: list[str] = field(default_factory=lambda: ["web_ara", "web_sayfa_oku", "sozluk_ara"])
    search_provider: str = "duckduckgo"            # duckduckgo | searxng | brave
    search_endpoint: str = ""
    search_api_key: str = ""
    audit_enabled: bool = True

    # Uygulama arka plandayken yanıt tamamlanınca masaüstü bildirimi gösterilsin mi?
    notifications_enabled: bool = True

    # Onay gerektiren araçlar. Boş bırakılırsa tools.py içindeki DANGEROUS listesi kullanılır.
    approval_tools: list[str] = field(default_factory=list)

    # Kabuk komutlarının çalışacağı dizin (boşsa proje kökü)
    workspace: str = ""

    # Komut başına zaman aşımı (saniye)
    command_timeout: int = 25

    # Her turda izin verilen en fazla araç çağrısı (sonsuz döngü koruması)
    max_tool_iterations: int = 5

    # Hafızada tutulacak en fazla mesaj
    max_history: int = 24

    # Web UI ve oturum ayarları
    host: str = "127.0.0.1"
    port: int = 8000

    # Masaüstü uygulaması ayarları
    theme: str = "cosmic_blue"
    ui_scale: float = 1.5
    font_family: str = "Segoe UI"
    custom_font_path: str = ""
    custom_colors: dict[str, str] = field(default_factory=dict)
    background_image_path: str = ""
    # Uygulama kurulum ekranı olmadan doğrudan sohbetle açılır.
    setup_completed: bool = True

    @property
    def provider(self) -> ProviderProfile:
        return self.profiles.get(self.active_provider, _default_profiles()["lmstudio"])

    def profile(self, name: str | None = None) -> ProviderProfile:
        key = name or self.active_provider
        return self.profiles.get(key, self.provider)


def _apply_env(cfg: Config) -> Config:
    """Ortam değişkenleri config dosyasını geçersiz kılar (deploy/CI için)."""
    if os.getenv("YAKAMOZ_PROVIDER"):
        cfg.active_provider = os.environ["YAKAMOZ_PROVIDER"]
    if os.getenv("YAKAMOZ_PERMISSION_MODE"):
        cfg.permission_mode = os.environ["YAKAMOZ_PERMISSION_MODE"]
    if os.getenv("YAKAMOZ_NETWORK_MODE"):
        cfg.network_mode = os.environ["YAKAMOZ_NETWORK_MODE"]
    if os.getenv("YAKAMOZ_NETWORK_ROUTE"):
        cfg.network_route = os.environ["YAKAMOZ_NETWORK_ROUTE"]
    if os.getenv("YAKAMOZ_SEARCH_PROVIDER"):
        cfg.search_provider = os.environ["YAKAMOZ_SEARCH_PROVIDER"]
    if os.getenv("YAKAMOZ_WORKSPACE"):
        cfg.workspace = os.environ["YAKAMOZ_WORKSPACE"]
    if os.getenv("YAKAMOZ_PORT"):
        cfg.port = int(os.environ["YAKAMOZ_PORT"])
    if os.getenv("OLLAMA_HOST"):
        cfg.profiles["ollama"].base_url = os.environ["OLLAMA_HOST"]
    if os.getenv("LMSTUDIO_HOST"):
        cfg.profiles["lmstudio"].base_url = os.environ["LMSTUDIO_HOST"]
    if os.getenv("OPENAI_API_KEY"):
        cfg.profiles["lmstudio"].api_key = os.environ["OPENAI_API_KEY"]
    return cfg


def load_config(path: Path | str | None = None) -> Config:
    """Config'i diskten yükler; dosya yoksa varsayılanları yazıp döndürür."""
    p = Path(path) if path else CONFIG_PATH
    cfg = Config()
    if p.exists():
        try:
            raw = json.loads(p.read_text(encoding="utf-8"))
            cfg.active_provider = raw.get("active_provider", cfg.active_provider)
            cfg.permission_mode = raw.get("permission_mode", cfg.permission_mode)
            cfg.network_mode = raw.get("network_mode", cfg.network_mode)
            cfg.network_route = raw.get("network_route", cfg.network_route)
            cfg.kalkan_mode = raw.get("kalkan_mode", cfg.kalkan_mode)
            cfg.network_tools = raw.get("network_tools", cfg.network_tools)
            if "web_sayfa_oku" not in cfg.network_tools:
                cfg.network_tools.append("web_sayfa_oku")
            cfg.search_provider = raw.get("search_provider", cfg.search_provider)
            cfg.search_endpoint = raw.get("search_endpoint", cfg.search_endpoint)
            cfg.search_api_key = raw.get("search_api_key", cfg.search_api_key)
            cfg.audit_enabled = raw.get("audit_enabled", cfg.audit_enabled)
            cfg.notifications_enabled = raw.get("notifications_enabled", cfg.notifications_enabled)
            cfg.approval_tools = raw.get("approval_tools", cfg.approval_tools)
            cfg.workspace = raw.get("workspace", cfg.workspace)
            cfg.command_timeout = raw.get("command_timeout", cfg.command_timeout)
            cfg.max_tool_iterations = raw.get("max_tool_iterations", cfg.max_tool_iterations)
            cfg.max_history = raw.get("max_history", cfg.max_history)
            cfg.host = raw.get("host", cfg.host)
            cfg.port = raw.get("port", cfg.port)
            cfg.theme = raw.get("theme", cfg.theme)
            cfg.ui_scale = float(raw.get("ui_scale", cfg.ui_scale))
            cfg.font_family = raw.get("font_family", cfg.font_family)
            cfg.custom_font_path = raw.get("custom_font_path", cfg.custom_font_path)
            cfg.custom_colors = raw.get("custom_colors", cfg.custom_colors)
            cfg.background_image_path = raw.get("background_image_path", cfg.background_image_path)
            cfg.setup_completed = raw.get("setup_completed", cfg.setup_completed)

            for name, prof in raw.get("profiles", {}).items():
                base = cfg.profiles.get(name, ProviderProfile(name=name))
                for key, value in prof.items():
                    if hasattr(base, key):
                        setattr(base, key, value)
                cfg.profiles[name] = base
        except Exception as exc:  # bozuk config projeyi düşürmesin
            print(f"[yakamoz.config] Uyarı: config okunamadı ({exc}), varsayılanlar kullanılıyor.")

    cfg = _apply_env(cfg)

    # İlk çalıştırmada örnek config dosyasını yaz ki kullanıcı neyi değiştireceğini görsün.
    if not p.exists():
        try:
            p.write_text(json.dumps(_serialize(cfg), ensure_ascii=False, indent=2), encoding="utf-8")
        except Exception:
            pass
    return cfg


def _serialize(cfg: Config) -> dict[str, Any]:
    return {
        "active_provider": cfg.active_provider,
        "permission_mode": cfg.permission_mode,
        "network_mode": cfg.network_mode,
        "network_route": cfg.network_route,
        "kalkan_mode": cfg.kalkan_mode,
        "network_tools": cfg.network_tools,
        "search_provider": cfg.search_provider,
        "search_endpoint": cfg.search_endpoint,
        "search_api_key": cfg.search_api_key,
        "audit_enabled": cfg.audit_enabled,
        "notifications_enabled": cfg.notifications_enabled,
        "approval_tools": cfg.approval_tools,
        "workspace": cfg.workspace,
        "command_timeout": cfg.command_timeout,
        "max_tool_iterations": cfg.max_tool_iterations,
        "max_history": cfg.max_history,
        "host": cfg.host,
        "port": cfg.port,
        "theme": cfg.theme,
        "ui_scale": cfg.ui_scale,
        "font_family": cfg.font_family,
        "custom_font_path": cfg.custom_font_path,
        "custom_colors": cfg.custom_colors,
        "background_image_path": cfg.background_image_path,
        "setup_completed": cfg.setup_completed,
        "profiles": {name: prof.to_dict() for name, prof in cfg.profiles.items()},
    }


def save_config(cfg: Config, path: Path | str | None = None) -> None:
    p = Path(path) if path else CONFIG_PATH
    p.write_text(json.dumps(_serialize(cfg), ensure_ascii=False, indent=2), encoding="utf-8")


CONFIG: Config = load_config()
