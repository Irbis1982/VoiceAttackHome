"""Платформенный слой: пути данных, открытие файлов/URL, блокировка,
сон, системная тема, автозапуск. Windows / macOS / Linux.

Вся платформенная специфика приложения сходится сюда (и в per-OS ветки
плагинов), чтобы остальной код оставался переносимым.
"""

import os
import shutil
import subprocess
import sys
from pathlib import Path


def platform_name():
    if sys.platform.startswith("win"):
        return "windows"
    if sys.platform == "darwin":
        return "macos"
    return "linux"


def is_windows():
    return sys.platform.startswith("win")


def is_macos():
    return sys.platform == "darwin"


def is_linux():
    return sys.platform.startswith("linux")


def get_data_dir():
    """Папка пользовательских данных приложения (настройки, кэш, память)."""
    override = os.environ.get("VOICECONTROLHOME_DATA_DIR")
    if override:
        return Path(override).expanduser()
    if is_windows():
        base = Path(os.environ.get("APPDATA", str(Path.home() / "AppData" / "Roaming")))
    elif is_macos():
        base = Path.home() / "Library" / "Application Support"
    else:
        xdg = os.environ.get("XDG_DATA_HOME")
        base = Path(xdg).expanduser() if xdg else Path.home() / ".local" / "share"
    return base / "VoiceControlHome"


def open_external(target):
    """Открыть файл/папку/URL программой по умолчанию. True при успехе."""
    target = str(target)
    if is_windows():
        os.startfile(target)  # noqa: S606
        return True
    opener = "open" if is_macos() else "xdg-open"
    exe = shutil.which(opener)
    if not exe:
        raise RuntimeError(f"Не найдена команда {opener}")
    subprocess.Popen([exe, target], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return True


def lock_workstation():
    """Заблокировать экран. True при успехе."""
    if is_windows():
        import ctypes
        ctypes.windll.user32.LockWorkStation()
        return True
    if is_macos():
        subprocess.run(["pmset", "displaysleepnow"], check=False,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return True
    for cmd in (["loginctl", "lock-session"], ["xdg-screensaver", "lock"]):
        exe = shutil.which(cmd[0])
        if exe:
            subprocess.run([exe, *cmd[1:]], check=False,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            return True
    return False


def suspend_computer():
    """Перевести компьютер в сон. True при попытке запуска."""
    if is_windows():
        import ctypes
        ctypes.windll.powrprof.SetSuspendState(False, True, False)
        return True
    if is_macos():
        subprocess.run(["pmset", "sleepnow"], check=False,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return True
    exe = shutil.which("systemctl")
    if exe:
        subprocess.run([exe, "suspend"], check=False,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return True
    return False


def system_is_dark():
    """Тёмная ли системная тема (по возможности платформы, иначе True)."""
    try:
        if is_windows():
            import winreg
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                                r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize") as key:
                value, _ = winreg.QueryValueEx(key, "AppsUseLightTheme")
            return int(value) == 0
        if is_macos():
            out = subprocess.run(["defaults", "read", "-g", "AppleInterfaceStyle"],
                                 capture_output=True, text=True, timeout=5)
            return "Dark" in (out.stdout or "")
        exe = shutil.which("gsettings")
        if exe:
            out = subprocess.run([exe, "get", "org.gnome.desktop.interface", "color-scheme"],
                                 capture_output=True, text=True, timeout=5)
            value = (out.stdout or "").lower()
            if "prefer-dark" in value:
                return True
            if "prefer-light" in value:
                return False
            out = subprocess.run([exe, "get", "org.gnome.desktop.interface", "gtk-theme"],
                                 capture_output=True, text=True, timeout=5)
            return "dark" in (out.stdout or "").lower()
    except Exception:
        pass
    return True


def set_autostart(enabled, target, args="", working_dir=None):
    """Автозапуск при входе в систему. Возвращает (ok, сообщение)."""
    try:
        if is_windows():
            appdata = os.environ.get("APPDATA", "")
            startup_folder = os.path.join(
                appdata, r"Microsoft\Windows\Start Menu\Programs\Startup")
            link_path = os.path.join(startup_folder, "VoiceControlHome.lnk")
            if enabled:
                script = (
                    f'$ws = New-Object -ComObject WScript.Shell; '
                    f'$s = $ws.CreateShortcut("{link_path}"); '
                    f'$s.TargetPath = "{target}"; '
                    f'$s.Arguments = "{args}"; '
                    f'$s.WorkingDirectory = "{working_dir or ""}"; '
                    f'$s.Save()')
                subprocess.run(["powershell", "-Command", script], capture_output=True)
            elif os.path.exists(link_path):
                os.remove(link_path)
            return True, "Windows: ярлык в папке автозагрузки"
        if is_linux():
            autostart_dir = Path.home() / ".config" / "autostart"
            desktop = autostart_dir / "voicecontrolhome.desktop"
            if enabled:
                autostart_dir.mkdir(parents=True, exist_ok=True)
                exec_line = target if not args else f"{target} {args}"
                desktop.write_text(
                    "[Desktop Entry]\nType=Application\nName=VoiceControl Home\n"
                    f"Exec={exec_line}\nPath={working_dir or ''}\n"
                    "Terminal=false\nX-GNOME-Autostart-enabled=true\n",
                    encoding="utf-8")
            elif desktop.exists():
                desktop.unlink()
            return True, "Linux: ~/.config/autostart/voicecontrolhome.desktop"
        # macOS: LaunchAgent
        agents_dir = Path.home() / "Library" / "LaunchAgents"
        plist = agents_dir / "com.voicecontrolhome.app.plist"
        if enabled:
            agents_dir.mkdir(parents=True, exist_ok=True)
            program_args = [target] + ([args] if args else [])
            args_xml = "".join(f"    <string>{a}</string>\n" for a in program_args)
            plist.write_text(
                '<?xml version="1.0" encoding="UTF-8"?>\n'
                '<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" '
                '"http://www.apple.com/DTDs/PropertyList-1.0.dtd">\n'
                '<plist version="1.0"><dict>\n'
                "  <key>Label</key><string>com.voicecontrolhome.app</string>\n"
                "  <key>ProgramArguments</key><array>\n" + args_xml + "  </array>\n"
                f"  <key>WorkingDirectory</key><string>{working_dir or ''}</string>\n"
                "  <key>RunAtLoad</key><true/>\n"
                "</dict></plist>\n",
                encoding="utf-8")
        elif plist.exists():
            plist.unlink()
        return True, "macOS: LaunchAgent com.voicecontrolhome.app"
    except Exception as e:
        return False, str(e)
