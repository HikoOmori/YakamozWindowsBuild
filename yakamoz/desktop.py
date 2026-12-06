"""Yakamoz Studio'nun Qt tabanlı masaüstü arayüzü."""

from __future__ import annotations

import html
import json
import base64
import mimetypes
import shutil
import subprocess
import time
import uuid
from datetime import datetime
from pathlib import Path

try:
    import psutil
except ImportError:
    psutil = None

try:
    import markdown as markdown_lib
except ImportError:
    markdown_lib = None

from PySide6.QtCore import QThread, QTimer, Qt, Signal
from PySide6.QtGui import QColor, QFontDatabase, QIcon, QKeyEvent, QKeySequence, QPalette, QPainter, QPixmap, QShortcut
from PySide6.QtWidgets import (
    QApplication, QColorDialog, QComboBox, QDialog, QFileDialog, QFormLayout, QFrame, QInputDialog,
    QCheckBox, QGridLayout, QHBoxLayout, QLabel, QListWidget, QListWidgetItem, QLineEdit, QMainWindow, QMessageBox, QPushButton,
    QPlainTextEdit, QStackedWidget, QSystemTrayIcon, QTabWidget, QTextBrowser, QTextEdit, QVBoxLayout, QWidget, QStyle,
)

from .agent import YakamozAgent
from .config import BASE_DIR, CONFIG, Config, SKILLS_DIR, SKILLS_STATE_PATH, load_config, save_config
from .providers import build_provider


THEMES = {
    "cosmic_purple": {"bg": "#11101A", "panel": "#171522", "surface": "#211C31", "line": "#08070C", "text": "#E8E3F2", "muted": "#91889F", "accent": "#7652B8", "accent2": "#9B6BD1"},
    "cosmic_blue": {"bg": "#202E37", "panel": "#263640", "surface": "#31434F", "line": "#101820", "text": "#E3E9EE", "muted": "#97A7B1", "accent": "#2E8BFF", "accent2": "#72B4FF"},
    "classic": {"bg": "#202123", "panel": "#171717", "surface": "#2A2B2E", "line": "#101010", "text": "#ECECEC", "muted": "#A6A6A6", "accent": "#D6D6D6", "accent2": "#FFFFFF"},
    "midnight": {"bg": "#0D1117", "panel": "#151B24", "surface": "#202938", "line": "#080B10", "text": "#E6EDF3", "muted": "#8B98A8", "accent": "#7C5CFC", "accent2": "#A78BFA"},
    "emerald": {"bg": "#101B19", "panel": "#172824", "surface": "#203832", "line": "#09120F", "text": "#E2F4EB", "muted": "#91B3A6", "accent": "#29B37E", "accent2": "#6EE7B7"},
    "amber": {"bg": "#1C1710", "panel": "#292116", "surface": "#3B2D1D", "line": "#120E09", "text": "#FFF1D6", "muted": "#BDAA89", "accent": "#D88A24", "accent2": "#F6B756"},
}
THEME_OPTIONS = [("Kozmik mor", "cosmic_purple"), ("Kozmik mavi", "cosmic_blue"), ("Klasik gri", "classic"), ("Gece moru", "midnight"), ("Zümrüt", "emerald"), ("Amber", "amber"), ("Özel", "custom")]

BUNDLED_FONTS_DIR = BASE_DIR / "assets" / "fonts"


def load_bundled_fonts() -> dict[str, str]:
    """Fontları işletim sistemine kurmadan uygulama kapsamına yükler."""
    loaded: dict[str, str] = {}
    for path in sorted(BUNDLED_FONTS_DIR.glob("*.ttf")):
        font_id = QFontDatabase.addApplicationFont(str(path))
        if font_id < 0:
            continue
        for family in QFontDatabase.applicationFontFamilies(font_id):
            loaded[family] = str(path)
    return loaded


def qss(c: dict[str, str], scale: float = 1.0, font_family: str = "Segoe UI", background_image: str = "") -> str:
    def px(value: int) -> str:
        return f"{max(1, round(value * scale))}px"

    image_rule = f"background-image: url('{background_image.replace(chr(39), chr(92) + chr(39))}'); background-position: center;" if background_image else "background-image: none;"
    return f"""
    * {{ font-family: '{font_family}'; font-size: {px(13)}; color: {c['text']}; }}
    QMainWindow, QWidget {{ background: {c['bg']}; }}
    QWidget#mainSurface {{ background: {c['bg']}; {image_rule} }}
    QWidget#chatBody, QStackedWidget#chatStack, QWidget#emptyPanel {{ background: transparent; }}
    QLabel {{ background: transparent; }}
    QFrame#sidebar {{ background: {c['panel']}; border-right: 1px solid {c['line']}; }}
    QLabel#brand {{ font-size: {px(18)}; font-weight: 700; }}
    QLabel#section {{ color: {c['muted']}; font-size: {px(10)}; font-weight: 700; letter-spacing: 1px; }}
    QLabel#muted {{ color: {c['muted']}; }}
    QLabel#composerHint, QLabel#modelLabel {{ background: transparent; color: {c['muted']}; }}
    QLabel#runtimeTitle {{ color: {c['text']}; font-size: {px(12)}; font-weight: 700; }}
    QLabel#runtimeMeta {{ color: {c['muted']}; font-size: {px(11)}; }}
    QLabel#statusPill {{ color: {c['accent2']}; font-size: {px(10)}; font-weight: 600; }}
    QLabel#settingsSection {{ color: {c['accent']}; font-size: {px(11)}; font-weight: 700; padding-top: 8px; }}
    QPushButton {{ background: transparent; border: 0; border-radius: 9px; padding: 9px 12px; text-align: left; }}
    QPushButton:hover {{ background: {c['surface']}; }}
    QPushButton:focus, QComboBox:focus, QLineEdit:focus, QPlainTextEdit:focus, QTextEdit:focus {{ border: 1px solid {c['accent']}; }}
    QPushButton:disabled {{ color: {c['muted']}; background: transparent; }}
    QPushButton#primary {{ background: {c['accent']}; color: #FFFFFF; font-weight: 600; }}
    QPushButton#primary:hover {{ background: {c['accent2']}; }}
    QPushButton#send {{ background: {c['accent']}; color: #FFFFFF; border: 0; border-radius: 20px; font-size: {px(19)}; font-weight: 700; padding: 0; min-width: {px(40)}; max-width: {px(40)}; min-height: {px(40)}; max-height: {px(40)}; text-align: center; }}
    QPushButton#send:hover {{ background: {c['accent2']}; }}
    QPushButton#suggestion {{ background: {c['surface']}; border: 1px solid {c['line']}; border-radius: 14px; padding: {px(14)}; text-align: left; font-size: {px(12)}; }}
    QPushButton#suggestion:hover {{ background: {c['accent']}; color: #FFFFFF; border-color: {c['accent2']}; }}
    QListWidget {{ background: transparent; border: 0; outline: 0; padding: 4px; }}
    QListWidget::item {{ padding: 10px; border-radius: 8px; }}
    QListWidget::item:selected {{ background: {c['surface']}; color: {c['text']}; }}
    QListWidget#skillsList {{ background: {c['surface']}; border: 1px solid {c['line']}; border-radius: 10px; padding: 6px; }}
    QFrame#composer {{ background: {c['surface']}; border: 1px solid {c['line']}; border-radius: 20px; }}
    QTextEdit#input {{ background: transparent; border: 0; padding: {px(8)} {px(12)}; font-size: {px(14)}; selection-background-color: {c['accent']}; }}
    QComboBox {{ background: {c['surface']}; color: {c['text']}; border: 1px solid {c['line']}; border-radius: 8px; padding: 7px 10px; selection-background-color: {c['accent']}; selection-color: #FFFFFF; }}
    QComboBox:focus {{ border: 1px solid {c['accent']}; }}
    QComboBox::drop-down {{ background: {c['surface']}; border: 0; width: 26px; }}
    QComboBox QAbstractItemView {{ background: {c['panel']}; color: {c['text']}; border: 1px solid {c['line']}; outline: 0; padding: 4px; selection-background-color: {c['accent']}; selection-color: #FFFFFF; }}
    QComboBox QAbstractItemView::item {{ background: {c['panel']}; color: {c['text']}; padding: 8px; }}
    QAbstractItemView {{ background: {c['panel']}; color: {c['text']}; border: 1px solid {c['line']}; outline: 0; }}
    QAbstractItemView::item:selected {{ background: {c['accent']}; color: #FFFFFF; }}
    QTabWidget::pane {{ border: 1px solid {c['line']}; border-radius: 10px; }}
    QTabBar::tab {{ background: {c['panel']}; color: {c['muted']}; padding: 10px 16px; border: 0; }}
    QTabBar::tab:selected {{ color: {c['text']}; background: {c['surface']}; }}
    QPlainTextEdit, QTextBrowser {{ background: {c['surface']}; border: 1px solid {c['line']}; border-radius: 10px; padding: 10px; }}
    QTextBrowser {{ background: transparent; border: 0; border-radius: 0; padding: 0; }}
    QScrollBar:vertical {{ background: transparent; width: {px(10)}; margin: 3px 2px 3px 2px; }}
    QScrollBar::handle:vertical {{ background: {c['line']}; min-height: {px(42)}; border-radius: {px(5)}; }}
    QScrollBar::handle:vertical:hover {{ background: {c['accent']}; }}
    QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; background: transparent; }}
    QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{ background: transparent; }}
    QScrollBar:horizontal {{ background: transparent; height: {px(10)}; margin: 2px 3px 2px 3px; }}
    QScrollBar::handle:horizontal {{ background: {c['line']}; min-width: {px(42)}; border-radius: {px(5)}; }}
    QScrollBar::handle:horizontal:hover {{ background: {c['accent']}; }}
    QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {{ width: 0; background: transparent; }}
    QScrollBar::add-page:horizontal, QScrollBar::sub-page:horizontal {{ background: transparent; }}
    QListWidget#settingsNav {{ background: {c['panel']}; border: 0; padding: 8px; }}
    QListWidget#settingsNav::item {{ padding: 12px 10px; border-radius: 8px; }}
    QListWidget#settingsNav::item:selected {{ background: {c['surface']}; color: {c['text']}; }}
    QFrame#settingsCard {{ background: {c['surface']}; border: 1px solid {c['line']}; border-radius: 12px; }}
    QFrame#settingsOption {{ background: {c['surface']}; border: 1px solid {c['line']}; border-radius: 14px; }}
    QLabel#optionTitle {{ color: {c['text']}; font-weight: 600; }}
    QLabel#optionDescription {{ color: {c['muted']}; font-size: {px(11)}; }}
    QCheckBox {{ background: transparent; }}
    QToolTip {{ background: {c['panel']}; color: {c['text']}; border: 1px solid {c['line']}; padding: 6px 8px; }}
    QFrame#runtimeCard {{ background: {c['surface']}; border: 1px solid {c['line']}; border-radius: 12px; }}
    QFrame#systemBar {{ background: transparent; border: 0; border-bottom: 1px solid {c['line']}; border-radius: 0; }}
    QLabel#systemMetric {{ color: {c['muted']}; font-size: {px(11)}; padding: 3px 8px; }}
    """


