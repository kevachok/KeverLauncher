import sys
import os
import re
import time
import json
import subprocess
import shutil
import webbrowser
import uuid as uuid_mod
import traceback
import ast
from pathlib import Path

from PyQt6.QtWidgets import (
    QApplication, QWidget, QPushButton, QVBoxLayout, QHBoxLayout,
    QStackedWidget, QStackedLayout, QLabel, QDialog, QComboBox, QMessageBox,
    QLineEdit, QListWidget, QListWidgetItem, QFileDialog, QSlider, QProgressBar, QAbstractItemView
)
from PyQt6.QtGui import QIcon, QFont, QFontDatabase, QPixmap, QPainter, QColor, QPalette
from PyQt6.QtCore import pyqtSignal, Qt, QThread, QTimer

from pypresence import Presence
import minecraft_launcher_lib


BASE_DIR = Path(__file__).resolve().parent
BUNDLE_DIR = Path(getattr(sys, "_MEIPASS", BASE_DIR)).resolve()


def _first_asset_dir(candidates, markers=()):
    for candidate in candidates:
        try:
            candidate = Path(candidate)
            if candidate.is_dir() and (not markers or any((candidate / marker).is_file() for marker in markers)):
                return candidate.resolve()
        except (OSError, RuntimeError, TypeError):
            continue
    return Path(candidates[0]).resolve()


RES_DIR = _first_asset_dir((
    BASE_DIR / "resourcces", BASE_DIR / "resources", BASE_DIR / "rescources",
    BUNDLE_DIR / "resourcces", BUNDLE_DIR / "resources", BUNDLE_DIR / "rescources",
    BUNDLE_DIR / "launcher" / "resourcces", BUNDLE_DIR / "launcher" / "resources",
    BUNDLE_DIR / "launcher" / "rescources",
), ("Unbounded-Bold.ttf", "icon.png", "icon.ico"))

BG_DIR = _first_asset_dir((
    BASE_DIR / "backgrounds",
    BUNDLE_DIR / "backgrounds",
    BUNDLE_DIR / "launcher" / "backgrounds",
    Path.cwd() / "launcher" / "backgrounds",
), ("backgrounds.py", "default.png"))

ICON = RES_DIR / "icon.png"
ICON_ICO_CANDIDATES = (BASE_DIR / "icon.ico", RES_DIR / "icon.ico", BUNDLE_DIR / "icon.ico")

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

LAUNCHER_VERSION = "1.1.0"

GITHUB_REPO = "kevachok/KeverLauncher"
GITHUB_API_LATEST = f"https://api.github.com/repos/{GITHUB_REPO}/releases/latest"
GITHUB_RELEASES_URL = f"https://github.com/{GITHUB_REPO}/releases"

CLIENT_ID = "YOUR_CLIENT_ID_HERE"
REDIRECT_URL = "http://localhost:12345/callback"


LEGACY_MC_DIR = Path(minecraft_launcher_lib.utils.get_minecraft_directory())
APPDATA_DIR = Path(os.environ.get("APPDATA") or (Path.home() / "AppData" / "Roaming"))
MC_DIR = APPDATA_DIR / ".keverlauncher"
SETTINGS_FILE = MC_DIR / "keverlauncher_settings.json"
ACCOUNTS_FILE = MC_DIR / "keverlauncher_accounts.json"
BUILDS_FILE = MC_DIR / "keverlauncher_builds.json"
BACKGROUNDS_CONFIG = BG_DIR / "backgrounds.py"

def migrate_launcher_data():
    """Copy launcher JSON files only; do not copy or delete game files."""
    MC_DIR.mkdir(parents=True, exist_ok=True)
    for filename in ("keverlauncher_settings.json", "keverlauncher_accounts.json", "keverlauncher_builds.json"):
        source = LEGACY_MC_DIR / filename
        target = MC_DIR / filename
        if source.is_file() and not target.exists():
            try:
                shutil.copy2(source, target)
                print(f"[Migration] Copied launcher data: {filename}")
            except OSError as exc:
                print(f"[Migration] Could not copy {filename}: {exc}")

migrate_launcher_data()


RPC = None

start_time = int(time.time())

FONT_FILES = [
    "Unbounded-Bold.ttf",
    "Unbounded-ExtraBold.ttf",
    "Unbounded-Black.ttf",
]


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


def load_background_groups() -> dict:
    """Load groups from backgrounds.py; each variable maps to <variable>.png."""
    groups = {}
    if not BACKGROUNDS_CONFIG.is_file():
        return groups
    try:
        tree = ast.parse(BACKGROUNDS_CONFIG.read_text(encoding="utf-8"))
        for node in tree.body:
            if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
                name = node.targets[0].id

                if not (BG_DIR / f"{name}.png").is_file():
                    continue
                value = ast.literal_eval(node.value)
                if isinstance(value, (list, tuple)) and all(isinstance(x, (str, int, float)) for x in value):
                    groups[name] = [str(x) for x in value]
    except (OSError, SyntaxError, ValueError, TypeError) as exc:
        print(f"[Backgrounds] Could not read groups: {exc}")
    return groups


def save_background_groups(groups: dict):
    BG_DIR.mkdir(parents=True, exist_ok=True)
    lines = ["# KeverLauncher background groups. Variable name matches the PNG filename.", ""]
    for name, versions in groups.items():
        if isinstance(name, str) and name.isidentifier():
            lines.append(f"{name} = {versions!r}")
    BACKGROUNDS_CONFIG.write_text("\n".join(lines) + "\n", encoding="utf-8")


def get_background_path(version: str) -> Path:
    for group_name, versions in load_background_groups().items():
        if version in versions:
            candidate = BG_DIR / f"{group_name}.png"
            if candidate.is_file():
                return candidate

    legacy_config = BG_DIR / "backgrounds.json"
    try:
        legacy_assignments = json.loads(legacy_config.read_text(encoding="utf-8"))
        filename = legacy_assignments.get(version) if isinstance(legacy_assignments, dict) else None
        if filename:
            candidate = (BG_DIR / str(filename)).resolve()
            candidate.relative_to(BG_DIR.resolve())
            if candidate.is_file():
                return candidate
    except (OSError, ValueError, TypeError, json.JSONDecodeError):
        pass
    legacy = BG_DIR / f"{version}.png"
    return legacy if legacy.is_file() else DEFAULT_BG


