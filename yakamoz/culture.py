"""Türkçe kültürel bağlam seçimi için ilk Yakamoz Dil çekirdeği.

Bu katman model üretmez. Kullanıcı mesajındaki konu işaretlerini kültürel ifade
kayıtlarıyla eşleştirir ve yalnızca uygun kayıtları model bağlamına taşır.
"""

from __future__ import annotations

import json
import re
import unicodedata
from dataclasses import dataclass
from pathlib import Path

from .config import BASE_DIR


DATA_PATH = BASE_DIR / "data" / "turkish_culture.json"


@dataclass(frozen=True)
class CultureEntry:
    ifade: str
    tur: str
    anlam: str
    konular: tuple[str, ...]
    uygunluk: str
    ornek: str
    yanlis_kullanim: str


def _anahtar(text: str) -> str:
    text = unicodedata.normalize("NFKD", text.lower())
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    return re.sub(r"[^a-z0-9çğıöşü\s]", " ", text).strip()


def _kayitlari_yukle() -> list[CultureEntry]:
    try:
        raw = json.loads(DATA_PATH.read_text(encoding="utf-8"))
        return [CultureEntry(
            ifade=item["ifade"], tur=item["tur"], anlam=item["anlam"],
            konular=tuple(item.get("konular", [])), uygunluk=item["uygunluk"],
            ornek=item["ornek"], yanlis_kullanim=item.get("yanlis_kullanim", ""),
        ) for item in raw if isinstance(item, dict)]
    except (OSError, ValueError, KeyError, TypeError):
        return []


def sec(mesaj: str, limit: int = 2) -> list[CultureEntry]:
    """Mesajla ilgili kültürel kayıtları basit, açıklanabilir skorla seçer."""
    kelimeler = set(_anahtar(mesaj).split())
    puanli: list[tuple[int, CultureEntry]] = []
    for entry in _kayitlari_yukle():
        etiketler = set(_anahtar(" ".join(entry.konular)).split())
        ifade_kelime = set(_anahtar(entry.ifade).split())
        skor = len(kelimeler & etiketler) * 3 + len(kelimeler & ifade_kelime) * 2
        if skor:
            puanli.append((skor, entry))
    puanli.sort(key=lambda pair: (-pair[0], pair[1].ifade))
    return [entry for _, entry in puanli[:limit]]


def baglam(mesaj: str) -> str:
    secilen = sec(mesaj)
    if not secilen:
        return ""
    satirlar = [
        "YAKAMOZ DİL BAĞLAM SEÇİMİ:",
        "Aşağıdaki kültürel ifadeler kullanıcı mesajıyla ilişkili bulundu.",
        "Yalnızca gerçekten uygunsa kullan; uygun değilse hiçbirini kullanma.",
    ]
    for entry in secilen:
        satirlar.append(
            f"- {entry.tur}: {entry.ifade} | anlam: {entry.anlam} | "
            f"uygunluk: {entry.uygunluk} | örnek: {entry.ornek}"
        )
    return "\n".join(satirlar)
