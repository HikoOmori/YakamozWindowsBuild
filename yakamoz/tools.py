"""
Sistem Yetkisi Katmanı — Araçlar (Tools)
========================================

Bu katman YAKAMOZ'a "el ve ayak" verir: kullanıcının makinesinde komut çalıştırmak,
dosya okumak/yazmak, internete bakmak, sözlüğe sormak. LM Studio benzeri bir
"agent" hissi buradan gelir.

GÜVENLİK İLKESİ: Hiçbir araç kendi başına tehlikeli sayılmaz; ama *tehlikeli* olanlar
(onay_gerekir=True) permission_mode'a göre ya engellenir, ya kullanıcı onayı bekler,
ya da doğrudan çalışır. Böylece "sistem yetkisi verme" kontrollü olur.

Her araç şu sözleşmeye uyar:
    - name, description, parameters (JSON Schema)  -> modele tanıtım
    - run(**kwargs) -> str                          -> çalıştırma sonucu (metin)
    - danger: str                                   -> "", "yazma", "komut", "silme" ...
    - onay_gerekir: bool
"""

from __future__ import annotations

import os
import subprocess
import urllib.parse
from pathlib import Path
from typing import Any, Callable

import requests

from .config import Config

# Proje kök dizini (araçların varsayılan çalışma alanı)
DEFAULT_WORKSPACE = Path(__file__).resolve().parent.parent
if not (DEFAULT_WORKSPACE / "assets").exists():
    DEFAULT_WORKSPACE = Path(__import__("sys").argv[0]).resolve().parent


# ---------------------------------------------------------------------------
# Temel araç sınıfı
# ---------------------------------------------------------------------------
class Tool:
    name: str = ""
    description: str = ""
    parameters: dict[str, Any] = {"type": "object", "properties": {}}
    danger: str = ""            # "" | "yazma" | "silme" | "komut" | "ag"
    onay_gerekir: bool = False

    def __init__(self, config: Config):
        self.config = config
        self.workspace = Path(config.workspace) if config.workspace else DEFAULT_WORKSPACE

    def run(self, **kwargs: Any) -> str:
        raise NotImplementedError

    def _get(self, url: str, **kwargs: Any) -> requests.Response:
        """Ağ yolunu ayara göre seçer; güvenlik ön kontrolü agent katmanındadır."""
        if self.config.network_route == "direct":
            session = requests.Session(); session.trust_env = False
            try:
                return session.get(url, **kwargs)
            finally:
                session.close()
        # Kalkan ve sistem proxy yollarında requests'in sistem proxy ayarları korunur.
        return requests.get(url, **kwargs)

    # OpenAI/Ollama şemasına çevrim
    def schema(self) -> dict[str, Any]:
        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": self.description,
                "parameters": self.parameters,
            },
        }

    # --- yol güvenliği ---
    def _guvenli_yol(self, yol: str) -> Path:
        """Kullanıcı/agent'ın verdiği yolu çalışma alanına hapseder (path traversal koruması)."""
        aday = (self.workspace / yol).resolve() if not os.path.isabs(yol) else Path(yol).resolve()
        kok = self.workspace.resolve()
        try:
            aday.relative_to(kok)
        except ValueError:
            raise PermissionError(
                f"Güvenlik: '{yol}' çalışma alanının ({kok}) dışında. Erişim reddedildi."
            )
        return aday


# ---------------------------------------------------------------------------
# 1) Kabuk komutu çalıştırma — sistemin kalbi
# ---------------------------------------------------------------------------
class ShellTool(Tool):
    name = "shell_calistir"
    description = (
        "Sistemde bir kabuk komutu çalıştır ve çıktısını döndür. "
        "Dosya listeleme, program çalıştırma, sistem bilgisi alma vb. için kullan."
    )
    parameters = {
        "type": "object",
        "properties": {
            "komut": {"type": "string", "description": "Çalıştırılacak kabuk komutu"},
        },
        "required": ["komut"],
    }
    danger = "komut"
    onay_gerekir = True

    def run(self, komut: str = "", **_: Any) -> str:
        if not komut.strip():
            return "Hata: boş komut."
        try:
            proc = subprocess.run(
                komut,
                shell=True,
                cwd=str(self.workspace),
                capture_output=True,
                text=True,
                timeout=self.config.command_timeout,
            )
        except subprocess.TimeoutExpired:
            return f"Komut {self.config.command_timeout} saniyede bitmedi (zaman aşımı): {komut}"

        parcalar = []
        if proc.stdout.strip():
            parcalar.append(f"STDOUT:\n{proc.stdout.strip()}")
        if proc.stderr.strip():
            parcalar.append(f"STDERR:\n{proc.stderr.strip()}")
        parcalar.append(f"(çıkış kodu: {proc.returncode})")
        return "\n".join(parcalar) if parcalar else "(çıktı yok)"