def find_installed_modded_versions(minecraft_dir=None):
    """Discover existing non-vanilla installations in .minecraft/versions."""
    root = Path(minecraft_dir or MC_DIR) / "versions"
    found = []
    if not root.is_dir():
        return found
    markers = ("net.minecraftforge", "forge", "net.fabricmc", "fabric-loader",
               "neoforge", "net.neoforged", "quilt", "org.quiltmc")
    for folder in root.iterdir():
        if not folder.is_dir():
            continue
        metadata = folder / f"{folder.name}.json"
        if not metadata.is_file():
            continue
        try:
            data = json.loads(metadata.read_text(encoding="utf-8"))
            libs = " ".join(str(x.get("name", "")) for x in data.get("libraries", []) if isinstance(x, dict)).lower()
            inherits = str(data.get("inheritsFrom", ""))
            version_type = str(data.get("type", "")).lower()
            combined = f"{folder.name.lower()} {libs} {inherits.lower()}"
            if any(marker in combined for marker in markers):
                loader = next((name for marker, name in (("neoforge", "NeoForge"), ("forge", "Forge"), ("fabric", "Fabric"), ("quilt", "Quilt")) if marker in combined), "Modded")
                found.append({
                    "id": f"installed-{folder.name}", "name": folder.name,
                    "minecraft_version": inherits or folder.name,
                    "loader_name": loader, "loader_version": "",
                    "installed_version": folder.name, "directory": str(Path(minecraft_dir or MC_DIR)),
                    "external": True,
                })
        except (OSError, json.JSONDecodeError, TypeError):
            continue
    return found


def get_build_base_version(build):
    """Return the parent Minecraft release for a build, never its own loader ID."""
    installed_id = str(build.get("installed_version") or "").strip()
    base = str(build.get("minecraft_version") or "").strip()
    if base and base != installed_id:
        return base


    directory = Path(build.get("directory") or MC_DIR)
    if installed_id:
        metadata = directory / "versions" / installed_id / f"{installed_id}.json"
        try:
            data = json.loads(metadata.read_text(encoding="utf-8"))
            parent = str(data.get("inheritsFrom") or "").strip()
            if parent and parent != installed_id:
                return parent
        except (OSError, json.JSONDecodeError, TypeError):
            pass
    return ""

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


_JAVA_VERSION_RE = re.compile(r"(?:version\s+)?[\"']?(\d+)(?:\.(\d+))?", re.IGNORECASE)


def required_java_major(minecraft_version: str) -> int:
    """Return the standard Java major version required by a Minecraft release."""
    match = re.match(r"^\s*(\d+)\.(\d+)(?:\.(\d+))?", str(minecraft_version or ""))
    if not match:

        return 21
    major, minor, patch = (int(match.group(1)), int(match.group(2)), int(match.group(3) or 0))
    if major > 1:
        return 21
    if minor <= 16:
        return 8
    if minor == 17:
        return 16
    if 18 <= minor < 20:
        return 17
    if minor == 20 and patch < 5:
        return 17
    return 21


def _normalize_java_executable(value):
    """Resolve a Java path or Java home directory to java.exe (Windows)."""
    if not value:
        return ""
    try:
        path = Path(os.path.expandvars(str(value).strip().strip('"'))).expanduser()
        if path.is_dir():
            candidates = [path / "bin" / "java.exe", path / "bin" / "javaw.exe",
                          path / "java.exe", path / "javaw.exe"]
            return str(next((p.resolve() for p in candidates if p.is_file()), ""))
        if path.name.lower() == "javaw.exe":
            sibling = path.with_name("java.exe")
            if sibling.is_file():
                return str(sibling.resolve())
        if path.is_file() and path.name.lower() in ("java.exe", "javaw.exe", "java"):
            return str(path.resolve())
    except (OSError, RuntimeError, ValueError):
        pass
    return ""


def _probe_java_major(java_executable):
    """Run java -version and return its major version, or None."""
    try:
        result = subprocess.run(
            [str(java_executable), "-version"],
            capture_output=True, text=True, timeout=8, check=False,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0,
        )
        output = (result.stdout or "") + "\n" + (result.stderr or "")
        match = _JAVA_VERSION_RE.search(output)
        if not match:
            return None
        first = int(match.group(1))
        second = int(match.group(2) or 0)
        return second if first == 1 and second else first
    except (OSError, subprocess.SubprocessError, ValueError):
        return None


def discover_java_installations():
    """Find and verify Java installations from environment, PATH, launcher-lib and common Windows locations."""
    raw_candidates = []
    for env_name in ("JAVA_HOME", "JDK_HOME", "JRE_HOME"):
        if os.environ.get(env_name):
            raw_candidates.append(os.environ[env_name])
    for command_name in ("java.exe", "javaw.exe", "java"):
        found = shutil.which(command_name)
        if found:
            raw_candidates.append(found)

    try:
        found_versions = minecraft_launcher_lib.java_utils.find_system_java_versions()
        for item in found_versions or []:
            if isinstance(item, dict):
                raw_candidates.append(item.get("path") or item.get("java_path") or item.get("executable"))
            else:
                raw_candidates.append(item)
    except Exception as exc:
        print(f"[Java] minecraft-launcher-lib detection failed: {exc}")

    if os.name == "nt":
        program_files = [os.environ.get("ProgramFiles"), os.environ.get("ProgramFiles(x86)"),
                         os.environ.get("LOCALAPPDATA")]
        for base in filter(None, program_files):
            base_path = Path(base)
            for relative in ("Java", "Eclipse Adoptium", "Microsoft", "Amazon Corretto", "BellSoft"):
                root = base_path / relative
                if root.is_dir():
                    try:
                        for candidate in root.glob("*/bin/java.exe"):
                            raw_candidates.append(candidate)
                    except OSError:
                        pass

        runtime_root = MC_DIR / "runtime"
        if runtime_root.is_dir():
            try:
                for candidate in runtime_root.glob("**/bin/java.exe"):
                    raw_candidates.append(candidate)
            except OSError:
                pass

    checked = {}
    for raw in raw_candidates:
        executable = _normalize_java_executable(raw)
        if not executable:
            continue
        key = os.path.normcase(os.path.abspath(executable))
        if key in checked:
            continue
        major = _probe_java_major(executable)
        if major:
            checked[key] = {"path": executable, "major": major}
    return sorted(checked.values(), key=lambda item: (item["major"], item["path"]))


def select_java_for_minecraft(minecraft_version, manual_path=""):
    """Select a verified Java executable compatible with the target Minecraft release."""
    required = required_java_major(minecraft_version)
    if manual_path:
        executable = _normalize_java_executable(manual_path)
        if not executable:
            raise RuntimeError(f"Указанный путь Java не найден или не является java.exe: {manual_path}")
        actual = _probe_java_major(executable)
        if actual is None:
            raise RuntimeError(f"Не удалось определить версию Java: {executable}")
        if actual != required:
            raise RuntimeError(
                f"Для Minecraft {minecraft_version} рекомендуется Java {required}, "
                f"но вручную выбрана Java {actual}. Укажите Java {required} или включите автоопределение."
            )
        return executable, actual, required

    installations = discover_java_installations()
    matching = [item for item in installations if item["major"] == required]
    if matching:


        return matching[0]["path"], matching[0]["major"], required

    available = ", ".join(f"Java {item['major']} ({item['path']})" for item in installations) or "не найдена"
    raise RuntimeError(
        f"Для Minecraft {minecraft_version} требуется Java {required}, но подходящая версия не найдена.\\n"
        f"Обнаружено: {available}\n"
        "Установите нужную Java или укажите её путь в настройках KeverLauncher."
    )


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

                try:
                    configured = Path(str(data.get("mc_path", ""))).expanduser().resolve()
                    if configured == LEGACY_MC_DIR.expanduser().resolve():
                        data["mc_path"] = str(MC_DIR)
                except (OSError, RuntimeError, ValueError):
                    pass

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


