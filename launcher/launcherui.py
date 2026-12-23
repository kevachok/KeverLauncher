import sys
import re
import time
import json
import subprocess
import webbrowser
import uuid as uuid_mod
import traceback
from pathlib import Path

from PyQt6.QtWidgets import (
    QApplication, QWidget, QPushButton, QVBoxLayout, QHBoxLayout,
    QStackedWidget, QStackedLayout, QLabel, QDialog, QComboBox, QMessageBox,
    QLineEdit, QListWidget, QListWidgetItem, QFileDialog, QSlider, QProgressBar
)
from PyQt6.QtGui import QIcon, QFont, QFontDatabase, QPixmap, QPainter, QColor, QPalette
from PyQt6.QtCore import pyqtSignal, Qt, QThread

from pypresence import Presence
import minecraft_launcher_lib

BASE_DIR = Path(__file__).resolve().parent
RES_DIR = BASE_DIR / "resources"
if not RES_DIR.is_dir() and (BASE_DIR / "rescources").is_dir():
    RES_DIR = BASE_DIR / "rescources"
BG_DIR = BASE_DIR / "backgrounds"
ICON = RES_DIR / "icon.png"
ICON_ICO_CANDIDATES = (BASE_DIR / "icon.ico", RES_DIR / "icon.ico")

def get_app_icon():
    """Возвращает ICO, если оно есть рядом с лаунчером или в resources."""
    for icon_path in ICON_ICO_CANDIDATES:
        if icon_path.is_file():
            icon = QIcon(str(icon_path))
            if not icon.isNull():
                return icon
    if ICON.is_file():
        icon = QIcon(str(ICON))
        if not icon.isNull():
            return icon
    return QIcon()

DEFAULT_BG = BG_DIR / "default.png"

LAUNCHER_VERSION = "1.0.2"

GITHUB_REPO = "kevachok/KeverLauncher"
GITHUB_API_LATEST = f"https://api.github.com/repos/{GITHUB_REPO}/releases/latest"
GITHUB_RELEASES_URL = f"https://github.com/{GITHUB_REPO}/releases"

CLIENT_ID = "YOUR_CLIENT_ID_HERE"
REDIRECT_URL = "http://localhost:12345/callback"

MC_DIR = Path(minecraft_launcher_lib.utils.get_minecraft_directory())
SETTINGS_FILE = MC_DIR / "keverlauncher_settings.json"
ACCOUNTS_FILE = MC_DIR / "keverlauncher_accounts.json"

# Discord RPC отключён, чтобы RPC.connect() не блокировал запуск лаунчера.
# При необходимости подключение можно вернуть позже через неблокирующий поток.
RPC = None

start_time = int(time.time())

FONT_FILES = [
    "Unbounded-Bold.ttf",
    "Unbounded-ExtraBold.ttf",
    "Unbounded-Black.ttf",
]

# Qt font database must only be accessed after QApplication is created.
# Loading fonts at module import time can cause a native Qt crash on Windows.
FAMILY = "Segoe UI"


def load_application_fonts():
    global FAMILY
    families = set()
    for fname in FONT_FILES:
        fpath = RES_DIR / fname
        if not fpath.exists():
            continue
        try:
            font_id = QFontDatabase.addApplicationFont(str(fpath))
            if font_id != -1:
                families.update(QFontDatabase.applicationFontFamilies(font_id))
        except Exception as exc:
            print(f"[Fonts] Could not load {fpath.name}: {exc}")
    FAMILY = next(iter(families), "Segoe UI")

THEMES = {
    "Dark": {
        "sidebar_bg": "#1e2228",
        "sidebar_border": "#2a2f3a",
        "content_bg": "#252a33",
        "button_bg": "#2a2f3a",
        "button_border": "#3a3f4b",
        "button_hover": "#3a3f4b",
        "text_color": "#abb2bf",
        "title_color": "#ffffff",
        "accent_color": "#4a9eff",
        "accent_hover": "#5aafff",
        "overlay_bg": "rgba(30, 34, 40, 191)",
        "input_bg": "#2a2f3a",
    },
    "Light": {
        "sidebar_bg": "#f5f5f5",
        "sidebar_border": "#d0d0d0",
        "content_bg": "#ffffff",
        "button_bg": "#f5f5f5",
        "button_border": "#c8c8c8",
        "button_hover": "#e5e5e5",
        "text_color": "#111111",
        "title_color": "#000000",
        "accent_color": "#2196F3",
        "accent_hover": "#1976D2",
        "overlay_bg": "rgba(245, 245, 245, 204)",
        "input_bg": "#f5f5f5",
    },
    "Blue": {
        "sidebar_bg": "#1a2332",
        "sidebar_border": "#2a3f5a",
        "content_bg": "#1e2d42",
        "button_bg": "#2a3f5a",
        "button_border": "#3a5f8a",
        "button_hover": "#3a5f8a",
        "text_color": "#b0c4de",
        "title_color": "#ffffff",
        "accent_color": "#5dade2",
        "accent_hover": "#3498db",
        "overlay_bg": "rgba(26, 35, 50, 191)",
        "input_bg": "#2a3f5a",
    },
}


def get_background_path(version: str) -> Path:
    bg = BG_DIR / f"{version}.png"
    return bg if bg.exists() else DEFAULT_BG


def normalize_ram_gb(value, default=4):
    """Accept RAM settings such as 8, "8", "8 GB" or "8G"."""
    try:
        if isinstance(value, str):
            cleaned = value.strip().upper().replace("GB", "").replace("G", "").strip()
            value = cleaned
        ram = int(float(value))
        return max(1, min(16, ram))
    except (TypeError, ValueError, OverflowError):
        return default