# ---------------------------------------------------------------------------
# 2) Dosya okuma
# ---------------------------------------------------------------------------
class DosyaOkuTool(Tool):
    name = "dosya_oku"
    description = "Çalışma alanındaki bir metin dosyasının içeriğini okur."
    parameters = {
        "type": "object",
        "properties": {
            "yol": {"type": "string", "description": "Çalışma alanına göre dosya yolu"},
            "satir_siniri": {"type": "integer", "description": "En fazla kaç satır (varsayılan 400)"},
        },
        "required": ["yol"],
    }
    danger = ""

    def run(self, yol: str = "", satir_siniri: int = 400, **_: Any) -> str:
        hedef = self._guvenli_yol(yol)
        if not hedef.exists():
            return f"Dosya bulunamadı: {yol}"
        if hedef.is_dir():
            icerik = "\n".join(sorted(p.name + ("/" if p.is_dir() else "") for p in hedef.iterdir()))
            return f"[DİZİ] {yol}:\n{icerik}"
        try:
            satirlar = hedef.read_text(encoding="utf-8", errors="replace").splitlines()
        except Exception as exc:
            return f"Dosya okunamadı: {exc}"
        kesit = satirlar[:satir_siniri]
        ek = f"\n... (+{len(satirlar) - satir_siniri} satır daha)" if len(satirlar) > satir_siniri else ""
        return f"[{yol}]:\n" + "\n".join(f"{i+1:>4} | {s}" for i, s in enumerate(kesit)) + ek


# ---------------------------------------------------------------------------
# 3) Dosya yazma
# ---------------------------------------------------------------------------
class DosyaYazTool(Tool):
    name = "dosya_yaz"
    description = "Çalışma alanına yeni bir dosya yazar ya da var olanı baştan yazar (üzerine yazar)."
    parameters = {
        "type": "object",
        "properties": {
            "yol": {"type": "string", "description": "Yazılacak dosya yolu"},
            "icerik": {"type": "string", "description": "Dosyaya yazılacak metin"},
        },
        "required": ["yol", "icerik"],
    }
    danger = "yazma"
    onay_gerekir = True

    def run(self, yol: str = "", icerik: str = "", **_: Any) -> str:
        hedef = self._guvenli_yol(yol)
        hedef.parent.mkdir(parents=True, exist_ok=True)
        hedef.write_text(icerik, encoding="utf-8")
        return f"Yazıldı: {yol} ({len(icerik)} karakter)"


# ---------------------------------------------------------------------------
# 4) Dosya silme
# ---------------------------------------------------------------------------
class DosyaSilTool(Tool):
    name = "dosya_sil"
    description = "Çalışma alanındaki bir dosyayı siler."
    parameters = {
        "type": "object",
        "properties": {"yol": {"type": "string", "description": "Silinecek dosya yolu"}},
        "required": ["yol"],
    }
    danger = "silme"
    onay_gerekir = True

    def run(self, yol: str = "", **_: Any) -> str:
        hedef = self._guvenli_yol(yol)
        if not hedef.exists():
            return f"Dosya yok, silinmedi: {yol}"
        if hedef.is_dir():
            return "Güvenlik: dizin silme kapalı. (Tek tek dosya silin.)"
        hedef.unlink()
        return f"Silindi: {yol}"