def load_builds():
    if BUILDS_FILE.is_file():
        try:
            data = json.loads(BUILDS_FILE.read_text(encoding="utf-8"))
            return [item for item in data if isinstance(item, dict)] if isinstance(data, list) else []
        except (OSError, json.JSONDecodeError) as exc:
            print(f"[Builds] Could not read profiles: {exc}")
    return []


def save_builds(builds):
    try:
        MC_DIR.mkdir(parents=True, exist_ok=True)
        BUILDS_FILE.write_text(json.dumps(builds, indent=4, ensure_ascii=False), encoding="utf-8")
    except OSError as exc:
        print(f"[Builds] Save error: {exc}")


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
        path = Path(path)
        self._pixmap = QPixmap(str(path)) if path.is_file() else QPixmap()
        if self._pixmap.isNull():
            print(f"[Backgrounds] Image could not be loaded: {path} (BG_DIR={BG_DIR})")
        else:
            print(f"[Backgrounds] Loaded: {path}")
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
        self.resize(600, 455)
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

        open_folder_btn = QPushButton("Открыть папку Minecraft")
        open_folder_btn.setObjectName("secondaryBtn")
        open_folder_btn.clicked.connect(self.open_mc_folder)
        layout.addWidget(open_folder_btn)
        folder_hint = QLabel("Игровые файлы будут храниться отдельно от стандартной .minecraft.")
        folder_hint.setWordWrap(True)
        layout.addWidget(folder_hint)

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

    def open_mc_folder(self):
        path = Path(self.path_edit.text()).expanduser()
        try:
            path.mkdir(parents=True, exist_ok=True)
            if sys.platform == "win32":
                os.startfile(str(path))
            elif sys.platform == "darwin":
                subprocess.Popen(["open", str(path)])
            else:
                subprocess.Popen(["xdg-open", str(path)])
        except Exception as exc:
            QMessageBox.warning(self, "Папка Minecraft", f"Не удалось открыть папку:\n{exc}")

    def browse_java_path(self):
        path, _ = QFileDialog.getOpenFileName(self, "Выберите java.exe", "", "Executable (*.exe)")
        if path:
            self.java_edit.setText(path)

    def auto_detect_java(self):
        try:
            installations = discover_java_installations()
            if installations:
                self.java_edit.setText("Автоматически")
                found = "\n".join(f"Java {item['major']}: {item['path']}" for item in installations)
                QMessageBox.information(
                    self, "Java найдена",
                    "Автоопределение включено. При запуске KeverLauncher выберет Java "
                    "по версии Minecraft и проверит её фактический запуск.\n\n" + found
                )
            else:
                self.java_edit.setText("Автоматически")
                QMessageBox.warning(
                    self, "Java не найдена",
                    "Не удалось обнаружить установленную Java. При запуске будет показана ошибка "
                    "с требуемой версией. Можно также указать java.exe вручную."
                )
        except Exception as exc:
            QMessageBox.critical(self, "Ошибка", f"Не удалось найти Java: {exc}")


class HomePage(QWidget):
    play_clicked = pyqtSignal()
    version_changed = pyqtSignal(str)

    def __init__(self, versions_list, last_version="", builds=None, parent=None):
        super().__init__(parent)
        self.setObjectName("homePage")
        self.versions_list = versions_list
        self.builds = list(builds or [])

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

        builds_by_base = {}
        ungrouped_builds = []
        for build in self.builds:
            base = get_build_base_version(build)
            if base:
                builds_by_base.setdefault(base, []).append(build)
            else:
                ungrouped_builds.append(build)
        ordered_base_versions = list(versions_list)
        for base in builds_by_base:
            if base not in ordered_base_versions:
                ordered_base_versions.append(base)
        for base_version in ordered_base_versions:
            for build in builds_by_base.get(base_version, []):
                build_label = f"◆ {build.get('name') or build.get('installed_version')} ({build.get('loader_name', 'Modded')})"
                self.version_combo.addItem(build_label, build)
            self.version_combo.addItem(base_version, None)


        for build in ungrouped_builds:
            build_label = f"◆ {build.get('name') or build.get('installed_version')} ({build.get('loader_name', 'Modded')})"
            self.version_combo.addItem(build_label, build)
        if last_version:
            for index in range(self.version_combo.count()):
                if self.version_combo.itemText(index) == last_version:
                    self.version_combo.setCurrentIndex(index)
                    break
        self.version_combo.setStyleSheet("""
            QComboBox { background-color: #2a2f3a; border: 1px solid #3a3f4b; border-radius: 4px; padding: 8px 12px; font-family: 'Unbounded'; font-weight: 700; font-size: 14px; color: #ffffff; }
            QComboBox::drop-down { border: none; }
        """)
        self.version_combo.currentIndexChanged.connect(self.on_version_changed)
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


        stacked.setCurrentWidget(self.overlay)
        self.update_background(self.current_base_version())

    def current_base_version(self):
        build = self.version_combo.currentData()
        if isinstance(build, dict):
            return str(build.get("minecraft_version") or build.get("installed_version") or "")
        return self.version_combo.currentText()

    def selected_build(self):
        build = self.version_combo.currentData()
        return build if isinstance(build, dict) else None

    def set_builds(self, builds):
        current_build = self.selected_build()
        current_build_id = current_build.get("id") if current_build else None
        current_base = self.current_base_version()
        self.builds = list(builds or [])
        builds_by_base = {}
        ungrouped_builds = []
        for build in self.builds:
            base = get_build_base_version(build)
            if base:
                builds_by_base.setdefault(base, []).append(build)
            else:
                ungrouped_builds.append(build)
        ordered_bases = list(self.versions_list)
        for base in builds_by_base:
            if base not in ordered_bases:
                ordered_bases.append(base)
        self.version_combo.blockSignals(True)
        self.version_combo.clear()
        for base in ordered_bases:
            for build in builds_by_base.get(base, []):
                label = f"◆ {build.get('name') or build.get('installed_version')} ({build.get('loader_name', 'Modded')})"
                self.version_combo.addItem(label, build)
            self.version_combo.addItem(base, None)
        for build in ungrouped_builds:
            label = f"◆ {build.get('name') or build.get('installed_version')} ({build.get('loader_name', 'Modded')})"
            self.version_combo.addItem(label, build)
        restored = False
        if current_build_id:
            for index in range(self.version_combo.count()):
                item = self.version_combo.itemData(index)
                if isinstance(item, dict) and item.get("id") == current_build_id:
                    self.version_combo.setCurrentIndex(index)
                    restored = True
                    break
        if not restored:
            for index in range(self.version_combo.count()):
                if self.version_combo.itemData(index) is None and self.version_combo.itemText(index) == current_base:
                    self.version_combo.setCurrentIndex(index)
                    break
        self.version_combo.blockSignals(False)
        self.update_background(self.current_base_version())

    def update_background(self, version: str):
        bg_path = get_background_path(version)
        self.bg_widget.set_pixmap(bg_path)

    def on_version_changed(self, index: int):
        version = self.current_base_version()
        self.update_background(version)
        self.version_changed.emit(version)

    def on_play_clicked(self):
        self.play_clicked.emit()