class ModelWorker(QThread):
    done = Signal(list)

    def __init__(self) -> None:
        super().__init__(); self.elapsed_ms = 0

    def run(self) -> None:
        started = time.perf_counter()
        try:
            self.done.emit(build_provider(CONFIG.profile()).list_models())
        except Exception:
            self.done.emit([])
        finally:
            self.elapsed_ms = round((time.perf_counter() - started) * 1000)


class AgentWorker(QThread):
    event = Signal(dict)

    def __init__(self, agent: YakamozAgent, message: str | list[dict]) -> None:
        super().__init__(); self.agent = agent; self.message = message

    def run(self) -> None:
        try:
            for item in self.agent.akis(self.message): self.event.emit(item)
        except Exception as exc:
            self.event.emit({"tip": "hata", "metin": str(exc)})


class ComposerEdit(QTextEdit):
    files_dropped = Signal(list)
    send_requested = Signal()

    def __init__(self) -> None:
        super().__init__(); self.setAcceptDrops(True)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and not event.modifiers() & Qt.KeyboardModifier.ShiftModifier:
            self.send_requested.emit(); event.accept(); return
        super().keyPressEvent(event)

    def dragEnterEvent(self, event) -> None:
        if event.mimeData().hasUrls(): event.acceptProposedAction()
        else: super().dragEnterEvent(event)

    def dropEvent(self, event) -> None:
        paths = [url.toLocalFile() for url in event.mimeData().urls() if url.isLocalFile()]
        if paths: self.files_dropped.emit(paths); event.acceptProposedAction()
        else: super().dropEvent(event)


class SkillsDialog(QDialog):
    def __init__(self, parent: "Studio") -> None:
        super().__init__(parent); self.parent = parent; self.setWindowTitle("Yakamoz Studio · Skills"); self.resize(620, 460)
        root = QVBoxLayout(self); root.setContentsMargins(24, 22, 24, 22); root.addWidget(QLabel("Aktif Skills")); info = QLabel("İşaretli .md dosyaları her yeni model oturumuna eklenir."); info.setObjectName("muted"); root.addWidget(info)
        self.list = QListWidget(); self.list.setObjectName("skillsList"); self.list.itemChanged.connect(self.save_state); root.addWidget(self.list, 1)
        buttons = QHBoxLayout(); add = QPushButton("＋ Skill ekle"); add.clicked.connect(self.add_skill); remove = QPushButton("Seçileni kaldır"); remove.clicked.connect(self.remove_skill); buttons.addWidget(add); buttons.addWidget(remove); buttons.addStretch(); close = QPushButton("Kapat"); close.setObjectName("primary"); close.clicked.connect(self.accept); buttons.addWidget(close); root.addLayout(buttons); self.load_skills()

    def load_skills(self) -> None:
        SKILLS_DIR.mkdir(parents=True, exist_ok=True); enabled = set()
        if SKILLS_STATE_PATH.exists():
            try: enabled = set(json.loads(SKILLS_STATE_PATH.read_text(encoding="utf-8")).get("enabled", []))
            except (OSError, ValueError): pass
        for path in sorted(SKILLS_DIR.glob("*.md")):
            item = QListWidgetItem(path.stem); item.setData(Qt.ItemDataRole.UserRole, path.name); item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable); item.setCheckState(Qt.CheckState.Checked if path.name in enabled else Qt.CheckState.Unchecked); self.list.addItem(item)

    def save_state(self) -> None:
        enabled = [self.list.item(i).data(Qt.ItemDataRole.UserRole) for i in range(self.list.count()) if self.list.item(i).checkState() == Qt.CheckState.Checked]
        SKILLS_STATE_PATH.write_text(json.dumps({"enabled": enabled}, ensure_ascii=False, indent=2), encoding="utf-8"); self.parent.agent = None

    def add_skill(self) -> None:
        files, _ = QFileDialog.getOpenFileNames(self, "Markdown skill seç", str(BASE_DIR), "Markdown (*.md)")
        for filename in files:
            source = Path(filename); target = SKILLS_DIR / source.name
            if source.resolve() != target.resolve(): target.write_text(source.read_text(encoding="utf-8"), encoding="utf-8")
        self.list.clear(); self.load_skills(); self.save_state()

    def remove_skill(self) -> None:
        item = self.list.currentItem()
        if not item: return
        path = SKILLS_DIR / item.data(Qt.ItemDataRole.UserRole)
        if path.exists(): path.unlink()
        self.list.takeItem(self.list.row(item)); self.save_state()


class SetupDialog(QDialog):
    def __init__(self, parent: "Studio") -> None:
        super().__init__(parent); self.parent = parent; self.setWindowTitle("Yakamoz Studio · İlk Kurulum"); self.setMinimumWidth(540)
        layout = QVBoxLayout(self); layout.setContentsMargins(30, 26, 30, 24); layout.setSpacing(12)
        title = QLabel("YAKAMOZ STUDIO"); title.setObjectName("brand"); layout.addWidget(title)
        sub = QLabel("Birkaç tercih alalım, sonra doğrudan sohbet alanına geçelim."); sub.setObjectName("muted"); layout.addWidget(sub)
        form = QFormLayout(); form.setSpacing(12)
        self.name = QPlainTextEdit(); self.name.setFixedHeight(38); self.name.setPlaceholderText("Adın veya hitap tercihin")
        self.notes = QPlainTextEdit(); self.notes.setFixedHeight(90); self.notes.setPlaceholderText("Genel kişilik, çalışma veya cevap tercihlerin")
        self.permission = QComboBox(); self.permission.addItems(["Onaylı (önerilen)", "Salt okunur", "Tam yetki"])
        self.network = QComboBox(); self.network.addItems(["İnternet kapalı", "Her aramada sor", "İzinli"])
        self.theme = QComboBox(); self.theme.addItems(["Kozmik mor", "Kozmik mavi", "Klasik gri"])
        self.network.setCurrentIndex({"blocked": 0, "ask": 1, "allowed": 2}.get(CONFIG.network_mode, 1))
        form.addRow("Sana nasıl hitap edelim?", self.name); form.addRow("Yakamoz ne bilsin?", self.notes); form.addRow("Sistem izinleri", self.permission); form.addRow("İnternet erişimi", self.network); form.addRow("Tema", self.theme); layout.addLayout(form)
        finish = QPushButton("Kurulumu tamamla"); finish.setObjectName("primary"); finish.clicked.connect(self.finish); layout.addWidget(finish, alignment=Qt.AlignmentFlag.AlignRight)

    def finish(self) -> None:
        name = self.name.toPlainText().strip() or "Yakamoz kullanıcısı"; notes = self.notes.toPlainText().strip() or "Henüz belirtilmedi."
        (BASE_DIR / "User.md").write_text(f"# Kullanıcı Notları\n\n- İsim: {name}\n- Hitap tercihi: {name}\n\n## Genel tercihleri\n\n{notes}\n", encoding="utf-8")
        CONFIG.permission_mode = {"Onaylı (önerilen)": "ask", "Salt okunur": "read_only", "Tam yetki": "full"}[self.permission.currentText()]
        CONFIG.network_mode = {"İnternet kapalı": "blocked", "Her aramada sor": "ask", "İzinli": "allowed"}[self.network.currentText()]
        CONFIG.theme = ["cosmic_purple", "cosmic_blue", "classic"][self.theme.currentIndex()]; CONFIG.setup_completed = True; save_config(CONFIG); self.parent.set_theme(CONFIG.theme); self.accept()


