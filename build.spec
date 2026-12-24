# build.spec - конфигурация сборки Nuitka для VoiceControl Pro
import os
from pathlib import Path

# Основные параметры
MODULE_NAME = "main"
OUTPUT_DIR = "dist"

# Команда сборки
cmd = [
    "python", "-m", "nuitka",
    
    # Входная точка
    "--module" if False else "--standalone",
    f"--output-dir={OUTPUT_DIR}",
    
    # Оптимизация
    "--optimize=3",                    # Максимальная оптимизация
    "--remove-output",                 # Удалить временные файлы
    
    # Плагины (КРИТИЧНО!)
    "--plugin-enable=torch",           # Поддержка PyTorch (Silero)
    "--plugin-enable=tensorflow",      # Поддержка TensorFlow (DeepFace)
    "--plugin-enable=pylint-warnings", # Предупреждения
    
    # Включение модулей
    "--include-package=rust_bridge",   # Наш Rust-модуль
    "--include-package=managers",      # Наши менеджеры
    "--include-package=vosk",          # Распознавание речи
    "--include-package=deepface",      # Распознавание лиц
    "--include-package=silero",        # TTS (если есть)
    
    # Исключения (уменьшаем размер)
    "--nofollow-import-to=test",
    "--nofollow-import-to=tests",
    "--nofollow-import-to=docs",
    
    # Windows-специфичные
    "--windows-console-mode=disable",  # Без консольного окна
    "--windows-icon-from-ico=icon.ico" if os.path.exists("icon.ico") else "",
    
    # Входной файл
    "main.py",
]

# Удаляем пустые строки
cmd = [c for c in cmd if c]

print("Команда сборки:")
print(" ".join(cmd))