class BackgroundsDialog(QDialog):
    """Create a background group shared by multiple installed modded builds."""
    def __init__(self, builds, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Настройка фонов сборок")
        self.setMinimumSize(500, 560)
        self.builds = list(builds)
        self.selected_file = ""
        self.groups = load_background_groups()
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel("Фон назначается только сборкам. Выберите изображение и отметьте сборки, которые будут использовать его совместно."))
        self.file_label = QLabel("Файл не выбран")
        self.file_label.setWordWrap(True)
        layout.addWidget(self.file_label)
        choose = QPushButton("Выбрать изображение…")
        choose.clicked.connect(self.choose_image)
        layout.addWidget(choose)
        self.version_list = QListWidget()
        self.version_list.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        for build in self.builds:

            version_key = str(build.get("minecraft_version") or build.get("installed_version") or build.get("name") or "").strip()
            if not version_key:
                continue
            label = f"{build.get('name') or build.get('installed_version') or version_key}  •  Minecraft {version_key} • {build.get('loader_name', 'Modded')}"
            item = QListWidgetItem(label)
            item.setData(Qt.ItemDataRole.UserRole, version_key)
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            already_assigned = any(version_key in values for values in self.groups.values())
            item.setCheckState(Qt.CheckState.Checked if already_assigned else Qt.CheckState.Unchecked)
            self.version_list.addItem(item)
        layout.addWidget(self.version_list, 1)
        buttons = QHBoxLayout()
        save = QPushButton("Сохранить")
        cancel = QPushButton("Отмена")
        save.clicked.connect(self.accept)
        cancel.clicked.connect(self.reject)
        buttons.addWidget(save)
        buttons.addWidget(cancel)
        layout.addLayout(buttons)

    def choose_image(self):
        path, _ = QFileDialog.getOpenFileName(self, "Выберите фон", str(BG_DIR), "Изображения (*.png *.jpg *.jpeg *.webp)")
        if path:
            self.selected_file = path
            self.file_label.setText(path)

    def apply_assignments(self):
        selected = []
        for index in range(self.version_list.count()):
            item = self.version_list.item(index)
            if item.checkState() == Qt.CheckState.Checked:
                selected.append(item.data(Qt.ItemDataRole.UserRole))
        if not self.selected_file or not selected:
            return False


        for group_name in list(self.groups):
            self.groups[group_name] = [v for v in self.groups[group_name] if v not in selected]
            if not self.groups[group_name]:
                self.groups.pop(group_name)
                old_image = BG_DIR / f"{group_name}.png"
                if old_image.exists():
                    try:
                        old_image.unlink()
                    except OSError:
                        pass

        used = set(self.groups)
        suffix = 0
        while True:
            letter = chr(ord('a') + suffix) if suffix < 26 else f"a{suffix}"
            group_name = f"background_{letter}"
            if group_name not in used:
                break
            suffix += 1

        source = Path(self.selected_file)
        import shutil
        target = BG_DIR / f"{group_name}.png"
        if source.suffix.lower() == ".png":
            shutil.copy2(source, target)
        else:
            pixmap = QPixmap(str(source))
            if pixmap.isNull() or not pixmap.save(str(target), "PNG"):
                return False
        self.groups[group_name] = selected
        save_background_groups(self.groups)
        return True


class BuildCreateDialog(QDialog):
    LOADER_IDS = {"Forge": "forge", "Fabric": "fabric", "NeoForge": "neoforge"}

    def __init__(self, versions, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Создать сборку")
        self.resize(460, 300)
        self.setStyleSheet(dialog_stylesheet(getattr(parent, "settings", {}).get("theme", "Dark")))
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel("Название сборки:"))
        self.name_edit = QLineEdit()
        self.name_edit.setPlaceholderText("Например, Survival Modpack")
        layout.addWidget(self.name_edit)
        layout.addWidget(QLabel("Версия Minecraft:"))
        self.mc_combo = QComboBox()
        self.mc_combo.addItems(versions)
        layout.addWidget(self.mc_combo)
        layout.addWidget(QLabel("Загрузчик модов:"))
        self.loader_combo = QComboBox()
        self.loader_combo.addItems(["Vanilla", "Forge", "Fabric", "NeoForge"])
        layout.addWidget(self.loader_combo)
        layout.addWidget(QLabel("Версия загрузчика:"))
        self.loader_version_combo = QComboBox()
        layout.addWidget(self.loader_version_combo)
        self.loader_hint = QLabel("Для Vanilla загрузчик не требуется.")
        self.loader_hint.setWordWrap(True)
        layout.addWidget(self.loader_hint)
        self.loader_combo.currentTextChanged.connect(self.refresh_loader_versions)
        self.mc_combo.currentTextChanged.connect(self.refresh_loader_versions)
        self.refresh_loader_versions()
        buttons = QHBoxLayout()
        create_btn = QPushButton("Создать")
        create_btn.setObjectName("actionBtn")
        create_btn.clicked.connect(self.accept)
        cancel_btn = QPushButton("Отмена")
        cancel_btn.setObjectName("secondaryBtn")
        cancel_btn.clicked.connect(self.reject)
        buttons.addWidget(create_btn)
        buttons.addWidget(cancel_btn)
        layout.addLayout(buttons)

    def refresh_loader_versions(self):
        loader_name = self.loader_combo.currentText()
        mc_version = self.mc_combo.currentText()
        self.loader_version_combo.clear()
        if loader_name == "Vanilla":
            self.loader_version_combo.setEnabled(False)
            self.loader_hint.setText("Будет создана обычная версия Minecraft.")
            return
        self.loader_version_combo.setEnabled(True)
        try:
            loader = minecraft_launcher_lib.mod_loader.get_mod_loader(self.LOADER_IDS[loader_name])
            if not loader.is_minecraft_version_supported(mc_version):
                self.loader_hint.setText(f"{loader_name} не поддерживает Minecraft {mc_version}.")
                return
            try:
                versions = loader.get_loader_versions(mc_version, True)
            except TypeError:
                versions = loader.get_loader_versions(mc_version)
            self.loader_version_combo.addItems(versions)
            self.loader_hint.setText(f"Доступно стабильных версий: {len(versions)}.")
        except Exception as exc:
            self.loader_hint.setText(
                "Не удалось получить версии. Требуется minecraft-launcher-lib 8.0+.\n" + str(exc)
            )

    def get_profile(self):
        loader_name = self.loader_combo.currentText()
        return {
            "name": self.name_edit.text().strip(),
            "minecraft_version": self.mc_combo.currentText(),
            "loader_name": loader_name,
            "loader_id": self.LOADER_IDS.get(loader_name, "vanilla"),
            "loader_version": self.loader_version_combo.currentText(),
        }