# ---------------------------------------------------------------------------
# 5) İnternette arama (DuckDuckGo HTML — anahtarsız, engelsiz)
# ---------------------------------------------------------------------------
class WebAraTool(Tool):
    name = "web_ara"
    description = "İnternette güncel bilgi arar (DuckDuckGo). Haber, teknoloji, güncel veri için kullan."
    parameters = {
        "type": "object",
        "properties": {"sorgu": {"type": "string", "description": "Arama sorgusu"}},
        "required": ["sorgu"],
    }
    danger = "ag"

    def _searxng(self, sorgu: str) -> str:
        endpoint = (self.config.search_endpoint or "http://localhost:8080/search").rstrip("/")
        if not endpoint.endswith("/search"):
            endpoint += "/search"
        response = self._get(endpoint, params={"q": sorgu, "format": "json", "language": "tr"}, timeout=8)
        response.raise_for_status()
        results = response.json().get("results", [])
        snippets = [f"[{item.get('title', '').strip()}]({item.get('url', '').strip()}) — {item.get('content', '').strip()}" for item in results[:5] if item.get("content") or item.get("title")]
        return " | ".join(snippets) if snippets else f"'{sorgu}' için sonuç bulunamadı."

    def _brave(self, sorgu: str) -> str:
        if not self.config.search_api_key:
            return "Brave Search için API anahtarı gerekli. Yakamoz Kalkan ayarlarından ekleyebilirsin."
        response = self._get(
            "https://api.search.brave.com/res/v1/web/search",
            headers={"Accept": "application/json", "X-Subscription-Token": self.config.search_api_key},
            params={"q": sorgu, "country": "TR", "search_lang": "tr", "count": 5},
            timeout=8,
        )
        response.raise_for_status()
        results = response.json().get("web", {}).get("results", [])
        snippets = [f"[{item.get('title', '').strip()}]({item.get('url', '').strip()}) — {item.get('description', '').strip()}" for item in results if item.get("description") or item.get("title")]
        return " | ".join(snippets[:5]) if snippets else f"'{sorgu}' için sonuç bulunamadı."

    def run(self, sorgu: str = "", **_: Any) -> str:
        if not sorgu.strip():
            return "Hata: boş sorgu."
        try:
            from bs4 import BeautifulSoup
        except ImportError:
            return "Hata: 'beautifulsoup4' kurulu değil."

        try:
            if self.config.search_provider == "searxng":
                return self._searxng(sorgu)
            if self.config.search_provider == "brave":
                return self._brave(sorgu)
            headers = {
                "User-Agent": (
                    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
                    "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
                )
            }
            url = f"https://html.duckduckgo.com/html/?q={urllib.parse.quote(sorgu)}"
            resp = self._get(url, headers=headers, timeout=8)
            resp.raise_for_status()
            soup = BeautifulSoup(resp.text, "html.parser")

            havuz = []
            for result in soup.select(".result"):
                title = result.select_one(".result__a")
                snippet = result.select_one(".result__snippet")
                if not snippet:
                    continue
                metin = snippet.get_text(" ", strip=True)
                adres = title.get("href", "") if title else ""
                baslik = title.get_text(" ", strip=True) if title else "Sonuç"
                if metin and len(metin) > 15:
                    havuz.append(f"[{baslik}]({adres}) — {metin}")
            if not havuz:
                return f"'{sorgu}' için sonuç bulunamadı."
            return " | ".join(havuz[:5])
        except Exception as exc:
            return f"Arama başarısız: {exc}"


# ---------------------------------------------------------------------------
# 6) Web sayfası okuma
# ---------------------------------------------------------------------------
class WebSayfaOkuTool(Tool):
    name = "web_sayfa_oku"
    description = "Verilen HTTP/HTTPS web sayfasını açar, ana metnini çıkarır ve kaynak URL'siyle döndürür."
    parameters = {
        "type": "object",
        "properties": {"url": {"type": "string", "description": "Okunacak HTTP veya HTTPS URL'si"}},
        "required": ["url"],
    }
    danger = "ag"
    onay_gerekir = True

    def run(self, url: str = "", **_: Any) -> str:
        if not url.startswith(("http://", "https://")):
            return "Hata: yalnızca http:// veya https:// adresleri okunabilir."
        try:
            from bs4 import BeautifulSoup
            response = self._get(url, headers={"User-Agent": "YakamozStudio/1.0"}, timeout=10)
            response.raise_for_status()
            soup = BeautifulSoup(response.text, "html.parser")
            for node in soup(["script", "style", "noscript", "svg"]):
                node.decompose()
            title = soup.title.get_text(" ", strip=True) if soup.title else url
            text = " ".join(soup.get_text(" ", strip=True).split())
            if not text:
                return f"{title}\nKaynak: {url}\nSayfada okunabilir metin bulunamadı."
            return f"{title}\nKaynak: {url}\n\n{text[:12000]}"
        except ImportError:
            return "Hata: 'beautifulsoup4' kurulu değil."
        except Exception as exc:
            return f"Sayfa okunamadı: {exc}"


