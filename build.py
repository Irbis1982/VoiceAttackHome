# build.py - Сборка VoiceControl Home через Nuitka
import subprocess
import sys
import os

print("=" * 50)
print("Компиляция VoiceControl Home через Nuitka")
print("=" * 50)

# Сначала установим zstandard для сжатия
print("⏳ Устанавливаю zstandard для сжатия...")
subprocess.run([sys.executable, "-m", "pip", "install", "zstandard", "-q"])

cmd = [
    sys.executable, "-m", "nuitka",
    "--standalone",
    # "--onefile",
    "--windows-console-mode=force",
    "--windows-icon-from-ico=VCH.ico",
    "--enable-plugin=tk-inter",  # НОВОЕ: для tkinter
    "--module-parameter=torch-disable-jit=no",
    "--include-package=plugins",
    "--include-package=vosk",
    "--include-package=customtkinter",
    "--include-package=deepface",
    "--include-package=tensorflow",
    "--include-package=tf_keras",
    "--include-package=cv2",
    "--include-package=sounddevice",
    "--include-package=pyautogui",
    "--include-package=pyperclip",
    "--include-package=pygetwindow",
    "--include-package=pystray",
    "--include-package=PIL",
    "--include-package=requests",
    "--include-package=duckduckgo_search",
    "--include-package=torch",
    "--include-package-data=plugins",
    "--include-package-data=memory",
    "--include-package-data=cache",
    # УБРАНО: vosk-model-small-ru-0.22 (это не пакет Python)
    "--follow-import-to=plugins",
    "--follow-import-to=vosk",
    "--follow-import-to=customtkinter",
    "--follow-import-to=deepface",
    "--follow-import-to=tensorflow",
    "--follow-import-to=tf_keras",
    "--follow-import-to=cv2",
    "--follow-import-to=sounddevice",
    "--follow-import-to=pyautogui",
    "--follow-import-to=pyperclip",
    "--follow-import-to=pygetwindow",
    "--follow-import-to=pystray",
    "--follow-import-to=PIL",
    "--follow-import-to=requests",
    "--follow-import-to=duckduckgo_search",
    "--follow-import-to=torch",
    "--output-dir=dist",
    "main.py",
]

print(f"Команда: {' '.join(cmd[:5])} ...")
print(f"Всего аргументов: {len(cmd)}")
print()

result = subprocess.run(cmd)

print()
print("=" * 50)
if result.returncode == 0:
    print("✅ Компиляция завершена!")
    print("📁 Файл: dist\\main.exe")
    print()
    print("⚠️ ВАЖНО: скопируй папку vosk-model-small-ru-0.22 рядом с main.exe!")
    print("   dist\\vosk-model-small-ru-0.22\\")
else:
    print(f"❌ Ошибка компиляции (код {result.returncode})")
print("=" * 50)