class BuildsPage(QWidget):
    create_clicked = pyqtSignal()
    launch_clicked = pyqtSignal(dict)
    delete_clicked = pyqtSignal(dict)

    def __init__(self, builds=None, parent=None):
        super().__init__(parent)
        self.setObjectName("buildsPage")
        self.builds = builds if builds is not None else []
        layout = QVBoxLayout(self)
        layout.setContentsMargins(40, 40, 40, 40)
        layout.setSpacing(16)
        title = QLabel("Сборки")
        title.setStyleSheet("font-family: 'Unbounded'; font-weight: 900; font-size: 32px;")
        layout.addWidget(title)
        desc = QLabel("Создавайте отдельные установки Minecraft с Forge, Fabric и NeoForge.")
        desc.setWordWrap(True)
        layout.addWidget(desc)
        self.builds_list = QListWidget()
        self.builds_list.setMinimumHeight(260)
        layout.addWidget(self.builds_list, 1)
        buttons = QHBoxLayout()
        create_btn = QPushButton("+ Создать сборку")
        create_btn.setObjectName("actionBtn")
        create_btn.clicked.connect(self.create_clicked.emit)
        buttons.addWidget(create_btn)
        launch_btn = QPushButton("▶ Запустить")
        launch_btn.setObjectName("secondaryBtn")
        launch_btn.clicked.connect(self.launch_selected)
        buttons.addWidget(launch_btn)
        delete_btn = QPushButton("Удалить")
        delete_btn.setObjectName("secondaryBtn")
        delete_btn.clicked.connect(self.delete_selected)
        buttons.addWidget(delete_btn)
        layout.addLayout(buttons)
        self.refresh_list()

    def refresh_list(self):
        self.builds_list.clear()
        for build in self.builds:
            loader = build.get("loader_name", "Vanilla")
            detail = f"{build.get('name', 'Без названия')} • Minecraft {build.get('minecraft_version', '?')} • {loader}"
            if build.get("loader_version"):
                detail += f" {build['loader_version']}"
            item = QListWidgetItem(detail)

            background_key = str(build.get("minecraft_version") or build.get("installed_version") or "")
            background_path = get_background_path(background_key) if background_key else DEFAULT_BG
            if background_path.is_file():
                item.setIcon(QIcon(str(background_path)))
            item.setData(Qt.ItemDataRole.UserRole, build)
            self.builds_list.addItem(item)

    def selected_build(self):
        item = self.builds_list.currentItem()
        return item.data(Qt.ItemDataRole.UserRole) if item else None

    def launch_selected(self):
        build = self.selected_build()
        if build:
            self.launch_clicked.emit(build)

    def delete_selected(self):
        build = self.selected_build()
        if build:
            self.delete_clicked.emit(build)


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
    backgrounds_clicked = pyqtSignal()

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

        s4 = QPushButton("🖼  Настройка фонов")
        s4.setFixedHeight(50)
        s4.setObjectName("settingsBtn")
        s4.clicked.connect(self.backgrounds_clicked.emit)
        settings_group.addWidget(s4)

        layout.addLayout(settings_group)
        layout.addStretch()


class UpdateChecker(QThread):
    """Проверяет последний стабильный релиз GitHub в отдельном потоке."""
    update_available = pyqtSignal(str, str)
    check_failed = pyqtSignal(str)

    def run(self):
        import urllib.request
        import ssl

        try:
            request = urllib.request.Request(
                GITHUB_API_LATEST,
                headers={
                    "Accept": "application/vnd.github+json",
                    "User-Agent": "KeverLauncher",
                },
            )


            ssl_context = None
            try:
                import certifi
                ssl_context = ssl.create_default_context(cafile=certifi.where())
            except ImportError:
                ssl_context = ssl.create_default_context()

            try:
                response_context = urllib.request.urlopen(
                    request, timeout=12, context=ssl_context
                )
            except ssl.SSLCertVerificationError as ssl_error:


                if ssl_context is None:
                    raise
                try:
                    system_context = ssl.create_default_context()
                    response_context = urllib.request.urlopen(
                        request, timeout=12, context=system_context
                    )
                except ssl.SSLError:
                    raise ssl_error

            with response_context as response:
                release = json.loads(response.read().decode("utf-8"))

            latest_version = str(release.get("tag_name", "")).strip()
            release_url = str(release.get("html_url") or GITHUB_RELEASES_URL)
            if not latest_version:
                raise ValueError("GitHub не вернул номер последнего релиза.")

            def version_parts(value):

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
            message = str(exc)
            if isinstance(exc, ssl.SSLError) or "CERTIFICATE_VERIFY_FAILED" in message:
                message = (
                        "Не удалось проверить SSL-сертификат GitHub. "
                        "Проверьте дату и время Windows, обновите сертификаты "
                        "Windows/Python и проверьте HTTPS-фильтрацию антивируса "
                        "или прокси. Проверка сертификата не отключалась. Подробности: "
                        + message
                )
            self.check_failed.emit(message)


def _library_allowed_on_windows(library):
    """Evaluate the common Mojang library OS rules for this Windows launcher."""
    rules = library.get("rules")
    if not rules:
        return True
    allowed = False
    for rule in rules:
        if not isinstance(rule, dict):
            continue
        os_rule = rule.get("os") or {}
        name = os_rule.get("name")
        matches = not name or name == "windows"
        if matches and "arch" in os_rule:
            arch = str(os_rule.get("arch", "")).lower()
            matches = ("64" in arch) if arch else True
        if matches:
            allowed = rule.get("action") == "allow"
    return allowed


def _maven_library_path(library):
    """Return a Maven artifact path when downloads.artifact.path is absent."""
    name = str(library.get("name") or "")
    parts = name.split(":")
    if len(parts) < 3:
        return None
    group, artifact, version = parts[:3]
    classifier = parts[3] if len(parts) > 3 else ""
    filename = f"{artifact}-{version}" + (f"-{classifier}" if classifier else "") + ".jar"
    return Path(*group.split(".")) / artifact / version / filename