def load_settings():
    default = {
        "mc_path": str(MC_DIR),
        "java_path": "",
        "ram": 4,
        "theme": "Dark",
        "language": "Русский",
        "last_version": "",
        "auto_java": True,
    }
    if SETTINGS_FILE.exists():
        try:
            with open(SETTINGS_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
                for k, v in default.items():
                    if k not in data:
                        data[k] = v
                # Older settings files may store values like "8 GB".
                data["ram"] = normalize_ram_gb(data.get("ram", default["ram"]))
                return data
        except Exception:
            pass
    return default


def save_settings(settings: dict):
    try:
        MC_DIR.mkdir(parents=True, exist_ok=True)
        with open(SETTINGS_FILE, "w", encoding="utf-8") as f:
            json.dump(settings, f, indent=4, ensure_ascii=False)
    except Exception as e:
        print(f"[Settings] Save error: {e}")


def load_accounts():
    default = {"active": None, "offline": [], "microsoft": []}
    if ACCOUNTS_FILE.exists():
        try:
            with open(ACCOUNTS_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
                for k in default:
                    if k not in data:
                        data[k] = default[k]
                return data
        except Exception:
            pass
    return default


def save_accounts(accounts: dict):
    try:
        MC_DIR.mkdir(parents=True, exist_ok=True)
        with open(ACCOUNTS_FILE, "w", encoding="utf-8") as f:
            json.dump(accounts, f, indent=4, ensure_ascii=False)
    except Exception as e:
        print(f"[Accounts] Save error: {e}")


def build_global_stylesheet(theme_name: str) -> str:
    t = THEMES.get(theme_name, THEMES["Dark"])
    return f"""
        QWidget {{
            font-family: "{FAMILY}", "Segoe UI", sans-serif;
            color: {t['text_color']};
        }}
        #sidebar {{
            background-color: {t['sidebar_bg']};
            border-right: 1px solid {t['sidebar_border']};
        }}
        #homePage, #buildsPage, #settingsPage, #accountsPage {{
            background-color: {t['content_bg']};
        }}
        QLabel {{
            background: transparent;
            color: {t['text_color']};
        }}
        QPushButton {{
            color: {t['title_color']};
        }}
        #navBtn {{
            background-color: transparent;
            border: none;
            border-radius: 8px;
            font-family: "{FAMILY}";
            font-weight: 800;
            font-size: 16px;
            color: {t['text_color']};
            text-align: left;
            padding-left: 20px;
        }}
        #navBtn:hover {{
            background-color: rgba(255, 255, 255, 0.05);
            color: {t['title_color']};
        }}
        #settingsBtn {{
            background-color: {t['button_bg']};
            border: 1px solid {t['button_border']};
            border-radius: 6px;
            font-family: "{FAMILY}";
            font-weight: 700;
            font-size: 14px;
            color: {t['title_color']};
            text-align: left;
            padding-left: 15px;
        }}
        #settingsBtn:hover {{
            background-color: {t['button_hover']};
        }}
        #actionBtn {{
            background-color: {t['accent_color']};
            border: none;
            border-radius: 6px;
            font-family: "{FAMILY}";
            font-weight: 700;
            font-size: 14px;
            color: #ffffff;
        }}
        #actionBtn:hover {{
            background-color: {t['accent_hover']};
        }}
        #secondaryBtn {{
            background-color: {t['button_bg']};
            border: 1px solid {t['button_border']};
            border-radius: 6px;
            font-family: "{FAMILY}";
            font-weight: 700;
            font-size: 14px;
            color: {t['title_color']};
        }}
        #secondaryBtn:hover {{
            background-color: {t['button_hover']};
        }}
        QComboBox {{
            background-color: {t['input_bg']};
            border: 1px solid {t['button_border']};
            border-radius: 4px;
            padding: 8px 12px;
            font-family: "{FAMILY}";
            font-weight: 700;
            font-size: 14px;
            color: {t['title_color']};
        }}
        QComboBox::drop-down {{
            border: none;
        }}
        QLineEdit {{
            background-color: {t['input_bg']};
            border: 1px solid {t['button_border']};
            border-radius: 4px;
            padding: 8px;
            font-family: "{FAMILY}";
            font-weight: 700;
            font-size: 14px;
            color: {t['title_color']};
        }}
        QListWidget {{
            background-color: {t['input_bg']};
            border: 1px solid {t['button_border']};
            border-radius: 6px;
            font-family: "{FAMILY}";
            font-weight: 700;
            font-size: 14px;
            color: {t['title_color']};
        }}
        QListWidget::item {{
            padding: 10px;
            border-bottom: 1px solid {t['button_border']};
            color: {t['title_color']};
        }}
        QListWidget::item:selected {{
            background-color: {t['accent_color']};
            color: #ffffff;
        }}
        QMessageBox, QInputDialog {{
            background-color: {t['content_bg']};
            color: {t['text_color']};
        }}
        QMessageBox QLabel {{ color: {t['text_color']}; background: transparent; }}
        QToolTip {{ background-color: {t['button_bg']}; color: {t['title_color']}; border: 1px solid {t['button_border']}; }}
    """


class BackgroundWidget(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self._pixmap = QPixmap()

    def set_pixmap(self, path: Path):
        self._pixmap = QPixmap(str(path))
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)

        if self._pixmap.isNull():
            painter.fillRect(self.rect(), QColor("#252a33"))
            painter.end()
            return

        scaled = self._pixmap.scaled(
            self.size(),
            Qt.AspectRatioMode.KeepAspectRatioByExpanding,
            Qt.TransformationMode.SmoothTransformation
        )

        x = (self.width() - scaled.width()) // 2
        y = (self.height() - scaled.height()) // 2
        painter.drawPixmap(x, y, scaled)
        painter.end()


class OverlayWidget(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self._color = QColor(30, 34, 40, 191)

    def set_overlay_color(self, color_str: str):
        # QColor does not consistently parse CSS rgba(...) strings. Parse them
        # explicitly so the Light theme does not keep the default dark overlay.
        match = re.fullmatch(
            r"\\s*rgba\\(\\s*(\\d+)\\s*,\\s*(\\d+)\\s*,\\s*(\\d+)\\s*,\\s*(\\d+)\\s*\\)\\s*",
            color_str,
            re.IGNORECASE,
        )
        if match:
            r, g, b, a = (int(value) for value in match.groups())
            self._color = QColor(r, g, b, a)
        else:
            c = QColor(color_str)
            if c.isValid():
                self._color = c
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.fillRect(self.rect(), self._color)
        painter.end()


def dialog_stylesheet(theme_name="Dark"):
    t = THEMES.get(theme_name, THEMES["Dark"])
    return f"""
        QDialog {{ background-color: {t['content_bg']}; color: {t['text_color']}; }}
        QLabel {{ background: transparent; color: {t['text_color']}; }}
        QComboBox, QLineEdit {{
            background-color: {t['input_bg']}; color: {t['title_color']};
            border: 1px solid {t['button_border']}; border-radius: 5px;
            padding: 8px;
        }}
        QComboBox QAbstractItemView {{
            background-color: {t['input_bg']}; color: {t['title_color']};
            selection-background-color: {t['accent_color']};
            selection-color: #ffffff;
        }}
        QPushButton {{
            background-color: {t['button_bg']}; color: {t['title_color']};
            border: 1px solid {t['button_border']}; border-radius: 5px;
            padding: 7px 12px;
        }}
        QPushButton#actionBtn {{
            background-color: {t['accent_color']}; color: #ffffff; border: none;
        }}
        QPushButton#secondaryBtn {{ background-color: {t['button_bg']}; }}
    """


class ThemeDialog(QDialog):
    def __init__(self, parent=None, current_theme="Dark"):
        super().__init__(parent)
        current_theme_name = getattr(parent, "settings", {}).get("theme", "Dark") if parent else "Dark"
        self.setStyleSheet(dialog_stylesheet(current_theme_name))
        self.setWindowTitle("Выбор темы")
        self.resize(400, 200)
        layout = QVBoxLayout(self)

        label = QLabel("Выберите тему оформления:")
        label.setStyleSheet("font-family: 'Unbounded'; font-weight: 700; font-size: 14px;")
        layout.addWidget(label)

        self.theme_combo = QComboBox()
        self.theme_combo.addItems(list(THEMES.keys()))
        self.theme_combo.setCurrentText(current_theme)
        layout.addWidget(self.theme_combo)

        btn_layout = QHBoxLayout()
        ok_btn = QPushButton("Применить")
        ok_btn.setObjectName("actionBtn")
        ok_btn.clicked.connect(self.accept)
        cancel_btn = QPushButton("Отмена")
        cancel_btn.setObjectName("secondaryBtn")
        cancel_btn.clicked.connect(self.reject)
        btn_layout.addWidget(ok_btn)
        btn_layout.addWidget(cancel_btn)
        layout.addLayout(btn_layout)


class LanguageDialog(QDialog):
    def __init__(self, parent=None, current_lang="Русский"):
        super().__init__(parent)
        current_theme_name = getattr(parent, "settings", {}).get("theme", "Dark") if parent else "Dark"
        self.setStyleSheet(dialog_stylesheet(current_theme_name))
        self.setWindowTitle("Выбор языка")
        self.resize(400, 200)
        layout = QVBoxLayout(self)

        label = QLabel("Выберите язык интерфейса:")
        label.setStyleSheet("font-family: 'Unbounded'; font-weight: 700; font-size: 14px;")
        layout.addWidget(label)

        self.lang_combo = QComboBox()
        self.lang_combo.addItems(["Русский", "English"])
        self.lang_combo.setCurrentText(current_lang)
        layout.addWidget(self.lang_combo)

        btn_layout = QHBoxLayout()
        ok_btn = QPushButton("Применить")
        ok_btn.setObjectName("actionBtn")
        ok_btn.clicked.connect(self.accept)
        cancel_btn = QPushButton("Отмена")
        cancel_btn.setObjectName("secondaryBtn")
        cancel_btn.clicked.connect(self.reject)
        btn_layout.addWidget(ok_btn)
        btn_layout.addWidget(cancel_btn)
        layout.addLayout(btn_layout)


class MinecraftSettingsDialog(QDialog):
    def __init__(self, parent=None, current_path="", current_java="", current_ram=4, auto_java=True):
        super().__init__(parent)
        self.setWindowTitle("Настройки Minecraft")
        self.resize(600, 400)
        layout = QVBoxLayout(self)

        mc_label = QLabel("Путь к Minecraft:")
        mc_label.setStyleSheet("font-family: 'Unbounded'; font-weight: 700; font-size: 14px;")
        layout.addWidget(mc_label)

        mc_path_layout = QHBoxLayout()
        self.path_edit = QLabel(current_path)
        self.path_edit.setStyleSheet("background-color: #2a2f3a; border: 1px solid #3a3f4b; border-radius: 4px; padding: 8px; font-family: 'Unbounded'; font-weight: 700; font-size: 12px; color: #abb2bf;")
        self.path_edit.setWordWrap(True)
        mc_path_layout.addWidget(self.path_edit)

        mc_browse_btn = QPushButton("Обзор")
        mc_browse_btn.setObjectName("secondaryBtn")
        mc_browse_btn.clicked.connect(self.browse_mc_path)
        mc_path_layout.addWidget(mc_browse_btn)
        layout.addLayout(mc_path_layout)

        java_label = QLabel("Путь к Java:")
        java_label.setStyleSheet("font-family: 'Unbounded'; font-weight: 700; font-size: 14px; margin-top: 20px;")
        layout.addWidget(java_label)

        java_path_layout = QHBoxLayout()
        java_display = current_java if current_java else "Автоматически"
        self.java_edit = QLabel(java_display)
        self.java_edit.setStyleSheet("background-color: #2a2f3a; border: 1px solid #3a3f4b; border-radius: 4px; padding: 8px; font-family: 'Unbounded'; font-weight: 700; font-size: 12px; color: #abb2bf;")
        self.java_edit.setWordWrap(True)
        java_path_layout.addWidget(self.java_edit)

        java_browse_btn = QPushButton("Обзор")
        java_browse_btn.setObjectName("secondaryBtn")
        java_browse_btn.clicked.connect(self.browse_java_path)
        java_path_layout.addWidget(java_browse_btn)

        auto_btn = QPushButton("Авто")
        auto_btn.setObjectName("actionBtn")
        auto_btn.clicked.connect(self.auto_detect_java)
        java_path_layout.addWidget(auto_btn)
        layout.addLayout(java_path_layout)

        self.ram_label = QLabel(f"Выделенная память: {current_ram} GB")
        self.ram_label.setStyleSheet("font-family: 'Unbounded'; font-weight: 700; font-size: 14px; margin-top: 20px;")
        layout.addWidget(self.ram_label)

        self.ram_slider = QSlider(Qt.Orientation.Horizontal)
        self.ram_slider.setMinimum(1)
        self.ram_slider.setMaximum(16)
        self.ram_slider.setValue(current_ram)
        self.ram_slider.setStyleSheet("""
            QSlider::groove:horizontal {
                border: 1px solid #3a3f4b;
                height: 8px;
                background: #2a2f3a;
                margin: 2px 0;
                border-radius: 4px;
            }
            QSlider::handle:horizontal {
                background: #4a9eff;
                border: 1px solid #5aafff;
                width: 18px;
                margin: -2px 0;
                border-radius: 9px;
            }
            QSlider::sub-page:horizontal {
                background: #4a9eff;
                border-radius: 4px;
            }
        """)
        self.ram_slider.valueChanged.connect(lambda v: self.ram_label.setText(f"Выделенная память: {v} GB"))
        layout.addWidget(self.ram_slider)

        layout.addStretch()

        btn_layout = QHBoxLayout()
        ok_btn = QPushButton("Сохранить")
        ok_btn.setObjectName("actionBtn")
        ok_btn.clicked.connect(self.accept)
        cancel_btn = QPushButton("Отмена")
        cancel_btn.setObjectName("secondaryBtn")
        cancel_btn.clicked.connect(self.reject)
        btn_layout.addWidget(ok_btn)
        btn_layout.addWidget(cancel_btn)
        layout.addLayout(btn_layout)

    def browse_mc_path(self):
        path = QFileDialog.getExistingDirectory(self, "Выберите папку Minecraft")
        if path:
            self.path_edit.setText(path)

    def browse_java_path(self):
        path, _ = QFileDialog.getOpenFileName(self, "Выберите java.exe", "", "Executable (*.exe)")
        if path:
            self.java_edit.setText(path)

    def auto_detect_java(self):
        try:
            java_versions = minecraft_launcher_lib.java_utils.find_system_java_versions()
            if java_versions:
                java_path = java_versions[0].get("path", "")
                if java_path:
                    self.java_edit.setText(java_path)
                    QMessageBox.information(self, "Java найдена", f"Найдено версий Java: {len(java_versions)}\nИспользуется: {java_path}")
                else:
                    QMessageBox.warning(self, "Java не найдена", "Не удалось определить путь к Java.")
            else:
                QMessageBox.warning(self, "Java не найдена", "Системные версии Java не обнаружены.")
        except Exception as e:
            QMessageBox.critical(self, "Ошибка", f"Не удалось найти Java: {e}")


class HomePage(QWidget):
    play_clicked = pyqtSignal()
    version_changed = pyqtSignal(str)

    def __init__(self, versions_list, last_version="", parent=None):
        super().__init__(parent)
        self.setObjectName("homePage")
        self.versions_list = versions_list

        stacked = QStackedLayout(self)
        stacked.setStackingMode(QStackedLayout.StackingMode.StackAll)

        self.bg_widget = BackgroundWidget()
        stacked.addWidget(self.bg_widget)

        self.overlay = OverlayWidget()
        overlay_layout = QVBoxLayout(self.overlay)
        overlay_layout.setContentsMargins(40, 40, 40, 40)

        title = QLabel("Главная")
        title.setStyleSheet("font-family: 'Unbounded'; font-weight: 900; font-size: 32px; color: #ffffff;")
        overlay_layout.addWidget(title)

        desc = QLabel("Добро пожаловать в KeverLauncher!\nЗдесь вы можете управлять своими сборками.")
        desc.setStyleSheet("font-family: 'Unbounded'; font-weight: 700; font-size: 14px; color: #ffffff;")
        overlay_layout.addWidget(desc)
        overlay_layout.addStretch()

        version_layout = QHBoxLayout()
        v_label = QLabel("Выбрана версия:")
        v_label.setStyleSheet("font-family: 'Unbounded'; font-weight: 700; font-size: 14px; color: #ffffff;")
        version_layout.addWidget(v_label)

        self.version_combo = QComboBox()
        self.version_combo.addItems(versions_list)
        if last_version and last_version in versions_list:
            self.version_combo.setCurrentText(last_version)
        self.version_combo.setStyleSheet("""
            QComboBox { background-color: #2a2f3a; border: 1px solid #3a3f4b; border-radius: 4px; padding: 8px 12px; font-family: 'Unbounded'; font-weight: 700; font-size: 14px; color: #ffffff; }
            QComboBox::drop-down { border: none; }
        """)
        self.version_combo.currentTextChanged.connect(self.on_version_changed)
        version_layout.addWidget(self.version_combo)
        overlay_layout.addLayout(version_layout)

        play_btn = QPushButton("▶  Играть")
        play_btn.setFixedHeight(60)
        play_btn.setStyleSheet("""
            QPushButton { background-color: #4a9eff; border: none; border-radius: 8px; font-family: 'Unbounded'; font-weight: 800; font-size: 18px; color: #ffffff; }
            QPushButton:hover { background-color: #5aafff; }
            QPushButton:pressed { background-color: #3a8eef; }
        """)
        play_btn.clicked.connect(self.on_play_clicked)
        overlay_layout.addWidget(play_btn)

        stacked.addWidget(self.overlay)
        # StackAll keeps every page visible, but the first page remains on top
        # unless the current index is changed. Raise the overlay so its labels,
        # version selector and Play button are visible above the background.
        stacked.setCurrentWidget(self.overlay)
        self.update_background(self.version_combo.currentText())

    def update_background(self, version: str):
        bg_path = get_background_path(version)
        self.bg_widget.set_pixmap(bg_path)

    def on_version_changed(self, version: str):
        self.update_background(version)
        self.version_changed.emit(version)

    def on_play_clicked(self):
        self.play_clicked.emit()


class BuildsPage(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("buildsPage")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(40, 40, 40, 40)
        layout.setSpacing(20)

        title = QLabel("Сборки")
        title.setStyleSheet("font-family: 'Unbounded'; font-weight: 900; font-size: 32px;")
        layout.addWidget(title)

        desc = QLabel("Данный раздел в разработке")
        desc.setStyleSheet("font-family: 'Unbounded'; font-weight: 700; font-size: 14px;")
        layout.addWidget(desc)
        layout.addStretch()


class AccountsPage(QWidget):
    microsoft_clicked = pyqtSignal()
    account_selected = pyqtSignal(dict)

    def __init__(self, accounts_data: dict, parent=None):
        super().__init__(parent)
        self.setObjectName("accountsPage")
        self.accounts_data = accounts_data

        layout = QVBoxLayout(self)
        layout.setContentsMargins(40, 40, 40, 40)
        layout.setSpacing(20)

        title = QLabel("Аккаунты")
        title.setStyleSheet("font-family: 'Unbounded'; font-weight: 900; font-size: 32px;")
        layout.addWidget(title)

        desc = QLabel("Управление аккаунтами Minecraft.")
        desc.setStyleSheet("font-family: 'Unbounded'; font-weight: 700; font-size: 14px;")
        layout.addWidget(desc)

        ms_btn = QPushButton("🔵  Войти через Microsoft (в разработке)")
        ms_btn.setFixedHeight(50)
        ms_btn.setStyleSheet("QPushButton { background-color: #4a9eff; border: none; border-radius: 6px; font-family: 'Unbounded'; font-weight: 700; font-size: 14px; color: #ffffff; text-align: left; padding-left: 15px; } QPushButton:hover { background-color: #5aafff; }")
        ms_btn.clicked.connect(self.microsoft_clicked.emit)
        layout.addWidget(ms_btn)

        offline_label = QLabel("Оффлайн аккаунты:")
        self.offline_label = offline_label
        offline_label.setStyleSheet("font-family: 'Unbounded'; font-weight: 700; font-size: 14px; color: #ffffff; margin-top: 10px;")
        layout.addWidget(offline_label)

        self.accounts_list = QListWidget()
        self.accounts_list.setStyleSheet("""
            QListWidget, QListWidget::viewport { background-color: #2a2f3a; color: #ffffff; border: 1px solid #3a3f4b; border-radius: 6px; }
            QListWidget { font-family: 'Unbounded'; font-weight: 700; font-size: 14px; }
            QListWidget::item { background-color: #2a2f3a; color: #ffffff; padding: 10px; border-bottom: 1px solid #3a3f4b; }
            QListWidget::item:selected { background-color: #4a9eff; color: #ffffff; }
        """)
        self.accounts_list.itemClicked.connect(self.on_account_clicked)
        layout.addWidget(self.accounts_list)

        add_btn = QPushButton("+  Добавить оффлайн аккаунт")
        add_btn.setFixedHeight(50)
        add_btn.setStyleSheet("QPushButton { background-color: #2a2f3a; border: 1px solid #3a3f4b; border-radius: 6px; font-family: 'Unbounded'; font-weight: 700; font-size: 14px; color: #ffffff; } QPushButton:hover { background-color: #3a3f4b; }")
        add_btn.clicked.connect(self.add_offline_account)
        layout.addWidget(add_btn)

        layout.addStretch()
        self.refresh_list()

    def refresh_list(self):
        self.accounts_list.clear()
        for acc in self.accounts_data.get("offline", []):
            item = QListWidgetItem(f"👤  {acc['username']} (Оффлайн)")
            item.setData(Qt.ItemDataRole.UserRole, acc)
            self.accounts_list.addItem(item)
        for acc in self.accounts_data.get("microsoft", []):
            item = QListWidgetItem(f"🔵  {acc['username']} (Microsoft)")
            item.setData(Qt.ItemDataRole.UserRole, acc)
            self.accounts_list.addItem(item)

    def on_account_clicked(self, item):
        acc = item.data(Qt.ItemDataRole.UserRole)
        if acc:
            self.account_selected.emit(acc)

    def add_offline_account(self):
        dialog = QDialog(self)
        dialog.setWindowTitle("Добавить оффлайн аккаунт")
        dialog.resize(400, 150)
        dlg_layout = QVBoxLayout(dialog)

        input_field = QLineEdit()
        input_field.setPlaceholderText("Никнейм")
        input_field.setStyleSheet("QLineEdit { background-color: #2a2f3a; border: 1px solid #3a3f4b; border-radius: 4px; padding: 8px; font-family: 'Unbounded'; font-weight: 700; font-size: 14px; color: #ffffff; }")
        dlg_layout.addWidget(input_field)

        btn_layout = QHBoxLayout()
        ok_btn = QPushButton("Добавить")
        ok_btn.setStyleSheet("QPushButton { background-color: #4a9eff; border: none; border-radius: 6px; padding: 8px 16px; font-family: 'Unbounded'; font-weight: 700; font-size: 14px; color: #ffffff; } QPushButton:hover { background-color: #5aafff; }")
        ok_btn.clicked.connect(dialog.accept)
        cancel_btn = QPushButton("Отмена")
        cancel_btn.setStyleSheet("QPushButton { background-color: #3a3f4b; border: none; border-radius: 6px; padding: 8px 16px; font-family: 'Unbounded'; font-weight: 700; font-size: 14px; color: #ffffff; } QPushButton:hover { background-color: #4b5263; }")
        cancel_btn.clicked.connect(dialog.reject)
        btn_layout.addWidget(ok_btn)
        btn_layout.addWidget(cancel_btn)
        dlg_layout.addLayout(btn_layout)

        if dialog.exec():
            name = input_field.text().strip()
            if name:
                acc = {
                    "username": name,
                    "uuid": str(uuid_mod.uuid4()),
                    "token": "",
                    "type": "offline"
                }
                self.accounts_data.setdefault("offline", []).append(acc)
                save_accounts(self.accounts_data)
                self.refresh_list()


class SettingsPage(QWidget):
    theme_clicked = pyqtSignal()
    language_clicked = pyqtSignal()
    mc_settings_clicked = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("settingsPage")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(40, 40, 40, 40)
        layout.setSpacing(20)

        title = QLabel("Настройки")
        title.setStyleSheet("font-family: 'Unbounded'; font-weight: 900; font-size: 32px;")
        layout.addWidget(title)

        desc = QLabel("Настройки лаунчера.")
        desc.setStyleSheet("font-family: 'Unbounded'; font-weight: 700; font-size: 14px;")
        layout.addWidget(desc)

        settings_group = QVBoxLayout()
        settings_group.setSpacing(15)

        s1 = QPushButton("🎨  Тема оформления")
        s1.setFixedHeight(50)
        s1.setObjectName("settingsBtn")
        s1.clicked.connect(self.theme_clicked.emit)
        settings_group.addWidget(s1)

        s2 = QPushButton("🌐  Язык")
        s2.setFixedHeight(50)
        s2.setObjectName("settingsBtn")
        s2.clicked.connect(self.language_clicked.emit)
        settings_group.addWidget(s2)

        s3 = QPushButton("🎮  Настройки Minecraft")
        s3.setFixedHeight(50)
        s3.setObjectName("settingsBtn")
        s3.clicked.connect(self.mc_settings_clicked.emit)
        settings_group.addWidget(s3)

        layout.addLayout(settings_group)
        layout.addStretch()




class UpdateChecker(QThread):
    """Проверяет последний стабильный релиз GitHub в отдельном потоке."""
    update_available = pyqtSignal(str, str)
    check_failed = pyqtSignal(str)

    def run(self):
        import urllib.request

        try:
            request = urllib.request.Request(
                GITHUB_API_LATEST,
                headers={
                    "Accept": "application/vnd.github+json",
                    "User-Agent": "KeverLauncher",
                },
            )
            with urllib.request.urlopen(request, timeout=6) as response:
                release = json.loads(response.read().decode("utf-8"))

            latest_version = str(release.get("tag_name", "")).strip()
            release_url = str(release.get("html_url") or GITHUB_RELEASES_URL)
            if not latest_version:
                raise ValueError("GitHub не вернул номер последнего релиза.")

            def version_parts(value):
                # Поддерживает теги вида 1.2.3 и v1.2.3.
                numbers = re.findall(r"\d+", value)
                return tuple(int(part) for part in numbers) if numbers else ()

            current = version_parts(LAUNCHER_VERSION)
            latest = version_parts(latest_version)
            if not current or not latest:
                raise ValueError(
                    f"Не удалось сравнить версии: {LAUNCHER_VERSION} и {latest_version}"
                )

            size = max(len(current), len(latest))
            current = current + (0,) * (size - len(current))
            latest = latest + (0,) * (size - len(latest))

            if latest > current:
                self.update_available.emit(latest_version, release_url)
        except Exception as exc:
            self.check_failed.emit(str(exc))


class MainWindow(QWidget):
    def __init__(self, versions):
        super().__init__()
        self.versions = versions

        self.settings = load_settings()
        self.accounts_data = load_accounts()

        last_ver = self.settings.get("last_version", "")
        self.current_version = last_ver if last_ver in versions else (versions[0] if versions else "1.21.4")

        active = self.accounts_data.get("active")
        self.active_account = active if active else {"username": "Player", "uuid": "00000000-0000-0000-0000-000000000000", "token": ""}

        main_layout = QHBoxLayout(self)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(0)

        sidebar = QWidget()
        sidebar.setObjectName("sidebar")
        sidebar.setFixedWidth(280)
        sb_layout = QVBoxLayout(sidebar)
        sb_layout.setContentsMargins(20, 30, 20, 30)
        sb_layout.setSpacing(15)

        logo = QLabel("KeverLauncher")
        self.app_logo = logo
        logo.setObjectName("appLogo")
        logo.setStyleSheet("font-family: 'Unbounded'; font-weight: 900; font-size: 22px; padding: 10px 0;")
        sb_layout.addWidget(logo)
        sb_layout.addSpacing(20)

        self.btn_home = self._create_nav_button("Главная", "🏠")
        self.btn_builds = self._create_nav_button("Сборки", "📦")
        self.btn_accounts = self._create_nav_button("Аккаунты", "👤")
        self.btn_settings = self._create_nav_button("Настройки", "⚙️")

        sb_layout.addWidget(self.btn_home)
        sb_layout.addWidget(self.btn_builds)
        sb_layout.addWidget(self.btn_accounts)
        sb_layout.addWidget(self.btn_settings)
        sb_layout.addStretch()

        version_label = QLabel(f"v{LAUNCHER_VERSION}")
        version_label.setStyleSheet("font-family: 'Unbounded'; font-weight: 700; font-size: 12px; color: #666; padding: 10px 0;")
        version_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        sb_layout.addWidget(version_label)

        main_layout.addWidget(sidebar)

        self.content_stack = QStackedWidget()
        self.home_page = HomePage(versions, self.current_version)
        self.builds_page = BuildsPage()
        self.accounts_page = AccountsPage(self.accounts_data)
        self.settings_page = SettingsPage()

        self.content_stack.addWidget(self.home_page)
        self.content_stack.addWidget(self.builds_page)
        self.content_stack.addWidget(self.accounts_page)
        self.content_stack.addWidget(self.settings_page)
        main_layout.addWidget(self.content_stack, 1)

        self.apply_theme(self.settings.get("theme", "Dark"))

        self.btn_home.clicked.connect(lambda: self._switch_page(0))
        self.btn_builds.clicked.connect(lambda: self._switch_page(1))
        self.btn_accounts.clicked.connect(lambda: self._switch_page(2))
        self.btn_settings.clicked.connect(lambda: self._switch_page(3))

        self.home_page.play_clicked.connect(self._on_play)
        self.home_page.version_changed.connect(self._on_version_changed)
        self.settings_page.theme_clicked.connect(self._on_theme)
        self.settings_page.language_clicked.connect(self._on_language)
        self.settings_page.mc_settings_clicked.connect(self._on_mc_settings)
        self.accounts_page.microsoft_clicked.connect(self._on_microsoft)
        self.accounts_page.account_selected.connect(self._on_account_selected)

        self.setWindowTitle("KeverLauncher")
        self.resize(1270, 720)
        app_icon = get_app_icon()
        if not app_icon.isNull():
            self.setWindowIcon(app_icon)

        self._set_active_button(self.btn_home)
        self.show()

        # Проверяем обновления в фоне, не задерживая открытие лаунчера.
        self.update_checker = UpdateChecker(self)
        self.update_checker.update_available.connect(self._on_update_available)
        self.update_checker.check_failed.connect(
            lambda error: print(f"[Updates] Проверка не удалась: {error}")
        )
        self.update_checker.start()

    def _on_update_available(self, version, release_url):
        answer = QMessageBox.question(
            self,
            "Доступно обновление",
            f"Доступна новая версия KeverLauncher: {version}\n"
            f"Установлена версия: {LAUNCHER_VERSION}\n\n"
            "Открыть страницу загрузки обновления?\n\nНажмите «Нет», чтобы продолжить работу с текущей версией.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.Yes,
            )
        if answer == QMessageBox.StandardButton.Yes:
            webbrowser.open(release_url)

    def apply_theme(self, theme_name: str):
        """Apply the selected palette to both global and locally styled widgets.

        Several pages use local Qt stylesheets. Those stylesheets have higher
        priority than the application stylesheet, which previously left dark
        controls visible when the Light theme was selected. Re-map their color
        tokens before applying the global stylesheet.
        """
        self.settings["theme"] = theme_name
        t = THEMES.get(theme_name, THEMES["Dark"])

        # Always rebuild local styles from their ORIGINAL stylesheet.
        # Replacing colors in the already-modified stylesheet caused the bug:
        # Light -> Dark could not restore colors that had been overwritten.
        color_map = {
            "#2a2f3a": t["input_bg"],
            "#3a3f4b": t["button_border"],
            "#4b5263": t["button_hover"],
            "#4a9eff": t["accent_color"],
            "#5aafff": t["accent_hover"],
            "#abb2bf": t["text_color"],
            "#ffffff": t["title_color"],
            "#252a33": t["content_bg"],
            "#1e2228": t["sidebar_bg"],
        }

        for widget in [self, *self.findChildren(QWidget)]:
            if not widget.property("_kever_original_stylesheet_saved"):
                widget.setProperty("_kever_original_stylesheet", widget.styleSheet())
                widget.setProperty("_kever_original_stylesheet_saved", True)
            original_style = widget.property("_kever_original_stylesheet") or ""
            themed_style = original_style
            for old_color, new_color in color_map.items():
                themed_style = themed_style.replace(old_color, new_color)
            if widget.styleSheet() != themed_style:
                widget.setStyleSheet(themed_style)

        # Explicit application palette also themes native QMessageBox text,
        # buttons and input controls (Windows may otherwise keep black text).
        app = QApplication.instance()
        if app is not None:
            palette = app.palette()
            palette.setColor(QPalette.ColorRole.Window, QColor(t["content_bg"]))
            palette.setColor(QPalette.ColorRole.WindowText, QColor(t["text_color"]))
            palette.setColor(QPalette.ColorRole.Base, QColor(t["input_bg"]))
            palette.setColor(QPalette.ColorRole.AlternateBase, QColor(t["button_bg"]))
            palette.setColor(QPalette.ColorRole.Text, QColor(t["title_color"]))
            palette.setColor(QPalette.ColorRole.Button, QColor(t["button_bg"]))
            palette.setColor(QPalette.ColorRole.ButtonText, QColor(t["title_color"]))
            palette.setColor(QPalette.ColorRole.Highlight, QColor(t["accent_color"]))
            palette.setColor(QPalette.ColorRole.HighlightedText, QColor("#ffffff"))
            palette.setColor(QPalette.ColorRole.ToolTipBase, QColor(t["button_bg"]))
            palette.setColor(QPalette.ColorRole.ToolTipText, QColor(t["title_color"]))
            app.setPalette(palette)

        self.setStyleSheet(build_global_stylesheet(theme_name))

        # Цвет названия лаунчера всегда берётся из активной темы.
        if hasattr(self, "app_logo"):
            self.app_logo.setStyleSheet(
                f"font-family: 'Unbounded'; font-weight: 900; font-size: 22px; "
                f"color: {t['title_color']}; padding: 10px 0;"
            )

        # Явно задаём палитру списка аккаунтов и его viewport:
        # Windows иногда оставляет viewport белым даже при стилях QListWidget.
        if hasattr(self, "accounts_page"):
            ap = self.accounts_page
            ap.accounts_list.setStyleSheet(f"""
                QListWidget, QListWidget::viewport {{
                    background-color: {t['input_bg']}; color: {t['title_color']};
                    border: 1px solid {t['button_border']}; border-radius: 6px;
                }}
                QListWidget {{ font-family: "{FAMILY}"; font-weight: 700; font-size: 14px; }}
                QListWidget::item {{ background-color: {t['input_bg']}; color: {t['title_color']};
                    padding: 10px; border-bottom: 1px solid {t['button_border']}; }}
                QListWidget::item:selected {{ background-color: {t['accent_color']}; color: #ffffff; }}
            """)
            ap.offline_label.setStyleSheet(
                f"font-family: '{FAMILY}'; font-weight: 700; font-size: 14px; "
                f"color: {t['text_color']}; margin-top: 10px;"
            )
        for page_name in ("home_page", "builds_page", "accounts_page", "settings_page"):
            page = getattr(self, page_name, None)
            if page is not None:
                page.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
                page.setAutoFillBackground(True)
        if hasattr(self, "home_page") and hasattr(self.home_page, "overlay"):
            self.home_page.overlay.set_overlay_color(t["overlay_bg"])
            # The theme color replacement above maps #ffffff to the light
            # theme's dark title color. Keep the home-page foreground text
            # explicitly white for readability over the background image.
            for label in self.home_page.overlay.findChildren(QLabel):
                if label.text() in (
                        "Главная",
                        "Выбрана версия:",
                ) or "Добро пожаловать в KeverLauncher!" in label.text():
                    label.setStyleSheet(
                        "font-family: 'Unbounded'; font-weight: 800; "
                        "font-size: 14px; color: #ffffff;"
                    )
            home_title = self.home_page.overlay.findChild(QLabel)
            if home_title is not None and home_title.text() == "Главная":
                home_title.setStyleSheet(
                    "font-family: 'Unbounded'; font-weight: 900; "
                    "font-size: 32px; color: #ffffff;"
                )
        if hasattr(self, "btn_home"):
            buttons = [self.btn_home, self.btn_builds, self.btn_accounts, self.btn_settings]
            self._set_active_button(buttons[self.content_stack.currentIndex()])

    def _create_nav_button(self, text, icon):
        btn = QPushButton(f"{icon}  {text}")
        btn.setFixedHeight(55)
        btn.setObjectName("navBtn")
        return btn

    def _switch_page(self, index):
        self.content_stack.setCurrentIndex(index)
        buttons = [self.btn_home, self.btn_builds, self.btn_accounts, self.btn_settings]
        self._set_active_button(buttons[index])

    def _set_active_button(self, active_btn):
        buttons = [self.btn_home, self.btn_builds, self.btn_accounts, self.btn_settings]
        t = THEMES.get(self.settings.get("theme", "Dark"), THEMES["Dark"])
        for btn in buttons:
            if btn == active_btn:
                btn.setStyleSheet(f"""
                    QPushButton {{
                        background-color: transparent;
                        border: none;
                        border-radius: 8px;
                        font-family: '{FAMILY}';
                        font-weight: 800;
                        font-size: 16px;
                        color: {t['accent_color']};
                        text-align: left;
                        padding-left: 20px;
                    }}
                    QPushButton:hover {{
                        background-color: rgba(255, 255, 255, 0.05);
                    }}
                """)
            else:
                btn.setStyleSheet(f"""
                    QPushButton {{
                        background-color: transparent;
                        border: none;
                        border-radius: 8px;
                        font-family: '{FAMILY}';
                        font-weight: 800;
                        font-size: 16px;
                        color: {t['text_color']};
                        text-align: left;
                        padding-left: 20px;
                    }}
                    QPushButton:hover {{
                        background-color: rgba(255, 255, 255, 0.05);
                        color: {t['title_color']};
                    }}
                """)

    def _on_play(self):
        """Install the selected version if needed, then start Minecraft."""
        try:
            minecraft_directory = str(Path(
                self.settings.get("mc_path") or MC_DIR
            ).expanduser())
            Path(minecraft_directory).mkdir(parents=True, exist_ok=True)

            version = self.current_version.strip()
            if not version:
                raise RuntimeError("Сначала выберите версию Minecraft.")

            username = str(self.active_account.get("username", "Player")).strip()
            if not username:
                raise RuntimeError("У выбранного аккаунта отсутствует никнейм.")

            # The launcher library expects the account fields used by the game,
            # not the complete object stored by this launcher.
            account_type = self.active_account.get("type", "offline")
            account_options = {
                "username": username,
                "uuid": str(self.active_account.get("uuid") or uuid_mod.uuid4()),
                "token": str(self.active_account.get("token") or ("0" if account_type == "offline" else "")),
            }
            if account_type == "microsoft" and not account_options["token"]:
                raise RuntimeError(
                    "У Microsoft-аккаунта отсутствует токен. Войдите в аккаунт заново."
                )

            # is_version_valid() also returns True for versions available online,
            # even when they are not installed locally. Always call the installer:
            # minecraft-launcher-lib skips files that are already present.
            if not minecraft_launcher_lib.utils.is_version_valid(version, minecraft_directory):
                raise RuntimeError(
                    f"Версия Minecraft {version} не найдена в списке доступных версий."
                )

            progress_dialog = QDialog(self)
            progress_dialog.setWindowTitle("Установка Minecraft")
            progress_dialog.setMinimumWidth(440)
            dlg_layout = QVBoxLayout(progress_dialog)

            info_label = QLabel(f"Установка Minecraft {version}...")
            info_label.setWordWrap(True)
            dlg_layout.addWidget(info_label)

            progress_label = QLabel("Подготовка...")
            progress_label.setWordWrap(True)
            dlg_layout.addWidget(progress_label)

            progress_bar = QProgressBar()
            progress_bar.setRange(0, 100)
            progress_bar.setValue(0)
            progress_bar.setFormat("%p%")
            dlg_layout.addWidget(progress_bar)

            # minecraft_launcher_lib передаёт в setProgress текущее значение,
            # а в setMax — максимальное. Это не готовый процент.
            progress_state = {"current": 0.0, "maximum": 0.0}

            progress_dialog.setModal(True)
            progress_dialog.show()
            QApplication.processEvents()

            def set_status(status):
                progress_label.setText(str(status))
                QApplication.processEvents()

            def update_progress():
                maximum = progress_state["maximum"]
                current = progress_state["current"]

                if maximum > 0:
                    percent = round((current / maximum) * 100)
                    percent = max(0, min(100, percent))
                    progress_bar.setValue(percent)
                    progress_label.setText(f"Загрузка: {percent}%")
                else:
                    progress_bar.setValue(0)
                    progress_label.setText("Подготовка загрузки...")

                QApplication.processEvents()

            def set_progress(value):
                try:
                    progress_state["current"] = max(0.0, float(value))
                except (TypeError, ValueError):
                    return
                update_progress()

            def set_max(value):
                try:
                    progress_state["maximum"] = max(0.0, float(value))
                except (TypeError, ValueError):
                    progress_state["maximum"] = 0.0
                progress_state["current"] = 0.0
                update_progress()

            callback = {
                "setStatus": set_status,
                "setProgress": set_progress,
                "setMax": set_max,
            }
            try:
                minecraft_launcher_lib.install.install_minecraft_version(
                    version, minecraft_directory, callback=callback
                )
            finally:
                progress_dialog.close()

            # Ensure installation produced the local version directory before
            # asking the library to build the launch command.
            installed_version_dir = Path(minecraft_directory) / "versions" / version
            version_json = installed_version_dir / f"{version}.json"
            if not version_json.is_file():
                raise RuntimeError(
                    f"Установка Minecraft {version} не завершилась: "
                    f"не найден файл {version_json}. Проверьте интернет и путь к папке игры."
                )

            # Prefer the user-selected Java executable. Otherwise detect one
            # and finally fall back to Java available on PATH.
            java_path = ""
            if not self.settings.get("auto_java", True):
                java_path = str(self.settings.get("java_path", "")).strip()

            if not java_path:
                try:
                    java_versions = minecraft_launcher_lib.java_utils.find_system_java_versions()
                    if java_versions:
                        java_path = str(java_versions[0].get("path") or "")
                except Exception as java_error:
                    print(f"[Java] Automatic detection failed: {java_error}")

            if not java_path:
                import shutil
                java_path = shutil.which("java") or ""

            if not java_path:
                raise RuntimeError(
                    "Java не найдена. Установите подходящую Java или укажите путь "
                    "к java.exe/javaw.exe в настройках лаунчера."
                )

            ram = normalize_ram_gb(self.settings.get("ram", 4))
            options = {
                **account_options,
                "defaultExecutablePath": java_path,
                "jvmArguments": [f"-Xms{min(2, ram)}G", f"-Xmx{ram}G"],
                "launcherName": "KeverLauncher",
                "launcherVersion": LAUNCHER_VERSION,
            }
            # A manually selected Java path must override the runtime declared
            # by the Minecraft version. In automatic mode, let the library
            # prefer the version-specific bundled runtime.
            if not self.settings.get("auto_java", True) and self.settings.get("java_path"):
                options["executablePath"] = java_path

            command = minecraft_launcher_lib.command.get_minecraft_command(
                version, minecraft_directory, options
            )
            if not command:
                raise RuntimeError("Не удалось сформировать команду запуска Minecraft.")

            # minecraft-launcher-lib already includes jvmArguments in the
            # command; do not append another heap setting here.

            print(f"[Play] Directory: {minecraft_directory}")
            print(f"[Play] Version: {version}")
            print(f"[Play] Account: {username}")
            print(f"[Play] Java: {java_path}")
            print(f"[Play] RAM: {ram} GB")

            creation_flags = 0
            if sys.platform == "win32":
                creation_flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)

            log_path = Path(minecraft_directory) / "keverlauncher.log"
            with log_path.open("a", encoding="utf-8") as log_file:
                log_file.write(f"\\n\\n--- KeverLauncher: {version} ---\\n")
                log_file.flush()
                process = subprocess.Popen(
                    command,
                    cwd=minecraft_directory,
                    stdout=log_file,
                    stderr=subprocess.STDOUT,
                    creationflags=creation_flags,
                )
            self._minecraft_process = process
            self.settings["last_version"] = version
            save_settings(self.settings)
            QMessageBox.information(
                self, "Запуск",
                f"Minecraft {version} запускается. PID: {process.pid}"
            )

        except Exception as e:
            print(f"[Play] ERROR: {e}")
            traceback.print_exc()
            QMessageBox.critical(
                self, "Ошибка запуска",
                f"Не удалось запустить Minecraft.\n\n{e}\n\n"
                "Проверьте Java, версию игры и путь к папке Minecraft."
            )

    def _on_version_changed(self, version):
        self.current_version = version
        self.settings["last_version"] = version
        save_settings(self.settings)
        if RPC:
            try:
                RPC.update(state=f"Версия {version}", details="В главном меню", start=start_time, large_image="con", large_text="KeverLauncher")
            except Exception:
                pass

    def _on_theme(self):
        d = ThemeDialog(self, self.settings.get("theme", "Dark"))
        if d.exec():
            new_theme = d.theme_combo.currentText()
            self.apply_theme(new_theme)
            save_settings(self.settings)
            QMessageBox.information(self, "Тема", f"Тема изменена на: {new_theme}")

    def _on_language(self):
        d = LanguageDialog(self, self.settings.get("language", "Русский"))
        if d.exec():
            self.settings["language"] = d.lang_combo.currentText()
            save_settings(self.settings)
            QMessageBox.information(self, "Язык", f"Язык изменён на: {self.settings['language']}")

    def _on_mc_settings(self):
        d = MinecraftSettingsDialog(
            self,
            self.settings.get("mc_path", str(MC_DIR)),
            self.settings.get("java_path", ""),
            normalize_ram_gb(self.settings.get("ram", 4)),
            self.settings.get("auto_java", True)
        )
        if d.exec():
            self.settings["mc_path"] = d.path_edit.text()
            java_text = d.java_edit.text()
            self.settings["java_path"] = java_text if java_text != "Автоматически" else ""
            self.settings["ram"] = d.ram_slider.value()
            self.settings["auto_java"] = (java_text == "Автоматически")
            save_settings(self.settings)
            QMessageBox.information(self, "Настройки", f"Сохранено:\nПуть MC: {self.settings['mc_path']}\nJava: {self.settings['java_path'] or 'Авто'}\nRAM: {self.settings['ram']} GB")

    def _on_microsoft(self):
        if CLIENT_ID == "YOUR_CLIENT_ID_HERE":
            QMessageBox.warning(self, "Ошибка конфигурации", "Необходимо указать CLIENT_ID и REDIRECT_URL в коде!")
            return

        try:
            login_url, state, code_verifier = minecraft_launcher_lib.microsoft_account.get_secure_login_data(CLIENT_ID, REDIRECT_URL)
            webbrowser.open(login_url)

            dialog = QDialog(self)
            dialog.setWindowTitle("Авторизация Microsoft")
            dialog.resize(500, 150)
            dlg_layout = QVBoxLayout(dialog)

            info = QLabel("1. Откройте ссылку в браузере.\n2. Войдите в аккаунт.\n3. Скопируйте URL из адресной строки после перенаправления и вставьте ниже:")
            info.setWordWrap(True)
            info.setStyleSheet("font-family: 'Unbounded'; font-weight: 700; font-size: 12px;")
            dlg_layout.addWidget(info)

            url_input = QLineEdit()
            url_input.setPlaceholderText("https://localhost:12345/callback?code=...")
            dlg_layout.addWidget(url_input)

            btn_layout = QHBoxLayout()
            confirm_btn = QPushButton("Подтвердить")
            confirm_btn.setObjectName("actionBtn")
            confirm_btn.clicked.connect(dialog.accept)
            cancel_btn = QPushButton("Отмена")
            cancel_btn.setObjectName("secondaryBtn")
            cancel_btn.clicked.connect(dialog.reject)
            btn_layout.addWidget(confirm_btn)
            btn_layout.addWidget(cancel_btn)
            dlg_layout.addLayout(btn_layout)

            if dialog.exec():
                code_url = url_input.text().strip()
                try:
                    auth_code = minecraft_launcher_lib.microsoft_account.parse_auth_code_url(code_url, state)
                    login_data = minecraft_launcher_lib.microsoft_account.complete_login(CLIENT_ID, None, REDIRECT_URL, auth_code, code_verifier)

                    acc = {
                        "username": login_data["name"],
                        "uuid": login_data["id"],
                        "token": login_data["access_token"],
                        "type": "microsoft"
                    }
                    self.accounts_data.setdefault("microsoft", []).append(acc)
                    self.accounts_data["active"] = acc
                    self.active_account = acc
                    save_accounts(self.accounts_data)
                    self.accounts_page.accounts_data = self.accounts_data
                    self.accounts_page.refresh_list()
                    QMessageBox.information(self, "Успех", f"Вы вошли как {login_data['name']}!")
                except AssertionError:
                    QMessageBox.critical(self, "Ошибка", "States do not match!")
                except KeyError:
                    QMessageBox.critical(self, "Ошибка", "Url not valid")
        except Exception as e:
            QMessageBox.critical(self, "Ошибка авторизации", str(e))

    def _on_account_selected(self, acc):
        self.accounts_data["active"] = acc
        self.active_account = acc
        save_accounts(self.accounts_data)
        QMessageBox.information(self, "Аккаунт", f"Выбран аккаунт: {acc['username']}")


def get_versions():
    fallback = ["26.4.1", "26.4", "26.3", "26.2", "26.1.2", "26.1.1", "26.1", "1.21.11", "1.21.10", "1.21.9", "1.21.8", "1.21.7", "1.21.6", "1.21.5", "1.21.4", "1.21.3", "1.21.2", "1.21.1", "1.21", "1.20.6", "1.20.4", "1.20.2", "1.20.1", "1.19.4"]
    try:
        versions_data = minecraft_launcher_lib.utils.get_available_versions()
        release_versions = [v['id'] for v in versions_data if v.get('type') == 'release'][:10]
        return release_versions if release_versions else fallback
    except Exception:
        return fallback


def main():
    app = QApplication(sys.argv)
    # Устанавливаем иконку на уровне приложения (в т.ч. для панели задач Windows).
    app_icon = get_app_icon()
    if not app_icon.isNull():
        app.setWindowIcon(app_icon)
    load_application_fonts()
    app_font = QFont(FAMILY, 12)
    app_font.setWeight(QFont.Weight.Bold)
    app.setFont(app_font)

    versions = get_versions()
    print(f"[Versions] Loaded: {versions}")

    if RPC:
        try:
            RPC.update(state="Версия не запущена", details="В главном меню", start=start_time, large_image="con", large_text="KeverLauncher")
        except Exception:
            pass

    window = MainWindow(versions)
    code = app.exec()
    if RPC:
        try:
            RPC.close()
        except Exception:
            pass
    sys.exit(code)


if __name__ == "__main__":
    main()