# ---------------------------------------------------------------------------
# 7) Edebi Türkçe sözlüğü (TDK + yerel önbellek)
# ---------------------------------------------------------------------------
YEREL_SOZLUK = {
    "etekleri tutuşmak": "Çok telaşlanmak, büyük bir telaş ve korku içinde kalmak.",
    "göz boyamak": "Bir şeyi iyi olmadığı hâlde iyi göstermeye çalışmak, aldatmak.",
    "damlaya damlaya göl olur": "Küçük şeylerin birikerek büyük varlıklar oluşturacağını anlatan atasözü.",
    "burnundan kıl aldırmıyor": "Çok huysuz, kibirli olmak ve eleştiri kabul etmemek.",
    "ateş püskürmek": "Çok öfkelenmek, ağır sözler söylemek.",
    "göz ardı etmek": "Gerekli önemi vermemek, dikkate almamak.",
    "iğneyle kuyu kazmak": "Çok güç bir işle uğraşmak, sabırla imkânsızı aramak.",
    "ucuz etin yahnisi yavan olur": "Kalitesiz/ucuz işin sonucu da düşük olur.",
}


class SozlukTool(Tool):
    name = "sozluk_ara"
    description = (
        "Bir atasözü, deyim ya da kelimenin resmi Türkçe anlamını TDK'dan (yoksa yerel "
        "önbellekten) getir. Edebiyatla ilgili sorularda bunu kullan, uydurma."
    )
    parameters = {
        "type": "object",
        "properties": {"metin": {"type": "string", "description": "Aranacak deyim / kelime"}},
        "required": ["metin"],
    }
    danger = "ag"

    def run(self, metin: str = "", **_: Any) -> str:
        temiz = metin.strip().lower()
        if not temiz:
            return "Hata: boş sorgu."

        # 1) yerel önbellek
        if temiz in YEREL_SOZLUK:
            return YEREL_SOZLUK[temiz]
        for anahtar, deger in YEREL_SOZLUK.items():
            if anahtar in temiz or temiz in anahtar:
                return f"({anahtar}) {deger}"

        # 2) TDK
        try:
            url = f"https://sozluk.gov.tr/gts?ara={urllib.parse.quote(temiz)}"
            resp = self._get(url, timeout=3)
            if resp.status_code == 200:
                veri = resp.json()
                if isinstance(veri, list) and veri:
                    anlamlar = [
                        a.get("anlam", "")
                        for madde in veri
                        for a in madde.get("anlamlarListe", [])
                    ]
                    anlamlar = [a for a in anlamlar if a]
                    if anlamlar:
                        return " | ".join(anlamlar)
        except Exception:
            pass
        return "TDK'da bulunamadı; kendi bilginle, uydurmadan açıkla."


# ---------------------------------------------------------------------------
# Kayıt (registry)
# ---------------------------------------------------------------------------
TOOL_CLASSES: list[type[Tool]] = [
    ShellTool,
    DosyaOkuTool,
    DosyaYazTool,
    DosyaSilTool,
    WebAraTool,
    WebSayfaOkuTool,
    SozlukTool,
]


def build_tools(config: Config) -> dict[str, Tool]:
    """Config'e göre araç kümesini üretir ve salt-okunur moddaysa yazma araçlarını ayıklar."""
    araclar: dict[str, Tool] = {}
    for cls in TOOL_CLASSES:
        arac = cls(config)
        # Salt okunur modda tehlikeli araçları hiç sunma
        if config.permission_mode == "read_only" and arac.onay_gerekir:
            continue
        araclar[arac.name] = arac
    return araclar


def tool_schemas(tools: dict[str, Tool]) -> list[dict[str, Any]]:
    return [t.schema() for t in tools.values()]


def needs_approval(tool: Tool, config: Config) -> bool:
    """
    Bir aracın çalıştırılmadan önce onay bekleyip beklemediğini söyler.
    permission_mode == 'full' ise hiçbir şey onay beklemez.
    """
    if config.permission_mode == "full":
        return False
    if config.permission_mode == "read_only":
        return True  # bu modda tehlikeli araçlar zaten yok; kalanlar da onaydan geçsin
    if config.approval_tools:
        return tool.name in config.approval_tools
    return tool.onay_gerekir