def build_version_classpath(minecraft_directory, version_id):
    """
    Build a complete Windows classpath from the selected version and its
    inheritsFrom chain. This is a fallback for launcher-lib builds that omit
    -cp while still returning a command containing Fabric/Forge mainClass.
    """
    root = Path(minecraft_directory)
    versions_root = root / "versions"
    current_id = str(version_id)
    visited = set()
    manifests = []
    while current_id and current_id not in visited:
        visited.add(current_id)
        manifest_path = versions_root / current_id / f"{current_id}.json"
        if not manifest_path.is_file():
            break
        try:
            data = json.loads(manifest_path.read_text(encoding="utf-8-sig"))
        except (OSError, json.JSONDecodeError) as exc:
            raise RuntimeError(f"Не удалось прочитать JSON версии {current_id}: {exc}")
        manifests.append((current_id, data))
        current_id = str(data.get("inheritsFrom") or "").strip()

    if not manifests:
        raise RuntimeError(f"Не найден JSON установленной версии: {version_id}")

    entries = []
    seen = set()
    libraries_root = root / "libraries"


    for _manifest_id, data in manifests:
        for library in data.get("libraries", []) or []:
            if not isinstance(library, dict) or not _library_allowed_on_windows(library):
                continue
            downloads = library.get("downloads") or {}
            artifact = downloads.get("artifact") or {}
            rel_path = artifact.get("path") or _maven_library_path(library)
            if not rel_path:
                continue
            candidate = (libraries_root / Path(str(rel_path).replace("/", os.sep))).resolve()
            try:
                candidate.relative_to(libraries_root.resolve())
            except ValueError:
                continue
            if candidate.is_file():
                value = str(candidate)
                if value not in seen:
                    seen.add(value)
                    entries.append(value)


    selected_data = manifests[0][1]
    selected_main = str(selected_data.get("mainClass") or "")
    selected_id = str(manifests[0][0]).lower()
    is_forge_family = (
            selected_main.startswith("cpw.mods.") or
            "forge" in selected_id or
            "neoforge" in selected_id
    )


    if not is_forge_family:
        base_data = manifests[-1][1]
        jar_id = str(base_data.get("jar") or manifests[-1][0])
        client_jar = versions_root / jar_id / f"{jar_id}.jar"
        if not client_jar.is_file():
            for manifest_id, _ in reversed(manifests):
                candidate = versions_root / manifest_id / f"{manifest_id}.jar"
                if candidate.is_file():
                    client_jar = candidate
                    break
        if client_jar.is_file():
            value = str(client_jar.resolve())
            if value not in seen:
                entries.append(value)

    if not entries:
        raise RuntimeError(
            f"Не удалось собрать classpath для {version_id}: "
            f"в {libraries_root} не найдены библиотеки загрузчика. "
            "Проверьте установку Forge/Fabric/NeoForge."
        )
    return ";".join(entries)


def ensure_modloader_classpath(command, minecraft_directory, version_id):
    """Validate and repair mod-loader classpaths, including existing -cp values."""
    versions_root = Path(minecraft_directory) / "versions"
    manifest_path = versions_root / str(version_id) / f"{version_id}.json"
    try:
        data = json.loads(manifest_path.read_text(encoding="utf-8-sig"))
    except (OSError, json.JSONDecodeError) as exc:
        raise RuntimeError(f"Не удалось прочитать JSON версии {version_id}: {exc}")

    main_class = str(data.get("mainClass") or "")
    known_modloader_mains = (
        "net.fabricmc.loader.impl.launch.knot.KnotClient",
        "cpw.mods.modlauncher.Launcher",
        "net.neoforged.fml.loading.targets.CommonLaunchHandler",
        "org.quiltmc.loader.impl.launch.knot.KnotClient",
    )
    is_modloader = bool(main_class) and (
            main_class in known_modloader_mains or
            main_class.startswith("cpw.mods.") or
            "forge" in main_class.lower() or
            "fabric" in main_class.lower() or
            "quilt" in main_class.lower()
    )
    if not is_modloader:
        return command

    command = list(command)
    flags = {"-cp", "-classpath", "--class-path"}
    cp_index = next((i for i, arg in enumerate(command) if str(arg) in flags), None)
    if cp_index is None:
        try:
            main_index = next(i for i, arg in enumerate(command) if str(arg) == main_class)
        except StopIteration:
            raise RuntimeError(
                f"Команда запуска не содержит mainClass {main_class}. "
                "Проверьте JSON модлоадера."
            )
        classpath = build_version_classpath(minecraft_directory, version_id)
        return command[:main_index] + ["-cp", classpath] + command[main_index:]

    if cp_index + 1 >= len(command):
        raise RuntimeError("В команде запуска найден -cp, но значение classpath отсутствует.")


    generated = build_version_classpath(minecraft_directory, version_id)
    existing_parts = str(command[cp_index + 1]).split(os.pathsep)
    generated_parts = generated.split(os.pathsep)


    is_forge_family = (
            main_class.startswith("cpw.mods.") or
            "forge" in str(version_id).lower() or
            "neoforge" in str(version_id).lower()
    )
    excluded_client_jars = set()
    if is_forge_family:
        current_id = str(version_id)
        visited = set()
        while current_id and current_id not in visited:
            visited.add(current_id)
            current_manifest = versions_root / current_id / f"{current_id}.json"
            if not current_manifest.is_file():
                break
            try:
                current_data = json.loads(current_manifest.read_text(encoding="utf-8-sig"))
            except (OSError, json.JSONDecodeError):
                break
            parent_id = str(current_data.get("inheritsFrom") or "").strip()
            if not parent_id:
                jar_id = str(current_data.get("jar") or current_id)
                excluded_client_jars.add(os.path.normcase(os.path.normpath(
                    str((versions_root / jar_id / f"{jar_id}.jar").resolve())
                )))
                break
            current_id = parent_id

    merged = []
    seen = set()
    for item in existing_parts + generated_parts:
        item = item.strip().strip('"')
        if not item:
            continue
        normalized = os.path.normcase(os.path.normpath(str(Path(item).resolve())))
        if normalized in excluded_client_jars:
            continue
        key = os.path.normcase(os.path.normpath(item))
        if key not in seen:
            seen.add(key)
            merged.append(item)
    command[cp_index + 1] = os.pathsep.join(merged)


    if main_class.endswith("KnotClient") and not any(
            "fabric-loader" in Path(item).as_posix().lower() for item in merged
    ):
        raise RuntimeError(
            f"В JSON версии {version_id} не найден JAR fabric-loader в classpath. "
            "Проверьте libraries в JSON и наличие net/fabricmc/fabric-loader/*.jar."
        )
    return command


