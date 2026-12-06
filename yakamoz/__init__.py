"""
🌙 YAKAMOZ — Edebi Türkçe Agent Platformu
=========================================

YAKAMOZ, belirli bir modele bağlı kalmayan; yerel (Ollama, LM Studio, llama.cpp...)
veya uzak (OpenAI-uyumlu, Anthropic...) herhangi bir dili/lLM'i arkasına alıp,
odağını "edebi Türkçe" üslubuna kilitleyen ve modele **sistem yetkisi**
(shell, dosya sistemi, ağ, sözlük) verebilen bir agent çekirdeğidir.

Katmanlar:
    config      -> Model ve yetki yapılandırması (yakamoz.config.json / .env)
    providers   -> Model-bağımsız LLM arayüzü (her şey OpenAI/Ollama şemalarına çevrilir)
    persona     -> Edebi Türkçe sistem talimatı (asıl "focus" burada)
    tools       -> Sistem yetkisi veren araçlar + onay (approval) mekanizması
    agent       -> Araç çağrımlı konuşma döngüsü
    server      -> FastAPI + Web UI
"""

from .config import CONFIG, Config, load_config
from .agent import YakamozAgent
from .persona import build_system_prompt, PERSONA_NAME

__all__ = [
    "CONFIG",
    "Config",
    "load_config",
    "YakamozAgent",
    "build_system_prompt",
    "PERSONA_NAME",
]

__version__ = "3.0.0"
