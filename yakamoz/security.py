"""Yakamoz Kalkan: modelden bağımsız araç güvenliği ve denetim katmanı."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .config import BASE_DIR, Config

RISK_LEVELS = {"low": 1, "medium": 2, "high": 3, "critical": 4}
TOOL_RISK = {"dosya_oku": "low", "web_ara": "low", "web_sayfa_oku": "medium", "sozluk_ara": "low", "dosya_yaz": "medium", "dosya_sil": "high", "shell_calistir": "high"}
NETWORK_TOOLS = {"web_ara", "web_sayfa_oku", "sozluk_ara"}
BLOCKED_COMMANDS = re.compile(r"(?:\brm\s+-rf\b|\bsudo\b|\bshutdown\b|\breboot\b|\bmkfs(?:\.|\s)|\bdd\s+if=|:\(\)\s*\{)", re.IGNORECASE)


@dataclass(frozen=True)
class SecurityDecision:
    risk: str
    allowed: bool
    requires_approval: bool
    reason: str


def _path_outside_workspace(tool: str, arguments: dict[str, Any], config: Config) -> bool:
    path_value = arguments.get("yol")
    if not path_value or tool not in {"dosya_oku", "dosya_yaz", "dosya_sil"}:
        return False
    workspace = Path(config.workspace) if config.workspace else BASE_DIR
    candidate = (workspace / str(path_value)).resolve() if not Path(str(path_value)).is_absolute() else Path(str(path_value)).resolve()
    try:
        candidate.relative_to(workspace.resolve())
        return False
    except ValueError:
        return True


def evaluate(tool: str, arguments: dict[str, Any], config: Config) -> SecurityDecision:
    risk = TOOL_RISK.get(tool, "critical")
    if tool in NETWORK_TOOLS:
        if tool not in config.network_tools:
            return SecurityDecision("critical", False, False, "Bu internet aracı Yakamoz Kalkan ayarlarından kapatıldı.")
        if config.network_mode == "blocked":
            return SecurityDecision("critical", False, False, "İnternet erişimi ayarlardan engellendi.")
        if config.network_mode == "ask" or config.kalkan_mode == "strict":
            return SecurityDecision("medium", True, True, "İnternet aracı için kullanıcı onayı gerekiyor.")
    if _path_outside_workspace(tool, arguments, config):
        return SecurityDecision("critical", False, False, "Çalışma alanı dışındaki yola erişim engellendi.")
    if tool == "shell_calistir" and BLOCKED_COMMANDS.search(str(arguments.get("komut", ""))):
        return SecurityDecision("critical", False, False, "Kritik kabuk komutu Yakamoz Kalkan tarafından engellendi.")
    if config.permission_mode == "read_only" and RISK_LEVELS[risk] > RISK_LEVELS["low"]:
        return SecurityDecision(risk, False, False, "Salt okunur modda bu işlem değişiklik yapabileceği için engellendi.")
    approval = config.permission_mode == "ask" and RISK_LEVELS[risk] >= RISK_LEVELS["medium"]
    return SecurityDecision(risk, True, approval, f"Risk seviyesi: {risk}.")


def audit(tool: str, arguments: dict[str, Any], decision: SecurityDecision, outcome: str) -> None:
    # Kullanıcı isterse denetim izini kapatabilir; varsayılan açık kalır.
    try:
        from .config import CONFIG
        if not CONFIG.audit_enabled:
            return
        folder = BASE_DIR / "UserData"; folder.mkdir(parents=True, exist_ok=True)
        record = {"time": datetime.now(timezone.utc).isoformat(), "tool": tool, "arguments": arguments, "risk": decision.risk, "allowed": decision.allowed, "approval": decision.requires_approval, "outcome": outcome}
        with (folder / "security_audit.jsonl").open("a", encoding="utf-8") as stream:
            stream.write(json.dumps(record, ensure_ascii=False) + "\n")
    except OSError:
        pass
