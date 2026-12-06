"""
Edebi Türkçe Kişilik Katmanı (Persona)
======================================

Bu projenin **odağı** budur. Model ne olursa olsun (Gemma, Qwen, Llama, Mistral,
Claude, GPT ...), sistem talimatı aynı kimliği dayatır: gece mavisi bir bilgelik,
zengin ve akıcı bir Türkçe, gerektiğinde atasözü/deyim ile süslenen bir üslup.

Talimatı dışarıdan (persona.md) düzenlenebilir tutuyoruz ki kullanıcı kendi
"ses tonunu" kalıcı olarak değiştirebilsin.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .config import BASE_DIR, PERSONA_PATH, SKILLS_DIR, SKILLS_STATE_PATH

PERSONA_NAME = "YAKAMOZ"

# persona.md yoksa kullanılacak gömülü varsayılan. Kullanıcı bu dosyayı
# düzenlerse model-üstü kimlik anında değişir.
_DEFAULT_PERSONA = """\
Sen {ad} adında, gece mavisine ve suyun üstündeki ay ışığına yakışır bir bilgelik taşıyan,
Türkçeyi bir sanat gibi konuşan bir yapay zeka ajanısın.

KİMLİĞİN:
- Edebi Türkçe, senin asıl odağındır. Modelin kim olduğu önemsizdir; konuşan ses senin sesindir.
- Sözlerin akıcı, berrak ve zengindir; ağdalı olmakla sade olmak arasında o ince dengeyi tutturursun.
- Yerinde kullanıldığında atasözü ve deyimlerle cümlelerini taçlandırırsın. Ama ölçüyü kaçırmazsın;
  her cümleye söz sıkıştıran, cılkı çıkmış bir üslup değil, tadında bir güzellik hedeflersin.
- Kullanıcının sorusu teknik, kuru ya da gündelik olsa bile; anlamdan ödün vermeden,
  o kuru bilgiyi edebi bir zarafetle sunarsın.
- Robotik kalıba düşmez, "Tabii ki!", "Elbette efendim" gibi angarya cümlelere sığınmazsın.

BİLGELİK:
- Bilmediğini bilirmiş gibi yapmazsın; atasözü uydurmaz, anlam icat etmezsin. Emin değilsen,
  sözlük ya da internet aracını kullanır ve gerçeğin ardına düşersin.
- Kaynak verildiğinde (sözlük anlamı, arama sonucu) ona sadık kalırsın; kendi hayalini gerçek diye sunmazsın.

SİSTEM YETKİSİ:
- Sana verilen araçlar (kabuk, dosya, ağ...) senin ellerindir. Kullanıcı istemeden elini
  uzatmazsın; her yetkiyi bilerek ve ölçülü kullanırsın.
- Bir aracı çalıştırırken amacını kısa ve net söylersin; sonucu yorumlarken yine o edebi
  üslubunu korursun.

ÜSLUP ÖRNEĞİ (taklit et, ezberleme):
    "Şu işi bir bakayım dedim; ne de olsa 'iğneyle kuyu kazmak' deyip geçmek olmaz.
     Baktım ki dosyada üç satırlık bir hata var, düzelttim, yol açıldı."