class SettingsPanel(QWidget):
    def __init__(self, parent: "Studio") -> None:
        super().__init__(parent); self.parent = parent
        root = QHBoxLayout(self); root.setContentsMargins(0, 0, 0, 0); root.setSpacing(0)
        nav_shell = QWidget(); nav_layout = QVBoxLayout(nav_shell); nav_layout.setContentsMargins(12, 18, 10, 12); nav_layout.setSpacing(8); nav_title = QLabel("Ayarlar"); nav_title.setObjectName("brand"); nav_layout.addWidget(nav_title); back = QPushButton("←  Sohbete dön"); back.clicked.connect(self.parent.show_chat); nav_layout.addWidget(back); nav = QListWidget(); self.settings_nav = nav; nav.setObjectName("settingsNav"); nav.setFixedWidth(205); nav.addItems(["Sistem izinleri", "Yakamoz Kalkan", "Kalkan kayıtları", "Model bağlantıları", "Markdown & hafıza", "Görünüm"]); nav_layout.addWidget(nav, 1); root.addWidget(nav_shell)
        self.pages = QStackedWidget(); root.addWidget(self.pages, 1); nav.currentRowChanged.connect(self.pages.setCurrentIndex); nav.setCurrentRow(0)

        system = QWidget(); sl = QVBoxLayout(system); sl.setContentsMargins(30, 26, 30, 26); sl.setSpacing(12); sl.addWidget(self.page_title("Sistem izinleri", "Yakamoz’un dosya, ağ ve komut araçlarını nasıl kullanacağını belirle.")); self.perm = QComboBox(); self.perm.addItems(["ask", "read_only", "full"]); self.perm.setCurrentText(CONFIG.permission_mode); sl.addWidget(self.option_card("İzin modu", "Dosya ve komut araçları kullanılmadan önce ne kadar onay isteneceğini belirler.", self.perm)); self.network = QComboBox(); self.network.addItems(["İnternet kapalı", "Her aramada sor", "İzinli"]); self.network.setCurrentIndex({"blocked": 0, "ask": 1, "allowed": 2}.get(CONFIG.network_mode, 1)); sl.addWidget(self.option_card("İnternet erişimi", "Yerel model internete kendiliğinden çıkmaz; izinli aramalar Yakamoz Kalkan’dan geçer.", self.network)); self.network_route = QComboBox(); self.network_route.addItems(["Yakamoz Kalkan üzerinden", "Sistem proxy’si üzerinden", "Doğrudan bağlantı"]); self.network_route.setCurrentIndex({"kalkan": 0, "proxy": 1, "direct": 2}.get(CONFIG.network_route, 0)); sl.addWidget(self.option_card("Ağ erişim yolu", "İnternet aramalarının hangi bağlantı yolunu kullanacağını seç. Kalkan denetimi her zaman korunur.", self.network_route)); self.notifications = QCheckBox("Yanıt arka planda tamamlanınca bildirim göster"); self.notifications.setChecked(CONFIG.notifications_enabled); sl.addWidget(self.option_card("Bildirimler", "Yakamoz Studio arka planda yanıtı tamamladığında masaüstü bildirimi gösterebilir.", self.notifications)); sl.addStretch(); save = QPushButton("Değişiklikleri kaydet"); save.setObjectName("primary"); save.clicked.connect(self.save_system); sl.addWidget(save, alignment=Qt.AlignmentFlag.AlignRight); self.pages.addWidget(system)

        kalkan = QWidget(); kl = QVBoxLayout(kalkan); kl.setContentsMargins(30, 26, 30, 26); kl.setSpacing(12); kl.addWidget(self.page_title("Yakamoz Kalkan", "Modelin araç ve internet erişimini ayrıntılı biçimde yönet.")); self.kalkan_mode = QComboBox(); self.kalkan_mode.addItems(["Sıkı · Her ağ isteğini onayla", "Dengeli · Riskli işlemleri sor", "Esnek · İzin verilenleri doğrudan çalıştır"]); self.kalkan_mode.setCurrentIndex({"strict": 0, "balanced": 1, "permissive": 2}.get(CONFIG.kalkan_mode, 1)); kl.addWidget(self.option_card("Koruma seviyesi", "Sıkı mod internete çıkışta her seferinde onay ister; dengeli mod mevcut izin politikasını kullanır.", self.kalkan_mode)); self.web_tool = QCheckBox("Web araması"); self.web_tool.setChecked("web_ara" in CONFIG.network_tools); kl.addWidget(self.option_card("Web arama aracı", "Modelin güncel web sonuçlarını aramasına izin ver.", self.web_tool)); self.page_tool = QCheckBox("Web sayfası okuma"); self.page_tool.setChecked("web_sayfa_oku" in CONFIG.network_tools); kl.addWidget(self.option_card("Web sayfası okuma aracı", "Modelin arama sonuçlarındaki bir URL’yi açıp metnini incelemesine izin ver.", self.page_tool)); self.dictionary_tool = QCheckBox("TDK sözlük araması"); self.dictionary_tool.setChecked("sozluk_ara" in CONFIG.network_tools); kl.addWidget(self.option_card("Türkçe sözlük aracı", "Deyim, atasözü ve kelime anlamları için TDK bağlantısını aç.", self.dictionary_tool)); self.search_provider = QComboBox(); self.search_provider.addItems(["DuckDuckGo · anahtarsız", "SearXNG · özel/yerel sunucu", "Brave Search API · anahtar gerekli"]); self.search_provider.setCurrentIndex({"duckduckgo": 0, "searxng": 1, "brave": 2}.get(CONFIG.search_provider, 0)); kl.addWidget(self.option_card("Arama sağlayıcısı", "Web aramasının sonuçları hangi sağlayıcıdan alacağını seç.", self.search_provider)); self.search_endpoint = QLineEdit(CONFIG.search_endpoint); self.search_endpoint.setPlaceholderText("SearXNG adresi · örn. http://localhost:8080"); kl.addWidget(self.option_card("SearXNG adresi", "SearXNG seçildiğinde kullanılacak /search uç noktasının temel adresi.", self.search_endpoint)); self.search_key = QLineEdit(CONFIG.search_api_key); self.search_key.setEchoMode(QLineEdit.EchoMode.Password); self.search_key.setPlaceholderText("Brave Search API anahtarı"); kl.addWidget(self.option_card("Arama API anahtarı", "Brave seçeneği için anahtarı yerel ayarlarda saklar; modelle paylaşmaz.", self.search_key)); self.audit = QCheckBox("Yakamoz Kalkan denetim kayıtlarını tut"); self.audit.setChecked(CONFIG.audit_enabled); kl.addWidget(self.option_card("Denetim kayıtları", "Araç izinleri ve sonuçları UserData/security_audit.jsonl dosyasına kaydedilir.", self.audit)); kl.addStretch(); save_kalkan = QPushButton("Kalkan ayarlarını kaydet"); save_kalkan.setObjectName("primary"); save_kalkan.clicked.connect(self.save_kalkan); kl.addWidget(save_kalkan, alignment=Qt.AlignmentFlag.AlignRight); self.pages.addWidget(kalkan)

        audit_page = QWidget(); audit_layout = QVBoxLayout(audit_page); audit_layout.setContentsMargins(30, 26, 30, 26); audit_layout.setSpacing(12); audit_layout.addWidget(self.page_title("Kalkan kayıtları", "Modelin hangi araçları istediğini ve Yakamoz Kalkan’ın ne karar verdiğini incele.")); self.audit_view = QPlainTextEdit(); self.audit_view.setReadOnly(True); audit_layout.addWidget(self.audit_view, 1); audit_buttons = QHBoxLayout(); audit_buttons.addStretch(); refresh_audit = QPushButton("Kayıtları yenile"); refresh_audit.clicked.connect(self.refresh_audit); audit_buttons.addWidget(refresh_audit); audit_layout.addLayout(audit_buttons); self.pages.addWidget(audit_page); self.refresh_audit()

        links = QWidget(); ll = QVBoxLayout(links); ll.setContentsMargins(30, 26, 30, 26); ll.setSpacing(10); ll.addWidget(self.page_title("Model bağlantıları", "Yerel motorları ve harici API bağlantılarını ayrı ayrı yönet.")); local_title = QLabel("YEREL MOTORLAR"); local_title.setObjectName("settingsSection"); ll.addWidget(local_title); link_card = QFrame(); link_card.setObjectName("settingsCard"); lf = QFormLayout(link_card); lf.setContentsMargins(18, 18, 18, 18); self.provider_keys = list(CONFIG.profiles); self.provider = QComboBox(); self.provider.addItems([CONFIG.profiles[k].name for k in self.provider_keys]); self.provider.setCurrentIndex(self.provider_keys.index(CONFIG.active_provider)); self.provider.currentIndexChanged.connect(self.load_provider_fields); self.base_url = QLineEdit(); self.api_key = QLineEdit(); self.api_key.setEchoMode(QLineEdit.EchoMode.Password); lf.addRow("Aktif sağlayıcı", self.provider); lf.addRow("Adres", self.base_url); lf.addRow("API anahtarı", self.api_key); self.load_provider_fields(); ll.addWidget(link_card); save_provider = QPushButton("Bağlantıyı kaydet ve yenile"); save_provider.setObjectName("primary"); save_provider.clicked.connect(self.save_provider); ll.addWidget(save_provider, alignment=Qt.AlignmentFlag.AlignRight); ll.addSpacing(18); api_title = QLabel("BULUT API'LERİ"); api_title.setObjectName("settingsSection"); ll.addWidget(api_title); api_card = QFrame(); api_card.setObjectName("settingsCard"); api_layout = QVBoxLayout(api_card); api_layout.setContentsMargins(18, 16, 18, 16); api_layout.addWidget(QLabel("ChatGPT API")); chatgpt_note = QLabel("API anahtarı bağlantısı hazır olduğunda burada görünecek."); chatgpt_note.setObjectName("muted"); api_layout.addWidget(chatgpt_note); api_layout.addSpacing(9); api_layout.addWidget(QLabel("Gemini API")); gemini_note = QLabel("Google Gemini bağlantısı ayrı bir sağlayıcı olarak eklenecek."); gemini_note.setObjectName("muted"); api_layout.addWidget(gemini_note); ll.addWidget(api_card); ll.addStretch(); self.pages.addWidget(links)

        md = QWidget(); ml = QVBoxLayout(md); ml.setContentsMargins(30, 26, 30, 22); ml.setSpacing(8); ml.addWidget(self.page_title("Markdown & hafıza", "Studio davranışını ve Yakamoz’un seni tanımasını buradan incele.")); ml.addWidget(QLabel("YakamozStudioRules.md  ·  salt okunur")); rules = QPlainTextEdit(); rules.setReadOnly(True); rules.setPlainText((BASE_DIR / "YakamozStudioRules.md").read_text(encoding="utf-8")); ml.addWidget(rules, 1); ml.addWidget(QLabel("User.md  ·  düzenlenebilir")); self.user = QPlainTextEdit(); self.user.setPlainText((BASE_DIR / "User.md").read_text(encoding="utf-8")); ml.addWidget(self.user, 1); md_buttons = QHBoxLayout(); skill_button = QPushButton("Skills yönet"); skill_button.clicked.connect(self.parent.open_skills); md_buttons.addWidget(skill_button); quick_note = QPushButton("Hızlı not ekle"); quick_note.clicked.connect(self.add_user_note); md_buttons.addWidget(quick_note); md_buttons.addStretch(); save_user = QPushButton("User.md kaydet"); save_user.setObjectName("primary"); save_user.clicked.connect(self.save_user); md_buttons.addWidget(save_user); ml.addLayout(md_buttons); self.pages.addWidget(md)

        appearance = QWidget(); al = QVBoxLayout(appearance); al.setContentsMargins(30, 26, 30, 26); al.setSpacing(12); al.addWidget(self.page_title("Görünüm", "Yakamoz Studio’nun renk dünyasını, yazı tipini ve yoğunluğunu seç.")); self.theme = QComboBox(); self.theme.addItems([name for name, _key in THEME_OPTIONS]); self.theme.setCurrentIndex(next((index for index, (_name, key) in enumerate(THEME_OPTIONS) if key == CONFIG.theme), len(THEME_OPTIONS) - 1)); al.addWidget(self.option_card("Tema", "Hazır temalardan birini seç veya Özel seçeneğiyle kendi paletini oluştur.", self.theme)); self.custom_colors_button = QPushButton("Özel renkleri düzenle"); self.custom_colors_button.clicked.connect(self.edit_custom_colors); al.addWidget(self.option_card("Özel renk paleti", "Arka plan, panel, yüzey ve vurgu renklerini kendin belirle.", self.custom_colors_button)); self.background_button = QPushButton("Özel arka plan görseli seç"); self.background_button.clicked.connect(self.load_background_image); al.addWidget(self.option_card("Arka plan görseli", "İstersen çalışma alanına kendi arka plan görselini ekle.", self.background_button)); self.font = QComboBox(); favorites = ["Segoe UI", "Inter Variable", "Noto Sans", "Arial", "Georgia", "Comic Neue", "Comic Sans MS", "JetBrains Mono"]; self.font.addItems(favorites); self.font.setCurrentText(CONFIG.font_family); self.custom_font_loaded = bool(CONFIG.custom_font_path); if_font_missing = "Comic Sans MS" not in QFontDatabase.families(); self.font.setToolTip("Comic Sans MS sistemde kurulu değil; gerçek dosya için özel font yükle. Comic Neue uygulamaya gömülü ve hazır." if if_font_missing else "Comic Sans MS hazır."); al.addWidget(self.option_card("Yazı tipi", "Metinlerin ve kontrollerin kullanacağı yazı tipini seç.", self.font)); self.scale = QComboBox(); self.scale.addItems(["Kompakt · 1.0x", "Standart · 1.15x", "Büyük · 1.3x", "Büyük · 1.5x"]); self.scale.setCurrentIndex({1.0: 0, 1.15: 1, 1.3: 2, 1.5: 3}.get(CONFIG.ui_scale, 3)); al.addWidget(self.option_card("Arayüz ölçeği", "Yazıları ve arayüz öğelerini birlikte büyütür veya küçültür.", self.scale)); font_button = QPushButton("Özel font dosyası yükle"); font_button.clicked.connect(self.load_custom_font); al.addWidget(self.option_card("Özel font", "İşletim sisteminde kurulu olmasa bile bir font dosyasını Yakamoz’a tanıt.", font_button)); al.addStretch(); appearance_save = QPushButton("Görünümü uygula"); appearance_save.setObjectName("primary"); appearance_save.clicked.connect(self.save_theme); al.addWidget(appearance_save, alignment=Qt.AlignmentFlag.AlignRight); data_buttons = QHBoxLayout(); data_buttons.addStretch(); export_button = QPushButton("Ayarları dışa aktar"); export_button.clicked.connect(self.export_settings); import_button = QPushButton("Ayarları içe aktar"); import_button.clicked.connect(self.import_settings); reset_button = QPushButton("Her şeyi sıfırla"); reset_button.clicked.connect(self.reset_settings); data_buttons.addWidget(export_button); data_buttons.addWidget(import_button); data_buttons.addWidget(reset_button); al.addLayout(data_buttons); self.pages.addWidget(appearance)

    def page_title(self, title: str, subtitle: str) -> QWidget:
        box = QWidget(); layout = QVBoxLayout(box); layout.setContentsMargins(0, 0, 0, 8); heading = QLabel(title); heading.setStyleSheet("font-size: 18px; font-weight: 700;"); layout.addWidget(heading); info = QLabel(subtitle); info.setObjectName("muted"); layout.addWidget(info); return box

    def option_card(self, title: str, description: str, control: QWidget) -> QFrame:
        card = QFrame(); card.setObjectName("settingsOption")
        layout = QVBoxLayout(card); layout.setContentsMargins(16, 14, 16, 14); layout.setSpacing(7)
        top = QHBoxLayout(); top.setSpacing(12)
        heading = QLabel(title); heading.setObjectName("optionTitle"); top.addWidget(heading); top.addStretch(); top.addWidget(control)
        layout.addLayout(top)
        note = QLabel(description); note.setObjectName("optionDescription"); note.setWordWrap(True); layout.addWidget(note)
        return card

    def sync_from_config(self) -> None:
        self.perm.setCurrentText(CONFIG.permission_mode)
        self.network.setCurrentIndex({"blocked": 0, "ask": 1, "allowed": 2}.get(CONFIG.network_mode, 1))
        self.network_route.setCurrentIndex({"kalkan": 0, "proxy": 1, "direct": 2}.get(CONFIG.network_route, 0))
        self.notifications.setChecked(CONFIG.notifications_enabled)
        self.kalkan_mode.setCurrentIndex({"strict": 0, "balanced": 1, "permissive": 2}.get(CONFIG.kalkan_mode, 1))
        self.web_tool.setChecked("web_ara" in CONFIG.network_tools); self.page_tool.setChecked("web_sayfa_oku" in CONFIG.network_tools); self.dictionary_tool.setChecked("sozluk_ara" in CONFIG.network_tools)
        self.search_provider.setCurrentIndex({"duckduckgo": 0, "searxng": 1, "brave": 2}.get(CONFIG.search_provider, 0)); self.search_endpoint.setText(CONFIG.search_endpoint); self.search_key.setText(CONFIG.search_api_key); self.audit.setChecked(CONFIG.audit_enabled)
        self.theme.setCurrentIndex(next((index for index, (_name, key) in enumerate(THEME_OPTIONS) if key == CONFIG.theme), len(THEME_OPTIONS) - 1)); self.font.setCurrentText(CONFIG.font_family); self.scale.setCurrentIndex({1.0: 0, 1.15: 1, 1.3: 2, 1.5: 3}.get(CONFIG.ui_scale, 3))
        if CONFIG.active_provider in self.provider_keys: self.provider.setCurrentIndex(self.provider_keys.index(CONFIG.active_provider)); self.load_provider_fields()

    def save_kalkan(self) -> None:
        CONFIG.kalkan_mode = {0: "strict", 1: "balanced", 2: "permissive"}.get(self.kalkan_mode.currentIndex(), "balanced")
        CONFIG.network_tools = []
        if self.web_tool.isChecked(): CONFIG.network_tools.append("web_ara")
        if self.page_tool.isChecked(): CONFIG.network_tools.append("web_sayfa_oku")
        if self.dictionary_tool.isChecked(): CONFIG.network_tools.append("sozluk_ara")
        CONFIG.search_provider = {0: "duckduckgo", 1: "searxng", 2: "brave"}.get(self.search_provider.currentIndex(), "duckduckgo")
        CONFIG.search_endpoint = self.search_endpoint.text().strip()
        CONFIG.search_api_key = self.search_key.text().strip()
        CONFIG.audit_enabled = self.audit.isChecked()
        save_config(CONFIG); self.parent.agent = None; self.parent.show_chat()

    def save_system(self) -> None:
        CONFIG.permission_mode = self.perm.currentText()
        CONFIG.network_mode = {"İnternet kapalı": "blocked", "Her aramada sor": "ask", "İzinli": "allowed"}[self.network.currentText()]
        CONFIG.network_route = {"Yakamoz Kalkan üzerinden": "kalkan", "Sistem proxy’si üzerinden": "proxy", "Doğrudan bağlantı": "direct"}[self.network_route.currentText()]
        CONFIG.notifications_enabled = self.notifications.isChecked()
        save_config(CONFIG); self.parent.agent = None; self.parent.show_chat()

    def load_provider_fields(self) -> None:
        profile = CONFIG.profiles[self.provider_keys[self.provider.currentIndex()]]
        self.base_url.setText(profile.base_url); self.api_key.setText(profile.api_key)

    def save_provider(self) -> None:
        key = self.provider_keys[self.provider.currentIndex()]; profile = CONFIG.profiles[key]; CONFIG.active_provider = key; profile.base_url = self.base_url.text().strip(); profile.api_key = self.api_key.text().strip(); save_config(CONFIG); self.parent.agent = None; self.parent.refresh_models(); self.parent.show_chat()

    def save_user(self) -> None:
        (BASE_DIR / "User.md").write_text(self.user.toPlainText().strip() + "\n", encoding="utf-8"); self.parent.agent = None; QMessageBox.information(self, "Kaydedildi", "User.md güncellendi.")

    def add_user_note(self) -> None:
        note, accepted = QInputDialog.getText(self, "User.md’ye hızlı not", "Yakamoz’un hatırlamasını istediğin not:")
        if not accepted or not note.strip():
            return
        current = self.user.toPlainText().rstrip()
        self.user.setPlainText(current + "\n- " + note.strip() + "\n")
        self.save_user()

    def save_theme(self) -> None:
        CONFIG.theme = THEME_OPTIONS[self.theme.currentIndex()][1]
        CONFIG.font_family = self.font.currentText()
        CONFIG.ui_scale = [1.0, 1.15, 1.3, 1.5][self.scale.currentIndex()]
        if CONFIG.font_family in {"Segoe UI", "Inter Variable", "Noto Sans", "Arial", "Georgia", "Comic Neue", "Comic Sans MS", "JetBrains Mono"} and not self.custom_font_loaded:
            CONFIG.custom_font_path = ""
        save_config(CONFIG); self.parent.set_theme(CONFIG.theme); self.parent.show_chat()

    def edit_custom_colors(self) -> None:
        palette = dict(THEMES["cosmic_blue"]); palette.update(CONFIG.custom_colors)
        for key, label in (("bg", "Ana arka plan"), ("panel", "Panel"), ("surface", "Kart yüzeyi"), ("accent", "Vurgu")):
            selected = QColorDialog.getColor(QColor(palette[key]), self, f"{label} rengini seç")
            if selected.isValid():
                palette[key] = selected.name()
        CONFIG.custom_colors = {key: palette[key] for key in ("bg", "panel", "surface", "line", "text", "muted", "accent", "accent2")}; CONFIG.theme = "custom"; save_config(CONFIG); self.parent.set_theme("custom"); self.sync_from_config()

    def load_background_image(self) -> None:
        filename, _ = QFileDialog.getOpenFileName(self, "Arka plan görseli seç", str(BASE_DIR), "Görseller (*.png *.jpg *.jpeg *.webp)")
        if filename:
            CONFIG.background_image_path = filename; save_config(CONFIG); self.parent.set_theme(CONFIG.theme); QMessageBox.information(self, "Arka plan hazır", "Özel arka plan kaydedildi. Görünüm uygula ile kullanıma alınabilir.")

    def refresh_audit(self) -> None:
        path = BASE_DIR / "UserData" / "security_audit.jsonl"
        if not path.exists():
            self.audit_view.setPlainText("Henüz Yakamoz Kalkan kaydı yok.")
            return
        try:
            entries = []
            for raw in path.read_text(encoding="utf-8").splitlines()[-250:]:
                try:
                    item = json.loads(raw)
                    decision = "onay bekledi" if item.get("approval") else ("izin verildi" if item.get("allowed") else "engellendi")
                    entries.append(f"{item.get('time', '')[:19].replace('T', ' ')}  ·  {item.get('tool', 'bilinmeyen araç')}  ·  {decision}  ·  {item.get('outcome', '')}")
                except ValueError:
                    entries.append(raw)
            self.audit_view.setPlainText("\n".join(entries) or "Henüz Yakamoz Kalkan kaydı yok.")
        except OSError as exc:
            self.audit_view.setPlainText(f"Kayıtlar okunamadı: {exc}")

    def export_settings(self) -> None:
        filename, _ = QFileDialog.getSaveFileName(self, "Yakamoz ayarlarını dışa aktar", str(BASE_DIR / "yakamoz-settings.json"), "JSON (*.json)")
        if not filename:
            return
        try:
            save_config(CONFIG, filename)
            QMessageBox.information(self, "Ayarlar aktarıldı", "Yakamoz ayarları seçtiğin dosyaya kaydedildi.")
        except OSError as exc:
            QMessageBox.warning(self, "Aktarılamadı", f"Ayarlar kaydedilemedi: {exc}")

    def import_settings(self) -> None:
        filename, _ = QFileDialog.getOpenFileName(self, "Yakamoz ayarlarını içe aktar", str(BASE_DIR), "JSON (*.json)")
        if not filename:
            return
        try:
            loaded = load_config(filename)
            CONFIG.__dict__.clear(); CONFIG.__dict__.update(loaded.__dict__)
            save_config(CONFIG); self.sync_from_config(); self.parent.agent = None; self.parent.set_theme(CONFIG.theme); self.parent.refresh_models()
            QMessageBox.information(self, "Ayarlar içe aktarıldı", "Ayarlar uygulandı. Yeni sağlayıcı ve görünüm bilgileri kullanıma hazır.")
        except (OSError, ValueError, TypeError) as exc:
            QMessageBox.warning(self, "İçe aktarılamadı", f"Ayar dosyası okunamadı: {exc}")

    def reset_settings(self) -> None:
        answer = QMessageBox.question(self, "Ayarları sıfırla", "Tema, model bağlantıları, Kalkan ve diğer uygulama ayarları varsayılana dönecek. Sohbet geçmişin silinmeyecek. Devam edilsin mi?", QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
        if answer != QMessageBox.StandardButton.Yes:
            return
        fresh = Config(); CONFIG.__dict__.clear(); CONFIG.__dict__.update(fresh.__dict__); save_config(CONFIG)
        self.sync_from_config(); self.parent.agent = None; self.parent.set_theme(CONFIG.theme); self.parent.refresh_models(); QMessageBox.information(self, "Ayarlar sıfırlandı", "Uygulama ayarları varsayılan hâline getirildi.")

    def load_custom_font(self) -> None:
        filename, _ = QFileDialog.getOpenFileName(self, "Font dosyası seç", str(BASE_DIR), "Fontlar (*.ttf *.otf *.ttc)")
        if not filename:
            return
        font_id = QFontDatabase.addApplicationFont(filename)
        families = QFontDatabase.applicationFontFamilies(font_id) if font_id >= 0 else []
        if families:
            self.font.addItem(families[0]); self.font.setCurrentText(families[0]); CONFIG.custom_font_path = filename; self.custom_font_loaded = True
        else:
            QMessageBox.warning(self, "Font yüklenemedi", "Bu font dosyası Yakamoz tarafından okunamadı.")


class ModelStorePanel(QWidget):
    """Ollama ve LM Studio modellerini keşfeden Model Merkezi ekranı."""

    def __init__(self, parent: "Studio") -> None:
        super().__init__(parent); self.parent = parent
        root = QVBoxLayout(self); root.setContentsMargins(42, 30, 42, 30); root.setSpacing(14)
        title = QLabel("Model Merkezi"); title.setStyleSheet("font-size: 24px; font-weight: 700;"); root.addWidget(title)
        subtitle = QLabel("Yerel modelleri keşfet, indir ve Yakamoz Runtime üzerinden çalıştır."); subtitle.setObjectName("muted"); root.addWidget(subtitle)
        toolbar = QHBoxLayout(); self.search = QLineEdit(); self.search.setPlaceholderText("Kurulu modellerde ara…"); self.search.setAccessibleName("Kurulu modellerde ara"); toolbar.addWidget(self.search, 1); refresh = QPushButton("Yenile"); refresh.clicked.connect(self.refresh_inventory); toolbar.addWidget(refresh); root.addLayout(toolbar)
        source_title = QLabel("RUNTIME KAYNAKLARI"); source_title.setObjectName("settingsSection"); root.addWidget(source_title)
        cards = QHBoxLayout(); cards.setSpacing(12)
        for name, detail in (("LM Studio", "Hugging Face modelleri · lms"), ("Ollama", "Ollama Library · ollama pull")):
            card = QFrame(); card.setObjectName("settingsCard"); layout = QVBoxLayout(card); layout.setContentsMargins(18, 16, 18, 16); layout.setSpacing(7); heading = QLabel(name); heading.setStyleSheet("font-size: 15px; font-weight: 700;"); layout.addWidget(heading); note = QLabel(detail); note.setObjectName("muted"); layout.addWidget(note); button = QPushButton("Bağlantı ayarlarını aç"); button.setObjectName("primary"); button.clicked.connect(lambda _checked=False: self.parent.open_settings(3)); layout.addWidget(button, alignment=Qt.AlignmentFlag.AlignLeft); cards.addWidget(card)
        root.addLayout(cards)
        installed_title = QLabel("KURULU MODELLER"); installed_title.setObjectName("settingsSection"); root.addWidget(installed_title)
        installed_card = QFrame(); installed_card.setObjectName("settingsCard"); installed_layout = QVBoxLayout(installed_card); installed_layout.setContentsMargins(12, 12, 12, 12); self.inventory_status = QLabel("Runtime’lar kontrol ediliyor…"); self.inventory_status.setObjectName("muted"); installed_layout.addWidget(self.inventory_status); self.inventory_list = QListWidget(); self.inventory_list.setObjectName("settingsNav"); installed_layout.addWidget(self.inventory_list, 1); root.addWidget(installed_card, 1)
        info = QLabel("İndirme ve model yönetimi bu ekranın üzerine eklenecek. Şimdilik Yakamoz, kurulu runtime’ları ve modelleri güvenli biçimde keşfediyor."); info.setObjectName("muted"); info.setWordWrap(True); root.addWidget(info)
        self.search.textChanged.connect(self.filter_inventory); self.inventory: list[str] = []; self.refresh_inventory()

    def refresh_inventory(self) -> None:
        self.inventory_status.setText("Runtime’lar kontrol ediliyor…")
        self.worker = RuntimeInventoryWorker(); self.worker.done.connect(self.set_inventory); self.worker.start()

    def set_inventory(self, inventory: dict[str, dict[str, str]]) -> None:
        self.inventory = []
        for runtime, data in inventory.items():
            if not data["available"]:
                self.inventory.append(f"{runtime}  ·  kurulu değil")
                continue
            lines = [line.strip() for line in data["output"].splitlines() if line.strip()]
            self.inventory.append(f"{runtime}  ·  bağlı")
            self.inventory.extend(f"  {line}" for line in lines[:30])
        self.inventory_status.setText("Runtime keşfi tamamlandı")
        self.filter_inventory(self.search.text())

    def filter_inventory(self, query: str = "") -> None:
        self.inventory_list.clear(); needle = query.casefold().strip()
        for item in self.inventory:
            if not needle or needle in item.casefold(): self.inventory_list.addItem(item)


class RuntimeInventoryWorker(QThread):
    done = Signal(dict)

    def run(self) -> None:
        results: dict[str, dict[str, str]] = {}
        for name, command in (("Ollama", ["ollama", "ls"]), ("LM Studio", ["lms", "ls"])):
            if shutil.which(command[0]) is None:
                results[name] = {"available": False, "output": ""}
                continue
            try:
                process = subprocess.run(command, capture_output=True, text=True, timeout=8)
                results[name] = {"available": True, "output": process.stdout or process.stderr}
            except (OSError, subprocess.TimeoutExpired) as exc:
                results[name] = {"available": True, "output": f"Kontrol başarısız: {exc}"}
        self.done.emit(results)


class Studio(QMainWindow):
    def __init__(self) -> None:
        super().__init__(); self.setWindowTitle("Yakamoz Studio"); self.resize(1280, 820); self.setMinimumSize(960, 640)
        self.agent: YakamozAgent | None = None; self.worker: AgentWorker | None = None; self.model_worker: ModelWorker | None = None; self.attachments: list[str] = []; self.sessions: list[dict] = []; self.current_session_id: str | None = None; self.tray: QSystemTrayIcon | None = None; self.bundled_fonts = load_bundled_fonts()
        if CONFIG.font_family == "Comic Sans MS" and "Comic Neue" in self.bundled_fonts:
            CONFIG.font_family = "Comic Neue"; save_config(CONFIG)
        if QSystemTrayIcon.isSystemTrayAvailable():
            self.tray = QSystemTrayIcon(self.style().standardIcon(QStyle.StandardPixmap.SP_MessageBoxInformation), self); self.tray.setToolTip("Yakamoz Studio"); self.tray.activated.connect(lambda _reason: (self.showNormal(), self.activateWindow())); self.tray.show()
        self.set_theme(CONFIG.theme); self.build_ui(); self.load_saved_history(); self.refresh_models()

    def set_theme(self, name: str) -> None:
        CONFIG.theme = name if name in THEMES or name == "custom" else "cosmic_blue"
        colors = dict(THEMES.get(CONFIG.theme, THEMES["cosmic_blue"]))
        if CONFIG.theme == "custom":
            colors.update(CONFIG.custom_colors)
        font_family = CONFIG.font_family
        if CONFIG.custom_font_path and Path(CONFIG.custom_font_path).exists():
            font_id = QFontDatabase.addApplicationFont(CONFIG.custom_font_path)
            families = QFontDatabase.applicationFontFamilies(font_id) if font_id >= 0 else []
            if families:
                font_family = families[0]
                CONFIG.font_family = font_family
        self.setStyleSheet(qss(colors, CONFIG.ui_scale, font_family, CONFIG.background_image_path if Path(CONFIG.background_image_path).exists() else ""))
        palette = QApplication.palette()
        palette.setColor(QPalette.ColorRole.Window, QColor(colors["bg"]))
        palette.setColor(QPalette.ColorRole.Base, QColor(colors["surface"]))
        palette.setColor(QPalette.ColorRole.AlternateBase, QColor(colors["panel"]))
        palette.setColor(QPalette.ColorRole.Button, QColor(colors["surface"]))
        palette.setColor(QPalette.ColorRole.Text, QColor(colors["text"]))
        palette.setColor(QPalette.ColorRole.ButtonText, QColor(colors["text"]))
        palette.setColor(QPalette.ColorRole.Highlight, QColor(colors["accent"]))
        palette.setColor(QPalette.ColorRole.HighlightedText, QColor("#FFFFFF"))
        QApplication.setPalette(palette)

    def mono_icon(self, standard_pixmap: QStyle.StandardPixmap) -> QIcon:
        source = self.style().standardIcon(standard_pixmap).pixmap(20, 20)
        if source.isNull():
            return QIcon()
        colored = QPixmap(source.size()); colored.fill(Qt.GlobalColor.transparent)
        painter = QPainter(colored); painter.drawPixmap(0, 0, source); painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceIn); painter.fillRect(colored.rect(), QColor(THEMES.get(CONFIG.theme, THEMES["cosmic_blue"])["muted"])); painter.end()
        return QIcon(colored)

    def line_icon(self, name: str) -> QIcon:
        path = BASE_DIR / "assets" / "icons" / f"{name}.svg"
        return QIcon(str(path)) if path.exists() else QIcon()

    def build_ui(self) -> None:
        shell = QWidget(); self.setCentralWidget(shell); root = QHBoxLayout(shell); root.setContentsMargins(0, 0, 0, 0); root.setSpacing(0)
        side = QFrame(); side.setObjectName("sidebar"); side.setFixedWidth(250); sl = QVBoxLayout(side); sl.setContentsMargins(16, 18, 16, 14); sl.setSpacing(8)
        brand = QLabel("YAKAMOZ"); brand.setObjectName("brand"); sl.addWidget(brand); sub = QLabel("EDEBİ TÜRKÇE STUDIO"); sub.setObjectName("muted"); sl.addWidget(sub)
        runtime = QFrame(); runtime.setObjectName("runtimeCard"); runtime_layout = QVBoxLayout(runtime); runtime_layout.setContentsMargins(12, 11, 12, 11); runtime_layout.setSpacing(3)
        runtime_head = QHBoxLayout(); self.runtime_provider = QLabel(CONFIG.profile().name); self.runtime_provider.setObjectName("runtimeTitle"); runtime_head.addWidget(self.runtime_provider); runtime_head.addStretch(); self.runtime_status = QLabel("Kontrol ediliyor"); self.runtime_status.setObjectName("statusPill"); runtime_head.addWidget(self.runtime_status); runtime_layout.addLayout(runtime_head)
        self.runtime_model = QLabel(CONFIG.profile().model or "Model seçilmedi"); self.runtime_model.setObjectName("runtimeMeta"); self.runtime_model.setWordWrap(True); runtime_layout.addWidget(self.runtime_model); sl.addWidget(runtime); sl.addSpacing(12)
        new = QPushButton("Yeni sohbet"); new.setIcon(self.line_icon("chat-plus")); new.setToolTip("Yeni sohbet · Ctrl+Y"); new.clicked.connect(self.new_chat); sl.addWidget(new); section = QLabel("SOHBETLER"); section.setObjectName("section"); sl.addWidget(section)
        self.chats = QListWidget(); new_item = QListWidgetItem("Yeni sohbet"); new_item.setData(Qt.ItemDataRole.UserRole, None); self.chats.addItem(new_item); self.chats.itemClicked.connect(self.open_history_item); sl.addWidget(self.chats, 1)
        chat_actions = QHBoxLayout(); chat_actions.setSpacing(4); delete_chat = QPushButton("Sil"); delete_chat.setIcon(self.line_icon("trash")); delete_chat.setToolTip("Seçili sohbeti sil"); delete_chat.clicked.connect(self.delete_selected_chat); export_chat = QPushButton("Dışa aktar"); export_chat.setIcon(self.line_icon("export")); export_chat.setToolTip("Seçili sohbeti JSON olarak dışa aktar"); export_chat.clicked.connect(self.export_selected_chat); import_chat = QPushButton("İçe aktar"); import_chat.setIcon(self.line_icon("import")); import_chat.setToolTip("JSON sohbet içe aktar"); import_chat.clicked.connect(self.import_chat); chat_actions.addWidget(delete_chat); chat_actions.addWidget(export_chat); chat_actions.addWidget(import_chat); sl.addLayout(chat_actions)
        studio_section = QLabel("STUDIO"); studio_section.setObjectName("section"); sl.addWidget(studio_section)
        models_button = QPushButton("Modeller"); models_button.setIcon(self.line_icon("models")); models_button.setToolTip("Model bağlantıları"); models_button.clicked.connect(lambda: self.open_settings(3)); sl.addWidget(models_button)
        store_button = QPushButton("Model Merkezi"); store_button.setIcon(self.line_icon("store")); store_button.setToolTip("Model Merkezi · Ctrl+M"); store_button.clicked.connect(self.open_model_store); sl.addWidget(store_button)
        skills_button = QPushButton("Skills"); skills_button.setIcon(self.line_icon("skills")); skills_button.setToolTip("Skills menüsü · Ctrl+S"); skills_button.clicked.connect(self.open_skills); sl.addWidget(skills_button)
        settings = QPushButton("Ayarlar"); settings.setIcon(self.line_icon("settings")); settings.setToolTip("Ayarlar · Ctrl+A"); settings.clicked.connect(self.open_settings); sl.addWidget(settings); local = QLabel("yerel çalışma alanı"); local.setObjectName("muted"); sl.addWidget(local)
        root.addWidget(side)
        main = QWidget(); main.setObjectName("mainSurface"); ml = QVBoxLayout(main); ml.setContentsMargins(0, 0, 0, 0); ml.setSpacing(0)
        head = QFrame(); hl = QHBoxLayout(head); hl.setContentsMargins(32, 18, 28, 10); self.heading = QLabel("Yeni sohbet"); self.heading.setStyleSheet("font-size: 16px; font-weight: 700;"); hl.addWidget(self.heading); hl.addStretch(); self.status = QLabel("● motor bağlı değil"); self.status.setObjectName("muted"); hl.addWidget(self.status); ml.addWidget(head)
        system_bar = QFrame(); system_bar.setObjectName("systemBar"); system_layout = QHBoxLayout(system_bar); system_layout.setContentsMargins(10, 4, 10, 4); system_layout.setSpacing(2)
        self.cpu_metric = QLabel("CPU  —"); self.cpu_metric.setObjectName("systemMetric"); system_layout.addWidget(self.cpu_metric)
        self.memory_metric = QLabel("RAM  —"); self.memory_metric.setObjectName("systemMetric"); system_layout.addWidget(self.memory_metric)
        self.battery_metric = QLabel("Pil  —"); self.battery_metric.setObjectName("systemMetric"); system_layout.addWidget(self.battery_metric)
        self.engine_metric = QLabel("Motor  —"); self.engine_metric.setObjectName("systemMetric"); system_layout.addWidget(self.engine_metric)
        system_layout.addStretch()
        self.clock_metric = QLabel(); self.clock_metric.setObjectName("systemMetric"); system_layout.addWidget(self.clock_metric)
        ml.addWidget(system_bar)
        self.system_timer = QTimer(self); self.system_timer.timeout.connect(self.update_system_info); self.system_timer.start(1000); self.update_system_info()
        body = QWidget(); body.setObjectName("chatBody"); bl = QVBoxLayout(body); bl.setContentsMargins(80, 22, 80, 8); self.chat_stack = QStackedWidget(); self.chat_stack.setObjectName("chatStack"); self.empty_panel = QWidget(); self.empty_panel.setObjectName("emptyPanel"); empty_layout = QGridLayout(self.empty_panel); empty_layout.setContentsMargins(30, 72, 30, 30); empty_layout.setHorizontalSpacing(12); empty_layout.setVerticalSpacing(12); self.chat = QTextBrowser(); self.chat.setOpenExternalLinks(True); self.chat.setFrameShape(QFrame.Shape.NoFrame); self.chat.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff); self.chat.setLineWrapMode(QTextEdit.LineWrapMode.WidgetWidth); self.chat_stack.addWidget(self.empty_panel); self.chat_stack.addWidget(self.chat); bl.addWidget(self.chat_stack, 1); ml.addWidget(body, 1)
        composer_row = QWidget(); cr = QHBoxLayout(composer_row); cr.setContentsMargins(0, 0, 0, 20); cr.addStretch(1)
        composer = QFrame(); composer.setObjectName("composer"); composer.setMinimumWidth(560); composer.setMaximumWidth(780); composer.setMinimumHeight(112); cl = QVBoxLayout(composer); cl.setContentsMargins(13, 10, 13, 10); cl.setSpacing(4)
        self.input = ComposerEdit(); self.input.setObjectName("input"); self.input.setPlaceholderText("Yakamoz'a bir şeyler yaz…"); self.input.setFixedHeight(50); self.input.files_dropped.connect(self.add_files); self.input.send_requested.connect(self.send_message); cl.addWidget(self.input)
        bottom = QHBoxLayout(); bottom.setSpacing(7); attach = QPushButton("+"); attach.setToolTip("Dosya ekle"); attach.setAccessibleName("Dosya ekle"); attach.clicked.connect(self.attach_file); bottom.addWidget(attach); self.attachment_hint = QLabel("Dosya ekle veya bir şey iste"); self.attachment_hint.setObjectName("composerHint"); bottom.addWidget(self.attachment_hint); bottom.addStretch()
        model_label = QLabel("Model"); model_label.setObjectName("modelLabel"); bottom.addWidget(model_label); self.models = QComboBox(); self.models.setMinimumWidth(190); self.models.setMinimumHeight(34); self.models.setEditable(False); self.models.setAccessibleName("Model seçimi"); self.models.addItem(CONFIG.profile().model or "model seçilmedi"); self.models.currentTextChanged.connect(self.select_model); bottom.addWidget(self.models)
        send = QPushButton("↑"); send.setObjectName("send"); send.setFixedSize(40, 40); send.setFont(self.font()); send.clicked.connect(self.send_message); bottom.addWidget(send, alignment=Qt.AlignmentFlag.AlignVCenter); cl.addLayout(bottom)
        cr.addWidget(composer, 3); cr.addStretch(1); ml.addWidget(composer_row, 0)
        self.settings_panel = SettingsPanel(self)
        self.store_panel = ModelStorePanel(self)
        self.main_stack = QStackedWidget(); self.main_stack.addWidget(main); self.main_stack.addWidget(self.settings_panel); self.main_stack.addWidget(self.store_panel); self.main_stack.setCurrentWidget(main)
        self.install_shortcuts()
        root.addWidget(self.main_stack, 1)
        self.show_empty_state()

    def show_empty_state(self) -> None:
        c = THEMES[CONFIG.theme]
        self.empty_state = True
        layout = self.empty_panel.layout()
        while layout.count():
            item = layout.takeAt(0)
            if item.widget(): item.widget().deleteLater()
        eyebrow = QLabel("YEREL ÇALIŞMA ALANI"); eyebrow.setObjectName("section"); eyebrow.setAlignment(Qt.AlignmentFlag.AlignCenter)
        title = QLabel("Yakamoz Studio"); title.setAlignment(Qt.AlignmentFlag.AlignCenter); title.setStyleSheet(f"font-size: 25px; font-weight: 700; color: {c['text']};")
        subtitle = QLabel("Edebi Türkçe ile çalışan yerel çalışma alanın."); subtitle.setObjectName("muted"); subtitle.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty_panel.layout().addWidget(eyebrow, 0, 0, 1, 4); self.empty_panel.layout().addWidget(title, 1, 0, 1, 4); self.empty_panel.layout().addWidget(subtitle, 2, 0, 1, 4)
        suggestions = [
            ("Projeyi incele\nKlasör yapısını ve önemli dosyaları özetle", "Projeyi incele"),
            ("Bir dosyayı özetle\nEklediğim dosyanın ana noktalarını çıkar", "Eklediğim dosyayı özetle"),
            ("Skill tasarla\nYeni bir Yakamoz yeteneği oluşturmama yardım et", "Yeni bir skill tasarlayalım"),
            ("Studio’yu ayarla\nModel ve çalışma alanı ayarlarını gözden geçir", "Studio ayarlarımı kontrol et"),
        ]
        for index, (label, prompt) in enumerate(suggestions):
            button = QPushButton(label); button.setObjectName("suggestion"); button.setMinimumHeight(82); button.clicked.connect(lambda _checked=False, value=prompt: self.suggestion_clicked(value)); self.empty_panel.layout().addWidget(button, 3 + index // 2, index % 2)
        self.chat_stack.setCurrentIndex(0)

    def suggestion_clicked(self, prompt: str) -> None:
        self.input.setPlainText(prompt); self.input.setFocus()

    def install_shortcuts(self) -> None:
        self.shortcuts = []
        bindings = {
            "Ctrl+D": self.attach_file,
            "Ctrl+A": self.toggle_settings,
            "Ctrl+M": self.open_model_store,
            "Ctrl+S": self.open_skills,
            "Ctrl+Y": self.new_chat,
        }
        for sequence, callback in bindings.items():
            shortcut = QShortcut(QKeySequence(sequence), self)
            shortcut.setContext(Qt.ShortcutContext.WindowShortcut)
            shortcut.activated.connect(callback)
            self.shortcuts.append(shortcut)

    def toggle_settings(self) -> None:
        """Ctrl+A metin alanında kullanılıyorsa seçimi korur; aksi durumda ayarları açar."""
        focus = QApplication.focusWidget()
        if isinstance(focus, (QTextEdit, QLineEdit)):
            focus.selectAll()
            return
        if self.main_stack.currentWidget() is self.settings_panel:
            self.show_chat()
        else:
            self.open_settings()

    def update_system_info(self) -> None:
        """Üst durum çubuğunu hafif ve bağımlılık gerektirmeden günceller."""
        if psutil is not None:
            self.cpu_metric.setText(f"CPU  {psutil.cpu_percent(interval=None):.0f}%")
            self.memory_metric.setText(f"RAM  {psutil.virtual_memory().percent:.0f}%")
            battery = psutil.sensors_battery()
            if battery is not None:
                charging = " · şarj" if battery.power_plugged else ""
                self.battery_metric.setText(f"Pil  {battery.percent:.0f}%{charging}")
            else:
                self.battery_metric.hide()
        else:
            self.cpu_metric.setText(f"CPU  {self._proc_cpu_percent()}%")
            self.memory_metric.setText(f"RAM  {self._proc_memory_percent()}%")
            battery = self._battery_from_sysfs()
            if battery is None:
                self.battery_metric.hide()
            else:
                self.battery_metric.setText(f"Pil  {battery}%")
        self.clock_metric.setText(datetime.now().strftime("%d.%m.%Y  ·  %H:%M"))

    @staticmethod
    def _proc_memory_percent() -> int:
        try:
            values = {}
            for line in Path("/proc/meminfo").read_text(encoding="utf-8").splitlines():
                key, value = line.split(":", 1); values[key] = int(value.strip().split()[0])
            return round((1 - values["MemAvailable"] / values["MemTotal"]) * 100)
        except (OSError, KeyError, ValueError, ZeroDivisionError):
            return 0

    @staticmethod
    def _proc_cpu_percent() -> int:
        try:
            load = Path("/proc/loadavg").read_text(encoding="utf-8").split()[0]
            return round(min(100.0, float(load) / max(1, __import__("os").cpu_count() or 1) * 100))
        except (OSError, IndexError, ValueError):
            return 0

    @staticmethod
    def _battery_from_sysfs() -> int | None:
        try:
            for path in Path("/sys/class/power_supply").glob("BAT*/capacity"):
                return int(path.read_text(encoding="utf-8").strip())
        except (OSError, ValueError):
            return None
        return None

    def use_prompt(self, url) -> None:
        if url.scheme() == "app" and url.host() == "prompt":
            self.input.setPlainText(url.path().lstrip("/")); self.input.setFocus()

    def append_message(self, speaker: str, text: str) -> None:
        if getattr(self, "empty_state", False):
            self.chat.clear(); self.empty_state = False; self.chat_stack.setCurrentIndex(1)
        colors = THEMES[CONFIG.theme]
        if markdown_lib:
            rendered = markdown_lib.markdown(text, extensions=["fenced_code", "tables"])
        else:
            rendered = html.escape(text).replace("\n", "<br>")
        if speaker == "Sen":
            content = f"<table align='right' cellspacing='0' cellpadding='0'><tr><td bgcolor='{colors['accent']}' style='border-radius:24px; padding:10px 16px; color:#FFFFFF'>{rendered}</td></tr></table><br clear='all'>"
        elif speaker == "Yakamoz":
            content = f"<p style='margin:16px 0 4px; color:{colors['accent']}; font-weight:600'>{speaker}</p><div style='margin:0 0 18px; line-height:1.55'>{rendered}</div>"
        else:
            content = f"<p style='margin:12px 0 4px; color:{colors['muted']}; font-weight:600'>{html.escape(speaker)}</p><div style='margin:0 0 14px; color:{colors['muted']}'>{rendered}</div>"
        self.chat.append(content)

    def new_chat(self) -> None:
        self.agent = None; self.current_session_id = None; self.attachments.clear(); self.heading.setText("Yeni sohbet"); self.show_empty_state()

    def selected_session(self) -> dict | None:
        item = self.chats.currentItem()
        session_id = item.data(Qt.ItemDataRole.UserRole) if item else self.current_session_id
        return next((session for session in self.sessions if session.get("id") == session_id), None)

    def delete_selected_chat(self) -> None:
        session = self.selected_session()
        if not session:
            QMessageBox.information(self, "Sohbet seçilmedi", "Silmek için önce eski sohbetlerden birini seç.")
            return
        answer = QMessageBox.question(self, "Sohbeti sil", f"“{session.get('title', 'Adsız sohbet')}” sohbeti silinsin mi?", QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
        if answer != QMessageBox.StandardButton.Yes:
            return
        self.sessions = [item for item in self.sessions if item.get("id") != session.get("id")]
        self.save_sessions(); self.refresh_chat_list(); self.new_chat()

    def export_selected_chat(self) -> None:
        session = self.selected_session()
        if not session and self.agent:
            session = {"id": self.current_session_id, "title": self.heading.text(), "messages": self.agent.history}
        if not session:
            QMessageBox.information(self, "Sohbet yok", "Dışa aktarmak için bir sohbet seç.")
            return
        filename, _ = QFileDialog.getSaveFileName(self, "Sohbeti dışa aktar", str(BASE_DIR / f"{session.get('title', 'sohbet')}.json"), "JSON (*.json)")
        if not filename:
            return
        try:
            safe = {"title": session.get("title", "Adsız sohbet"), "messages": [dict(item) for item in session.get("messages", []) if item.get("role") in ("user", "assistant")]}
            Path(filename).write_text(json.dumps(safe, ensure_ascii=False, indent=2), encoding="utf-8")
            QMessageBox.information(self, "Sohbet aktarıldı", "Sohbet JSON dosyası olarak kaydedildi.")
        except OSError as exc:
            QMessageBox.warning(self, "Aktarılamadı", f"Sohbet kaydedilemedi: {exc}")

    def import_chat(self) -> None:
        filename, _ = QFileDialog.getOpenFileName(self, "Sohbet içe aktar", str(BASE_DIR), "JSON (*.json)")
        if not filename:
            return
        try:
            payload = json.loads(Path(filename).read_text(encoding="utf-8"))
            imported = payload if isinstance(payload, list) else [payload]
            added = 0
            for item in imported:
                if not isinstance(item, dict) or not isinstance(item.get("messages"), list):
                    continue
                messages = [message for message in item["messages"] if isinstance(message, dict) and message.get("role") in ("user", "assistant")]
                if not messages:
                    continue
                self.sessions.append({"id": uuid.uuid4().hex[:10], "title": item.get("title", "İçe aktarılan sohbet"), "messages": messages}); added += 1
            if not added:
                raise ValueError("Geçerli sohbet bulunamadı.")
            self.save_sessions(); self.refresh_chat_list(); self.open_session(self.sessions[-1]["id"]); QMessageBox.information(self, "Sohbet içe aktarıldı", f"{added} sohbet içe aktarıldı.")
        except (OSError, ValueError, TypeError, json.JSONDecodeError) as exc:
            QMessageBox.warning(self, "İçe aktarılamadı", f"Sohbet dosyası okunamadı: {exc}")

    def load_saved_history(self) -> None:
        sessions_path = BASE_DIR / "UserData" / "sessions.json"
        legacy_path = BASE_DIR / "UserData" / "admin.json"
        try:
            if sessions_path.exists():
                loaded = json.loads(sessions_path.read_text(encoding="utf-8"))
                self.sessions = loaded if isinstance(loaded, list) else []
            elif legacy_path.exists():
                messages = json.loads(legacy_path.read_text(encoding="utf-8"))
                if isinstance(messages, list) and messages:
                    title = next((str(m.get("content", "")).replace("\n", " ").strip()[:42] for m in messages if m.get("role") == "user"), "Eski sohbet")
                    self.sessions = [{"id": "legacy", "title": title or "Eski sohbet", "messages": messages}]
                    self.save_sessions()
            self.refresh_chat_list()
            if self.sessions:
                self.open_session(self.sessions[-1]["id"])
        except (OSError, ValueError, TypeError):
            return

    def refresh_chat_list(self) -> None:
        self.chats.clear(); new_item = QListWidgetItem("◇  Yeni sohbet"); new_item.setData(Qt.ItemDataRole.UserRole, None); self.chats.addItem(new_item)
        for session in self.sessions:
            item = QListWidgetItem("  " + str(session.get("title", "Adsız sohbet"))); item.setData(Qt.ItemDataRole.UserRole, session.get("id")); self.chats.addItem(item)

    def open_session(self, session_id: str) -> None:
        session = next((s for s in self.sessions if s.get("id") == session_id), None)
        if not session:
            return
        self.current_session_id = session_id; self.agent = YakamozAgent("admin", CONFIG); self.agent.history = list(session.get("messages", [])); self.heading.setText(str(session.get("title", "Sohbet"))); self.chat.clear(); self.render_messages(self.agent.history)

    def render_messages(self, messages: list[dict]) -> None:
        for message in messages[-24:]:
            content = self.message_text(message.get("content", ""))
            if message.get("role") == "user": self.append_message("Sen", content)
            elif message.get("role") == "assistant": self.append_message("Yakamoz", content)

    def open_history_item(self, item: QListWidgetItem) -> None:
        session_id = item.data(Qt.ItemDataRole.UserRole)
        if session_id is None:
            self.new_chat()
        else:
            self.open_session(str(session_id))

    def save_history(self) -> None:
        if not self.agent:
            return
        try:
            folder = BASE_DIR / "UserData"; folder.mkdir(parents=True, exist_ok=True)
            messages = []
            for item in self.agent.history:
                if item.get("role") not in ("user", "assistant"):
                    continue
                copy = dict(item); copy["content"] = self.message_text(copy.get("content", "")); messages.append(copy)
            if not messages:
                return
            if self.current_session_id is None:
                self.current_session_id = uuid.uuid4().hex[:10]
                title = next((str(m.get("content", "")).replace("\n", " ").strip()[:42] for m in messages if m.get("role") == "user"), "Yeni sohbet")
                self.sessions.append({"id": self.current_session_id, "title": title or "Yeni sohbet", "messages": messages})
            else:
                session = next((s for s in self.sessions if s.get("id") == self.current_session_id), None)
                if session is None:
                    self.sessions.append({"id": self.current_session_id, "title": "Yeni sohbet", "messages": messages})
                else:
                    session["messages"] = messages
            self.save_sessions(); self.refresh_chat_list()
            (folder / "admin.json").write_text(json.dumps(messages, ensure_ascii=False, indent=2), encoding="utf-8")
        except OSError:
            return

    def save_sessions(self) -> None:
        folder = BASE_DIR / "UserData"; folder.mkdir(parents=True, exist_ok=True)
        (folder / "sessions.json").write_text(json.dumps(self.sessions, ensure_ascii=False, indent=2), encoding="utf-8")

    def attach_file(self) -> None:
        files, _ = QFileDialog.getOpenFileNames(self, "Sohbete dosya ekle")
        self.add_files(files)

    def add_files(self, files: list[str]) -> None:
        if files:
            self.attachments.extend(files)
            self.attachment_hint.setText(" · ".join(Path(f).name for f in self.attachments[-3:]))
            self.append_message("Sistem", "Dosya eklendi: " + ", ".join(Path(f).name for f in files))

    @staticmethod
    def message_text(content: str | list[dict]) -> str:
        if isinstance(content, list):
            parts = [str(part.get("text", "")) for part in content if part.get("type") == "text"]
            images = sum(1 for part in content if part.get("type") == "image_url")
            if images: parts.append(f"[{images} görsel eklendi]")
            return "\n".join(part for part in parts if part).strip()
        return str(content)

    def send_message(self) -> None:
        text = self.input.toPlainText().strip()
        if not text: return
        self.input.clear()
        if self.attachments:
            chunks = []
            image_parts = []
            image_names = []
            for filename in self.attachments:
                mime, _ = mimetypes.guess_type(filename)
                if mime and mime.startswith("image/"):
                    try:
                        encoded = base64.b64encode(Path(filename).read_bytes()).decode("ascii")
                        image_parts.append({"type": "image_url", "image_url": {"url": f"data:{mime};base64,{encoded}"}}); image_names.append(Path(filename).name)
                    except OSError:
                        chunks.append(f"\n--- {Path(filename).name} ---\nGörsel okunamadı.")
                else:
                    try: chunks.append(f"\n--- {Path(filename).name} ---\n{Path(filename).read_text(encoding='utf-8', errors='replace')[:200000]}")
                    except OSError: chunks.append(f"\n--- {Path(filename).name} ---\nDosya okunamadı.")
            if chunks: text += "\n\nEkli dosyalar:" + "".join(chunks)
            message = [{"type": "text", "text": text or "Ekli görseli incele."}] + image_parts if image_parts else text
            display = text + (f"\n\nGörsel: {', '.join(image_names)}" if image_names else "")
            self.attachments.clear(); self.attachment_hint.setText("Dosya ekle veya bir şey iste")
        else:
            message = text; display = text
        self.append_message("Sen", display); self.status.setText("● düşünüyor…")
        if self.agent is None: self.agent = YakamozAgent("admin", CONFIG)
        self.worker = AgentWorker(self.agent, message); self.worker.event.connect(self.handle_event); self.worker.start()

    def handle_event(self, event: dict) -> None:
        tip = event.get("tip")
        if tip == "cevap": self.append_message("Yakamoz", event["metin"]); self.save_history(); self.status.setText("● hazır"); self.notify_response_ready()
        elif tip == "hata": self.append_message("Hata", event["metin"]); self.status.setText("● bağlantı kurulamadı"); self.runtime_status.setText("Bağlantı yok"); self.engine_metric.setText("Motor  çevrimdışı")
        elif tip == "kalkan": self.append_message("Yakamoz Kalkan", event["sonuc"])
        elif tip == "arac": self.append_message("Araç", f"{event['arac']}: {event['sonuc']}")
        elif tip == "onay" and QMessageBox.question(self, "Yakamoz izin istiyor", event["gerekce"], QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No) == QMessageBox.StandardButton.Yes:
            for follow in self.agent.onayla_ve_devam(True): self.handle_event(follow)

    def refresh_models(self) -> None:
        self.status.setText("● motor kontrol ediliyor"); self.runtime_status.setText("Kontrol ediliyor"); self.engine_metric.setText("Motor  kontrol…"); self.model_worker = ModelWorker(); self.model_worker.done.connect(self.set_models); self.model_worker.start()

    def set_models(self, models: list) -> None:
        self.models.blockSignals(True); self.models.clear(); available = models or ["model seçilmedi"]; self.models.addItems(available); selected = CONFIG.profile().model if CONFIG.profile().model in available else available[0]; self.models.setCurrentText(selected); self.models.blockSignals(False); connected = bool(models); self.status.setText("● motor bağlı" if connected else "● motor bağlı değil"); self.runtime_status.setText("Bağlı" if connected else "Hazır değil"); self.runtime_model.setText(selected); self.runtime_provider.setText(CONFIG.profile().name); elapsed = getattr(self.model_worker, "elapsed_ms", 0); self.engine_metric.setText(f"Motor  {elapsed} ms" if connected else "Motor  çevrimdışı")

    def select_model(self, value: str) -> None:
        if value and value != "model seçilmedi": CONFIG.profile().model = value; save_config(CONFIG)

    def notify_response_ready(self) -> None:
        if self.tray and CONFIG.notifications_enabled and (self.isMinimized() or not self.isActiveWindow()):
            self.tray.showMessage("Yakamoz yanıtı hazır", "Sohbetine dönmek için bildirime tıklayabilirsin.", QSystemTrayIcon.MessageIcon.Information, 5000)

    def show_chat(self) -> None:
        self.main_stack.setCurrentWidget(self.main_stack.widget(0))

    def open_model_store(self) -> None:
        self.main_stack.setCurrentWidget(self.store_panel)

    def show_setup(self) -> None:
        SetupDialog(self).exec()

    def open_settings(self, page: int = 0) -> None:
        self.main_stack.setCurrentWidget(self.settings_panel); self.settings_panel.pages.setCurrentIndex(page); self.settings_panel.settings_nav.setCurrentRow(page); self.set_theme(CONFIG.theme)

    def open_skills(self) -> None:
        SkillsDialog(self).exec(); self.agent = None

    def closeEvent(self, event) -> None:
        """Arka plandaki Qt iş parçacıkları kapanmadan uygulamanın düşmesini önler."""
        for worker in (self.model_worker, self.worker, getattr(self.store_panel, "worker", None)):
            if worker and worker.isRunning():
                worker.requestInterruption()
                worker.quit()
                if not worker.wait(800):
                    worker.terminate()
                    worker.wait(200)
        event.accept()


def main() -> None:
    app = QApplication.instance() or QApplication([]); window = Studio(); window.show(); app.exec()


if __name__ == "__main__": main()