class MainWindow(QWidget):
    def __init__(self, versions):
        super().__init__()
        self.versions = versions

        self.settings = load_settings()
        self.accounts_data = load_accounts()
        self.builds = load_builds()
        self._launch_build = None
        self._minecraft_process = None
        self._minecraft_log_path = None
        self._launch_progress_dialog = None
        self._launch_progress_label = None
        self._launch_progress_bar = None
        self._launch_monitor = QTimer(self)
        self._launch_monitor.setInterval(1500)
        self._launch_monitor.timeout.connect(self._check_minecraft_process)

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
        self.home_page = HomePage(versions, self.current_version, self.builds + find_installed_modded_versions())
        self.builds_page = BuildsPage(self.builds + find_installed_modded_versions())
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
        self.settings_page.backgrounds_clicked.connect(self._on_backgrounds)
        self.accounts_page.microsoft_clicked.connect(self._on_microsoft)
        self.accounts_page.account_selected.connect(self._on_account_selected)
        self.builds_page.create_clicked.connect(self._on_create_build)
        self.builds_page.launch_clicked.connect(self._on_build_launch)
        self.builds_page.delete_clicked.connect(self._on_delete_build)

        self.setWindowTitle("KeverLauncher")
        self.resize(1270, 720)
        app_icon = get_app_icon()
        if not app_icon.isNull():
            self.setWindowIcon(app_icon)

        self._set_active_button(self.btn_home)
        self.show()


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


        if hasattr(self, "app_logo"):
            self.app_logo.setStyleSheet(
                f"font-family: 'Unbounded'; font-weight: 900; font-size: 22px; "
                f"color: {t['title_color']}; padding: 10px 0;"
            )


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

    def _on_backgrounds(self):

        background_builds = self.builds + find_installed_modded_versions()

        unique = {}
        for build in background_builds:
            key = str(build.get("minecraft_version") or build.get("installed_version") or "").strip()
            if key and key not in unique:
                unique[key] = build
        dialog = BackgroundsDialog(list(unique.values()), self)
        if dialog.exec():
            if not dialog.apply_assignments():
                QMessageBox.warning(self, "Фоны", "Выберите изображение и отметьте хотя бы одну сборку.")
                return
            self.home_page.update_background(self.current_version)
            QMessageBox.information(
                self, "Фоны",
                "Фон назначен выбранным сборкам. Общие группы записаны в backgrounds/backgrounds.py."
            )

    def _on_create_build(self):
        dialog = BuildCreateDialog(self.versions, self)
        if not dialog.exec():
            return
        profile = dialog.get_profile()
        if not profile["name"]:
            QMessageBox.warning(self, "Сборка", "Введите название сборки.")
            return
        if profile["loader_id"] != "vanilla" and not profile["loader_version"]:
            QMessageBox.warning(self, "Сборка", "Для этой версии игры нет доступной версии загрузчика.")
            return

        build_id = str(uuid_mod.uuid4())
        build_dir = MC_DIR / "keverlauncher_builds" / build_id
        build_dir.mkdir(parents=True, exist_ok=True)
        progress_dialog = QDialog(self)
        progress_dialog.setWindowTitle("Создание сборки")
        progress_dialog.setMinimumWidth(430)
        progress_layout = QVBoxLayout(progress_dialog)
        status_label = QLabel("Подготовка...")
        status_label.setWordWrap(True)
        progress_layout.addWidget(status_label)
        progress_bar = QProgressBar()
        progress_bar.setRange(0, 100)
        progress_layout.addWidget(progress_bar)
        progress_dialog.setModal(True)
        progress_dialog.show()
        QApplication.processEvents()

        state = {"current": 0.0, "maximum": 0.0}
        def set_status(value):
            status_label.setText(str(value))
            QApplication.processEvents()
        def set_max(value):
            try:
                state["maximum"] = max(0.0, float(value))
                state["current"] = 0.0
            except (TypeError, ValueError):
                state["maximum"] = 0.0
            QApplication.processEvents()
        def set_progress(value):
            try:
                state["current"] = max(0.0, float(value))
                if state["maximum"]:
                    progress_bar.setValue(max(0, min(100, round(state["current"] / state["maximum"] * 100))))
            except (TypeError, ValueError):
                pass
            QApplication.processEvents()
        callback = {"setStatus": set_status, "setProgress": set_progress, "setMax": set_max}

        try:
            if profile["loader_id"] == "vanilla":
                minecraft_launcher_lib.install.install_minecraft_version(
                    profile["minecraft_version"], str(build_dir), callback=callback
                )
                installed_id = profile["minecraft_version"]
            else:
                loader = minecraft_launcher_lib.mod_loader.get_mod_loader(profile["loader_id"])
                set_status(f"Установка {profile['loader_name']}...")
                installed_id = loader.install(
                    profile["minecraft_version"], str(build_dir),
                    loader_version=profile["loader_version"], callback=callback
                )
            version_json = build_dir / "versions" / installed_id / f"{installed_id}.json"
            if not version_json.is_file():
                raise RuntimeError(f"Файл установленной версии не найден: {version_json}")
            profile.update({
                "id": build_id,
                "installed_version": installed_id,
                "directory": str(build_dir),
                "created_at": int(time.time()),
            })
            self.builds.append(profile)
            save_builds(self.builds)
            self.builds_page.builds = self.builds + find_installed_modded_versions()
            self.builds_page.refresh_list()
            self.home_page.set_builds(self.builds + find_installed_modded_versions())
            progress_dialog.close()
            QMessageBox.information(self, "Сборка создана", f"«{profile['name']}» готова к запуску.")
        except Exception as exc:
            progress_dialog.close()
            traceback.print_exc()
            QMessageBox.critical(
                self, "Ошибка создания сборки",
                f"Не удалось установить сборку.\n\n{exc}\n\n"
                "Проверьте интернет и обновите minecraft-launcher-lib до версии 8.0+."
            )

    def _on_build_launch(self, build):
        build_dir = Path(build.get("directory", ""))
        if not build_dir.is_dir() or not build.get("installed_version"):
            QMessageBox.warning(self, "Сборка", "Папка сборки не найдена. Создайте её заново.")
            return
        self._launch_build = build
        self._on_play()

    def _on_delete_build(self, build):
        if build.get("external"):
            QMessageBox.information(self, "Установленная сборка", "Эта сборка найдена в папке .minecraft/versions. Удалите её через файловый менеджер или официальный лаунчер, чтобы не удалить данные случайно.")
            return
        answer = QMessageBox.question(
            self, "Удалить сборку",
            f"Удалить профиль «{build.get('name', 'Без названия')}» и его файлы?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
            )
        if answer != QMessageBox.StandardButton.Yes:
            return
        import shutil
        try:
            root = (MC_DIR / "keverlauncher_builds").resolve()
            target = Path(build.get("directory", "")).resolve()
            if target != root and root in target.parents and target.exists():
                shutil.rmtree(target)
            self.builds = [item for item in self.builds if item.get("id") != build.get("id")]
            self.builds_page.builds = self.builds + find_installed_modded_versions()
            self.builds_page.refresh_list()
            self.home_page.set_builds(self.builds + find_installed_modded_versions())
            save_builds(self.builds)
        except Exception as exc:
            QMessageBox.critical(self, "Ошибка удаления", str(exc))

    def _show_launch_progress(self):
        dialog = QDialog(self)
        dialog.setWindowTitle("Запуск Minecraft")
        dialog.setMinimumWidth(440)
        layout = QVBoxLayout(dialog)
        label = QLabel("Подготовка запуска...")
        label.setWordWrap(True)
        layout.addWidget(label)
        bar = QProgressBar()
        bar.setRange(0, 0)                                                          
        bar.setFormat("Запуск... Ожидание ответа Java")
        layout.addWidget(bar)
        dialog.setModal(False)
        dialog.show()
        self._launch_progress_dialog = dialog
        self._launch_progress_label = label
        self._launch_progress_bar = bar
        QApplication.processEvents()

    def _set_launch_progress(self, message):
        if self._launch_progress_dialog is not None:
            self._launch_progress_label.setText(message)
            QApplication.processEvents()

    def _close_launch_progress(self):
        dialog = self._launch_progress_dialog
        self._launch_progress_dialog = None
        self._launch_progress_label = None
        self._launch_progress_bar = None
        if dialog is not None:
            dialog.close()
            dialog.deleteLater()

    def _on_play(self):
        """Install the selected version if needed, then start Minecraft."""
        try:
            self._show_launch_progress()
            selected_build = self._launch_build or self.home_page.selected_build()
            minecraft_directory = str(
                Path(selected_build["directory"]).expanduser()
                if selected_build else Path(self.settings.get("mc_path") or MC_DIR).expanduser()
            )
            Path(minecraft_directory).mkdir(parents=True, exist_ok=True)

            version = str(
                selected_build.get("installed_version") if selected_build else self.current_version
            ).strip()
            if not version:
                raise RuntimeError("Сначала выберите версию Minecraft.")

            username = str(self.active_account.get("username", "Player")).strip()
            if not username:
                raise RuntimeError("У выбранного аккаунта отсутствует никнейм.")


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

            if selected_build:
                installed_version_dir = Path(minecraft_directory) / "versions" / version
                version_json = installed_version_dir / f"{version}.json"
                if not version_json.is_file():
                    raise RuntimeError(f"Файлы сборки не найдены: {version_json}")
            else:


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


                installed_version_dir = Path(minecraft_directory) / "versions" / version
                version_json = installed_version_dir / f"{version}.json"
                if not version_json.is_file():
                    raise RuntimeError(
                        f"Установка Minecraft {version} не завершилась: "
                        f"не найден файл {version_json}. Проверьте интернет и путь к папке игры."
                    )


            base_version = get_build_base_version(selected_build) if selected_build else version
            if not base_version:
                base_version = version
            manual_java = "" if self.settings.get("auto_java", True) else str(self.settings.get("java_path", "")).strip()
            java_path, java_major, required_java = select_java_for_minecraft(base_version, manual_java)
            print(f"[Java] Selected Java {java_major} for Minecraft {base_version} (required {required_java}): {java_path}")

            ram = normalize_ram_gb(self.settings.get("ram", 4))
            options = {
                **account_options,
                "defaultExecutablePath": java_path,
                "jvmArguments": [f"-Xms{min(2, ram)}G", f"-Xmx{ram}G"],
                "launcherName": "KeverLauncher",
                "launcherVersion": LAUNCHER_VERSION,
            }


            options["executablePath"] = java_path

            self._set_launch_progress("Проверка аргументов Minecraft и загрузчика...")


            command_module = minecraft_launcher_lib.command
            original_get_arguments = command_module.get_arguments

            def safe_get_arguments(arguments, *args, **kwargs):
                if isinstance(arguments, list):


                    arguments = [
                        ({**entry, "value": []} if isinstance(entry, dict) and "value" not in entry else entry)
                        for entry in arguments
                    ]
                return original_get_arguments(arguments, *args, **kwargs)

            command_module.get_arguments = safe_get_arguments
            try:
                command = command_module.get_minecraft_command(
                    version, minecraft_directory, options
                )
            finally:
                command_module.get_arguments = original_get_arguments
            if not command:
                raise RuntimeError("Не удалось сформировать команду запуска Minecraft.")


            command = list(command)
            command[0] = java_path


            command = ensure_modloader_classpath(
                command, minecraft_directory, version
            )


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
                log_file.write(f"\n\n--- KeverLauncher: {version} ---\n")
                log_file.write(f"Java: {java_path}\n")
                log_file.write(f"Java major: {java_major} (required {required_java})\n")
                log_file.write(f"Minecraft base version: {base_version}\n")
                log_file.write(f"Working directory: {minecraft_directory}\n")
                log_file.write("Command: " + subprocess.list2cmdline([str(x) for x in command]) + "\n")
                log_file.flush()
                self._set_launch_progress("Запуск Java. Minecraft загружает библиотеки и моды...")
                process = subprocess.Popen(
                    command,
                    cwd=minecraft_directory,
                    stdout=log_file,
                    stderr=subprocess.STDOUT,
                    creationflags=creation_flags,
                )
            self._minecraft_process = process
            self._minecraft_log_path = log_path
            self._set_launch_progress(f"Процесс Java запущен (PID {process.pid}). Ожидание инициализации Minecraft...")
            QTimer.singleShot(10000, self._close_launch_progress)
            self._launch_monitor.start()
            if selected_build:
                self._launch_build = None
            self.settings["last_version"] = version
            save_settings(self.settings)
            print(f"[Play] Java process started for Minecraft {version}; PID={process.pid}; log={log_path}")

        except Exception as e:
            self._close_launch_progress()
            self._launch_build = None
            print(f"[Play] ERROR: {e}")
            traceback.print_exc()
            QMessageBox.critical(
                self, "Ошибка запуска",
                f"Не удалось запустить Minecraft.\n\n{e}\n\n"
                "Проверьте Java, версию игры и путь к папке Minecraft."
            )

    def _check_minecraft_process(self):
        """Detect a game process that exits immediately and show its log tail."""
        process = self._minecraft_process
        if process is None:
            self._launch_monitor.stop()
            return
        return_code = process.poll()
        if return_code is None:
            return

        self._launch_monitor.stop()
        self._minecraft_process = None
        self._close_launch_progress()
        if return_code == 0:
            print("[Play] Minecraft process closed normally.")
            return

        log_path = self._minecraft_log_path
        log_tail = "Лог запуска не найден."
        if log_path and Path(log_path).is_file():
            try:
                lines = Path(log_path).read_text(encoding="utf-8", errors="replace").splitlines()
                log_tail = "\n".join(lines[-35:]) or "Лог пуст."
            except OSError as exc:
                log_tail = f"Не удалось прочитать лог: {exc}"

        message = (
            f"Minecraft завершился с кодом {return_code}.\n\n"
            f"Последние строки лога ({log_path}):\n\n{log_tail}"
        )
        print("[Play] Minecraft exited with code", return_code)
        QMessageBox.critical(self, "Minecraft завершился с ошибкой", message)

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
    fallback = ["26.4.1", "26.4", "26.3", "26.2", "26.1.2", "26.1.1", "26.1", "1.21.11", "1.21.10", "1.21.9", "1.21.8", "1.21.7", "1.21.6", "1.21.5", "1.21.4", "1.21.3", "1.21.2", "1.21.1", "1.21", "1.20.6", "1.20.4", "1.20.2", "1.20.1", "1.19.4", "1.18.2", "1.17.1", "1.16.5", "1.15.2", "1.14.4", "1.13.2"]
    try:
        versions_data = minecraft_launcher_lib.utils.get_available_versions()
        release_versions = [v['id'] for v in versions_data if v.get('type') == 'release'][:10]
        return release_versions if release_versions else fallback
    except Exception:
        return fallback


def main():
    app = QApplication(sys.argv)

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
