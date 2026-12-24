# build_pi.py - Сборка VoiceControl Home через PyInstaller
import subprocess
import sys
import os
import shutil
import glob

print("=" * 50)
print("Сборка VoiceControl Home через PyInstaller")
print("=" * 50)

# Чистим старые артефакты
for d in ["build", "dist/VoiceControlHome", "VoiceControlHome.spec"]:
    if os.path.isdir(d):
        shutil.rmtree(d, ignore_errors=True)
    elif os.path.isfile(d):
        try:
            os.remove(d)
        except PermissionError:
            print(f"⚠️ Не удалось удалить {d} (занят процессом). Закрой программу и повтори.")
            sys.exit(1)

cmd = [
    sys.executable, "-m", "PyInstaller",
    "--noconfirm",
    "--clean",
    "--console",  # Консоль нужна для работы TTS (скрытим её программно)
    "--name", "VoiceControlHome",
    "--icon", "VCH.ico",
    # Собираем ВСЁ из тяжёлых пакетов (DLL, модели, данные)
    "--collect-all", "torch",
    "--collect-all", "vosk",
    "--collect-all", "customtkinter",
    "--collect-all", "deepface",
    "--collect-all", "tensorflow",
    "--collect-all", "tf_keras",
    "--collect-all", "cv2",
    "--collect-all", "sounddevice",
    "--collect-all", "pystray",
    "--collect-all", "duckduckgo_search",
    "--collect-all", "PIL",
    # Динамические импорты, которые PyInstaller не видит сам
    "--hidden-import", "plugins",
    "--hidden-import", "plugins.file_manager",
    "--hidden-import", "plugins.loader",
    "--hidden-import", "plugins.base_plugin",
    "--hidden-import", "vad",
    "--hidden-import", "managers",
    # Зависимости Silero TTS
    "--hidden-import", "omegaconf",
    "--hidden-import", "hydra",
    "--hidden-import", "hydra.core",
    "--hidden-import", "hydra.utils",
    "--hidden-import", "torchaudio",
    # Исключаем onnxruntime (он падает при анализе, а deepface без него работает через другие бэкенды)
    "--exclude-module", "onnxruntime",
    "--exclude-module", "onnxruntime.capi",
    # Метаданные пакетов (нужны для importlib.metadata / pkg_resources)
    "--copy-metadata", "gdown",
    "--copy-metadata", "deepface",

    "main.py",
]


print(f"Аргументов: {len(cmd)}")
print("Запускаю PyInstaller...")
print()

result = subprocess.run(cmd)

print()
print("=" * 50)
if result.returncode == 0:
    target = os.path.join("dist", "VoiceControlHome")
    exe_path = os.path.join(target, "VoiceControlHome.exe")
    if os.path.exists(exe_path):
        print("✅ Сборка завершена!")
        print(f"📁 Файл: {exe_path}")
        # Размер папки
        total = sum(os.path.getsize(os.path.join(r, f))
                    for r, _, fs in os.walk(target) for f in fs)
        print(f"📦 Размер папки: {total / (1024**3):.1f} ГБ")

        # === АВТОКОПИРОВАНИЕ ДАННЫХ В СБОРКУ ===
        print("\n📋 Копирую данные в сборку...")

        # Плагины → в _internal (loader ищет через sys._MEIPASS)
        if os.path.isdir("plugins"):
            dst = os.path.join(target, "_internal", "plugins")
            if os.path.isdir(dst):
                shutil.rmtree(dst)
            shutil.copytree("plugins", dst)
            print("  ✅ plugins → _internal/plugins")

        # Модель Vosk → рядом с exe (только чтение)
        if os.path.isdir("vosk-model-small-ru-0.22"):
            dst = os.path.join(target, "vosk-model-small-ru-0.22")
            if os.path.isdir(dst):
                shutil.rmtree(dst)
            shutil.copytree("vosk-model-small-ru-0.22", dst)
            print("  ✅ vosk-model-small-ru-0.22 → рядом с exe")

        # Иконка
        if os.path.isfile("VCH.ico"):
            shutil.copy2("VCH.ico", target)
            print("  ✅ VCH.ico → рядом с exe")

        # Кэш torch.hub (чтобы Silero не качался заново)
        hub_cache = os.path.join(os.environ.get("USERPROFILE", ""), ".cache", "torch", "hub")
        if os.path.isdir(hub_cache):
            dst = os.path.join(target, "_internal", ".cache", "torch", "hub")
            if os.path.isdir(dst):
                shutil.rmtree(dst)
            shutil.copytree(hub_cache, dst)
            print("  ✅ torch/hub кэш → _internal/.cache/torch/hub")

        # JSON-конфиги НЕ копируем — они теперь в %APPDATA% и создадутся автоматически
        print("\n  ℹ️  Настройки/память/кэш будут в %APPDATA%\\VoiceControlHome")

        print("\n🎉 Сборка готова к запуску!")
    else:
        print("⚠️ PyInstaller завершился, но exe не найден")
else:
    print(f"❌ Ошибка (код {result.returncode})")
print("=" * 50)
