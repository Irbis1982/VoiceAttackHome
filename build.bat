@echo off
chcp 65001 >nul
echo ============================================
echo Компиляция VoiceControl Home через Nuitka
echo ============================================

py -m nuitka ^
    --standalone ^
    --onefile ^
    --console=no ^
    --windows-icon-from-ico=VCH.ico ^
    --include-package=plugins ^
    --include-package=vosk ^
    --include-package=customtkinter ^
    --include-package=deepface ^
    --include-package=tensorflow ^
    --include-package=tf_keras ^
    --include-package=cv2 ^
    --include-package=sounddevice ^
    --include-package=pyautogui ^
    --include-package=pyperclip ^
    --include-package=pygetwindow ^
    --include-package=pystray ^
    --include-package=PIL ^
    --include-package=requests ^
    --include-package=duckduckgo_search ^
    --include-package=torch ^
    --include-package-data=plugins/file_manager ^
    --include-package-data=memory ^
    --include-package-data=cache ^
    --include-package-data=vosk-model-small-ru-0.22 ^
    --nofollow-imports ^
    --follow-import-to=plugins ^
    --follow-import-to=vosk ^
    --follow-import-to=customtkinter ^
    --follow-import-to=deepface ^
    --follow-import-to=tensorflow ^
    --follow-import-to=tf_keras ^
    --follow-import-to=cv2 ^
    --follow-import-to=sounddevice ^
    --follow-import-to=pyautogui ^
    --follow-import-to=pyperclip ^
    --follow-import-to=pygetwindow ^
    --follow-import-to=pystray ^
    --follow-import-to=PIL ^
    --follow-import-to=requests ^
    --follow-import-to=duckduckgo_search ^
    --follow-import-to=torch ^
    --output-dir=dist ^
    main.py

echo ============================================
echo Компиляция завершена!
echo Файл: dist\main.exe
echo ============================================
pause