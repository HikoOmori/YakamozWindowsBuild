"""Yakamoz Bellek: seçici kullanıcı bağlamı.

User.md insan tarafından okunabilir ana kaynaktır. Bu modül, dosyadaki maddeleri
mesajla ilgilerine göre puanlayarak yalnızca gerekli olanları seçer.
"""

from __future__ import annotations

import json
import re
import unicodedata
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from .config import BASE_DIR


USER_PATH = BASE_DIR / "User.md"
META_PATH = BASE_DIR / "UserMemory.json"


@dataclass
class MemoryEntry:
    text: str
    importance: float = 1.0
    updated_at: str = ""
    uses: int = 0


def _normalize(text: str) -> str:
    value = unicodedata.normalize("NFKD", text.lower())
    value = "".join(ch for ch in value if not unicodedata.combining(ch))
    return re.sub(r"[^a-z0-9çğıöşü\s]", " ", value)


def _words(text: str) -> set[str]:
    return {word for word in _normalize(text).split() if len(word) > 2}


def _meta() -> dict[str, dict]:
    try:
        raw = json.loads(META_PATH.read_text(encoding="utf-8"))
        return raw if isinstance(raw, dict) else {}
    except (OSError, ValueError):
        return {}


def load() -> list[MemoryEntry]:
    try:
        lines = USER_PATH.read_text(encoding="utf-8").splitlines()
    except OSError:
        return []
    metadata = _meta()
    entries: list[MemoryEntry] = []
    for line in lines:
        text = line.strip()
        if not text.startswith("-"):
            continue
        text = text.lstrip("- ").strip()
        if not text or text.endswith(":") or text.lower() in {"henüz belirtilmedi.", "-"}:
            continue
        info = metadata.get(text, {})
        entries.append(MemoryEntry(
            text=text,
            importance=float(info.get("importance", 1.0)),
            updated_at=str(info.get("updated_at", "")),
            uses=int(info.get("uses", 0)),
        ))
    return entries


def select(query: str, limit: int = 4) -> list[MemoryEntry]:
    query_words = _words(query)
    scored: list[tuple[float, MemoryEntry]] = []
    now = datetime.now(timezone.utc)
    for entry in load():
        overlap = len(query_words & _words(entry.text))
        score = overlap * 5.0 + entry.importance * 1.5 + min(entry.uses, 10) * 0.1
        if entry.updated_at:
            try:
                age_days = max(0.0, (now - datetime.fromisoformat(entry.updated_at)).total_seconds() / 86400)
                score += max(0.0, 1.0 - age_days / 365)
            except ValueError:
                pass
        if overlap or entry.importance >= 2:
            scored.append((score, entry))
    scored.sort(key=lambda pair: (-pair[0], pair[1].text))
    return [entry for _, entry in scored[:limit]]


def context(query: str) -> str:
    selected = select(query)
    if not selected:
        return ""
    lines = [
        "YAKAMOZ BELLEK SEÇİMİ:",
        "Aşağıdaki kullanıcı notları mevcut mesaja ilgili bulundu.",
        "Yalnızca gerektiğinde kullan; kullanıcı notlarında olmayan bilgi uydurma.",
    ]
    lines.extend(f"- {entry.text}" for entry in selected)
    return "\n".join(lines)