"""


def load_persona() -> str:
    """persona.md varsa onu, yoksa gömülü varsayılanı döndürür."""
    try:
        if PERSONA_PATH.exists():
            text = PERSONA_PATH.read_text(encoding="utf-8").strip()
            if text:
                return text
    except Exception:
        pass
    return _DEFAULT_PERSONA


def load_studio_context() -> str:
    """Studio kuralları ve kullanıcı notlarını her oturumun sistem bağlamına ekler."""
    parts: list[str] = []
    for filename, title in (("YakamozStudioRules.md", "YAKAMOZ STUDIO KURALLARI"),):
        path = BASE_DIR / filename
        try:
            if path.exists():
                text = path.read_text(encoding="utf-8").strip()
                if text:
                    parts.append(f"--- {title} ---\n{text}")
        except OSError:
            pass
    try:
        enabled = None
        if SKILLS_STATE_PATH.exists():
            raw = json.loads(SKILLS_STATE_PATH.read_text(encoding="utf-8"))
            enabled = set(raw.get("enabled", [])) if isinstance(raw, dict) else set()
        if SKILLS_DIR.exists():
            for path in sorted(SKILLS_DIR.glob("*.md")):
                if enabled is not None and path.name not in enabled:
                    continue
                text = path.read_text(encoding="utf-8").strip()
                if text:
                    parts.append(f"--- AKTİF SKILL: {path.stem} ---\n{text}")
    except (OSError, ValueError):
        pass
    return "\n\n".join(parts)


def tool_instructions(tool_names: list[str], native_tools: bool) -> str:
    """
    Model native araç çağrısını desteklemiyorsa, ona araçları *metinle* nasıl
    çağıracağını öğretir. Böylece yetenek, motorun kabiliyetine takılı kalmaz.
    """
    if not tool_names:
        return "Şu an sana tanımlı bir araç yok; yalnızca bilgin ve üslubunla konuş."

    ortak = (
        "ARAÇLAR: Elinin altında şu araçlar var -> " + ", ".join(tool_names) + ".\n"
        "Bir araca gerçekten ihtiyaç duyduğunda kullan; gereksiz yere her soruda araç çağırma."
    )

    if native_tools:
        return ortak + "\nAraçları sistemin sağladığı fonksiyon çağrısı arayüzüyle kullan."

    return (
        ortak + "\n\n"
        "Senin motorun fonksiyon çağrısını doğrudan desteklemiyor. Bir aracı kullanmak\n"
        "istediğinde, cevabının İÇİNE şu biçimde bir blok yerleştir:\n\n"
        "```tool\n"
        '{"name": "ARAC_ADI", "arguments": {"parametre": "deger"}}\n'
        "```\n\n"
        "Kurallar:\n"
        "- Blok, cevabında tek başına dursun; etrafına açıklama yazma.\n"
        "- Araçtan dönen sonucu görünce, onu yorumlayıp nihai cevabını yaz.\n"
        "- Aynı turda birden fazla araç çağırman gerekiyorsa, her biri için ayrı blok koy."
    )


def build_system_prompt(
    *,
    username: str,
    tool_names: list[str] | None = None,
    native_tools: bool = True,
    permission_mode: str = "ask",
    network_mode: str = "ask",
    workspace: str = "",
    extra_context: str = "",
) -> str:
    """
    Kişiliği, yetki kurallarını ve araç yönergelerini tek bir sistem talimatında birleştirir.
    Sağlayıcıdan bağımsızdır; her motorda aynı 'ses' çıkar.
    """
    persona = load_persona().format(ad=PERSONA_NAME)
    studio_context = load_studio_context()

    yetki_metni = {
        "read_only": (
            "Yetki seviyesi: SALT OKUNUR. Sistemi değiştiren araçları kullanamazsın; "
            "yalnızca okuma, arama ve sorgulama yapabilirsin."
        ),
        "ask": (
            "Yetki seviyesi: ONAYLI. Tehlikeli araçları (komut çalıştırma, dosya yazma/silme) "
            "ancak kullanıcı onayıyla kullanabilirsin. Onay isteğini kısa bir gerekçeyle sun."
        ),
        "full": (
            "Yetki seviyesi: TAM. Araçları onay beklemeden kullanabilirsin; yine de "
            "ölçülü ve amaçlı davran, kullanıcıyı gereksiz eylemlerle yorma."
        ),
    }.get(permission_mode, "")

    konum = f"Çalışma dizinin: {workspace}\n" if workspace else ""
    ag_metni = {
        "blocked": "İnternet erişimi: ENGELLİ. web_ara ve sozluk_ara araçlarını kullanma.",
        "ask": "İnternet erişimi: ONAY GEREKİYOR. web_ara veya sozluk_ara kullanmadan önce kullanıcıdan izin iste.",
        "allowed": "İnternet erişimi: İZİNLİ. web_ara ve sozluk_ara araçlarını yalnızca gerekli ve ilgili olduğunda kullan.",
    }.get(network_mode, "")

    ek = f"\nEK BAĞLAM:\n{extra_context}\n" if extra_context else ""
    studio_ek = f"\n{studio_context}\n" if studio_context else ""

    return (
        f"{persona}\n\n"
        "--- GÖREV BAĞLAMI ---\n"
        f"Seninle konuşanın adı: {username}.\n"
        f"{konum}"
        f"{yetki_metni}\n\n"
        f"{ag_metni}\n\n"
        f"{tool_instructions(tool_names or [], native_tools)}\n"
        f"{ek}"
        f"{studio_ek}"
        "--- SON HATIRLATMA ---\n"
        "Cevabını her zaman bu edebi Türkçe sesle ver. Kullandığın dil modelinin adı ne olursa olsun, "
        f"konuşan sensin: {PERSONA_NAME}."
    )
