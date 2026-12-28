# managers.py - Менеджеры переменных, событий, окон и биометрии
import os
import sys
import json
import time
import tempfile
import threading
import subprocess
import pickle
import random
import re
import numpy as np
import sounddevice as sd
import customtkinter as ctk
import pyautogui
import pygetwindow as gw
from pathlib import Path

# ============================================================
# ПУТЬ К ДАННЫМ ПОЛЬЗОВАТЕЛЯ (запись) — платформонезависимый, из app_paths
# ============================================================
from app_paths import DATA_DIR as _DATA_DIR


def _data_path(filename: str) -> str:
    """Возвращает абсолютный путь к файлу в папке данных пользователя."""
    return str(_DATA_DIR / filename)


def _temp_path(suffix: str = ".jpg") -> str:
    """Возвращает абсолютный путь к временному файлу в %TEMP%."""
    fd, path = tempfile.mkstemp(suffix=suffix, prefix="vch_")
    os.close(fd)
    return path


def _safe_imwrite(path: str, frame) -> bool:
    """Сохраняет кадр в файл. Обходит баг cv2.imwrite с кириллицей/пробелами."""
    try:
        import cv2
        success = cv2.imwrite(path, frame)
        if success and os.path.exists(path) and os.path.getsize(path) > 0:
            return True
        # Fallback: imencode + ручная запись
        is_encoded, encoded = cv2.imencode('.jpg', frame)
        if is_encoded:
            with open(path, 'wb') as f:
                f.write(encoded.tobytes())
            return os.path.exists(path) and os.path.getsize(path) > 0
        return False
    except Exception as e:
        print(f"❌ _safe_imwrite ошибка: {e}")
        return False


# ============================================================
# 1. МЕНЕДЖЕР ПЕРЕМЕННЫХ
# ============================================================
class VariableManager:
    """Управление переменными с сохранением между сессиями."""

    def __init__(self, variables_file=None):
        self.variables_file = variables_file or _data_path("variables.json")
        self.variables = {}
        self.load_variables()

    def load_variables(self):
        if os.path.exists(self.variables_file):
            try:
                with open(self.variables_file, "r", encoding="utf-8") as f:
                    self.variables = json.load(f)
            except Exception:
                self.variables = {}
        else:
            self.variables = {}

    def save_variables(self):
        try:
            with open(self.variables_file, "w", encoding="utf-8") as f:
                json.dump(self.variables, f, ensure_ascii=False, indent=4)
        except Exception as e:
            print(f"Ошибка сохранения переменных: {e}")

    def get(self, name, default=None):
        return self.variables.get(name, default)

    def set(self, name, value):
        self.variables[name] = value
        self.save_variables()

    def increment(self, name, amount=1):
        current = self.get(name, 0)
        try:
            new_value = float(current) + amount
            self.set(name, new_value)
            return new_value
        except Exception:
            return current

    def decrement(self, name, amount=1):
        return self.increment(name, -amount)

    def delete(self, name):
        if name in self.variables:
            del self.variables[name]
            self.save_variables()

    def clear_all(self):
        self.variables = {}
        self.save_variables()


# ============================================================
# 2. МЕНЕДЖЕР ОКОН
# ============================================================
class WindowManager:
    """Управление окнами и проверка условий."""

    @staticmethod
    def find_window(title_part):
        try:
            windows = gw.getWindowsWithTitle(title_part)
            return windows[0] if windows else None
        except Exception:
            return None

    @staticmethod
    def get_active_window_title():
        try:
            active = gw.getActiveWindow()
            return active.title if active else ""
        except Exception:
            return ""

    @staticmethod
    def focus_window(title_part):
        win = WindowManager.find_window(title_part)
        if win:
            try:
                if win.isMinimized:
                    win.restore()
                win.activate()
                return True
            except Exception:
                return False
        return False

    @staticmethod
    def close_window(title_part):
        """Безопасное закрытие окна через Alt+F4."""
        win = WindowManager.find_window(title_part)
        if win:
            try:
                if win.isMinimized:
                    win.restore()
                win.activate()
                time.sleep(0.2)
                pyautogui.hotkey('alt', 'f4')
                return True
            except Exception as e:
                print(f"Ошибка закрытия окна: {e}")
                return False
        return False

    @staticmethod
    def kill_process(process_name, force=True):
        """Завершает процесс по имени."""
        try:
            if not process_name.lower().endswith('.exe'):
                process_name += '.exe'
            cmd = ['taskkill']
            if force:
                cmd.append('/F')
            cmd.extend(['/IM', process_name])
            result = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                encoding='cp866',
                errors='replace'
            )
            return result.returncode == 0
        except Exception as e:
            print(f"Ошибка завершения процесса: {e}")
            return False

    @staticmethod
    def minimize_window(title_part):
        win = WindowManager.find_window(title_part)
        if win:
            try:
                win.minimize()
                return True
            except Exception:
                return False
        return False

    @staticmethod
    def maximize_window(title_part):
        win = WindowManager.find_window(title_part)
        if win:
            try:
                win.maximize()
                return True
            except Exception:
                return False
        return False

    @staticmethod
    def move_window(title_part, x, y):
        win = WindowManager.find_window(title_part)
        if win:
            try:
                win.moveTo(x, y)
                return True
            except Exception:
                return False
        return False

    @staticmethod
    def resize_window(title_part, width, height):
        win = WindowManager.find_window(title_part)
        if win:
            try:
                win.resizeTo(width, height)
                return True
            except Exception:
                return False
        return False

    @staticmethod
    def check_condition(condition, var_manager=None):
        cond_type = condition.get("type")
        if cond_type == "window_active":
            title_part = condition.get("title", "")
            active_title = WindowManager.get_active_window_title().lower()
            return title_part.lower() in active_title
        elif cond_type == "window_exists":
            title_part = condition.get("title", "")
            return WindowManager.find_window(title_part) is not None
        elif cond_type == "variable_equals":
            if var_manager:
                var_name = condition.get("variable", "")
                expected_value = condition.get("value", "")
                actual_value = var_manager.get(var_name)
                return str(actual_value) == str(expected_value)
        elif cond_type == "variable_greater":
            if var_manager:
                var_name = condition.get("variable", "")
                threshold = float(condition.get("value", 0))
                actual_value = var_manager.get(var_name, 0)
                try:
                    return float(actual_value) > threshold
                except Exception:
                    return False
        elif cond_type == "variable_less":
            if var_manager:
                var_name = condition.get("variable", "")
                threshold = float(condition.get("value", 0))
                actual_value = var_manager.get(var_name, 0)
                try:
                    return float(actual_value) < threshold
                except Exception:
                    return False
        elif cond_type == "always":
            return True
        return True


# ============================================================
# 3. МЕНЕДЖЕР СОБЫТИЙ
# ============================================================
class EventManager(threading.Thread):
    """Мониторинг событий системы."""

    def __init__(self, event_callback):
        super().__init__()
        self.event_callback = event_callback
        self.running = False
        self.monitors = []
        self.daemon = True
        self.last_active_window = ""
        self.last_windows = []
        self.last_processes = []

    def add_monitor(self, monitor_config):
        self.monitors.append(monitor_config)

    def remove_monitor(self, monitor_type):
        self.monitors = [m for m in self.monitors if m.get("type") != monitor_type]

    def run(self):
        self.running = True
        while self.running:
            try:
                self.check_events()
                time.sleep(1)
            except Exception as e:
                print(f"Ошибка в EventManager: {e}")

    def check_events(self):
        for monitor in self.monitors:
            event_type = monitor.get("type")
            if event_type == "window_changed":
                self.check_window_changed(monitor)
            elif event_type == "window_opened":
                self.check_window_opened(monitor)
            elif event_type == "window_closed":
                self.check_window_closed(monitor)
            elif event_type == "process_started":
                self.check_process_started(monitor)
            elif event_type == "process_stopped":
                self.check_process_stopped(monitor)

    def check_window_changed(self, monitor):
        try:
            active = gw.getActiveWindow()
            current_title = active.title if active else ""
            if current_title != self.last_active_window:
                self.last_active_window = current_title
                self.event_callback("window_changed", {
                    "title": current_title,
                    "monitor": monitor
                })
        except Exception:
            pass

    def check_window_opened(self, monitor):
        try:
            target_title = monitor.get("title", "").lower()
            windows = gw.getWindowsWithTitle(target_title)
            current_windows = [w.title for w in windows]
            for win_title in current_windows:
                if win_title not in self.last_windows:
                    self.event_callback("window_opened", {
                        "title": win_title,
                        "monitor": monitor
                    })
            self.last_windows = current_windows
        except Exception:
            pass

    def check_window_closed(self, monitor):
        try:
            target_title = monitor.get("title", "").lower()
            windows = gw.getWindowsWithTitle(target_title)
            current_windows = [w.title for w in windows]
            for win_title in self.last_windows:
                if win_title not in current_windows:
                    self.event_callback("window_closed", {
                        "title": win_title,
                        "monitor": monitor
                    })
            self.last_windows = current_windows
        except Exception:
            pass

    def check_process_started(self, monitor):
        try:
            process_name = monitor.get("process", "").lower()
            result = subprocess.run(
                ["tasklist", "/FI", f"IMAGENAME eq {process_name}"],
                capture_output=True,
                text=True,
                encoding='cp866',
                errors='replace'
            )
            is_running = process_name in result.stdout.lower()
            if is_running and process_name not in self.last_processes:
                self.last_processes.append(process_name)
                self.event_callback("process_started", {
                    "process": process_name,
                    "monitor": monitor
                })
        except Exception as e:
            print(f"Ошибка проверки процесса: {e}")

    def check_process_stopped(self, monitor):
        try:
            process_name = monitor.get("process", "").lower()
            result = subprocess.run(
                ["tasklist", "/FI", f"IMAGENAME eq {process_name}"],
                capture_output=True,
                text=True,
                encoding='cp866',
                errors='replace'
            )
            is_running = process_name in result.stdout.lower()
            if not is_running and process_name in self.last_processes:
                self.last_processes.remove(process_name)
                self.event_callback("process_stopped", {
                    "process": process_name,
                    "monitor": monitor
                })
        except Exception as e:
            print(f"Ошибка проверки процесса: {e}")

    def stop(self):
        self.running = False


# ============================================================
# 4. МЕНЕДЖЕР РАСПОЗНАВАНИЯ ЛИЦА
# ============================================================
class FaceRecognitionManager:
    """Распознавание лица владельца компьютера с использованием DeepFace."""

    def __init__(self, owner_file=None, model_name="VGG-Face",
                 log_callback=None, app=None):
        self.owner_file = owner_file or _data_path("owner_face.dat")
        self.model_name = model_name
        self.owner_encodings = []
        self.owner_name = "Владелец"
        self.camera = None
        self.threshold = 0.60
        self.log = log_callback or (lambda msg, level="info": print(msg))
        self.app = app
        self.load_owner()

    def load_owner(self):
        if os.path.exists(self.owner_file):
            try:
                with open(self.owner_file, "rb") as f:
                    data = pickle.load(f)
                    self.owner_encodings = data.get("encodings", [])
                    self.owner_name = data.get("name", "Владелец")
            except Exception as e:
                print(f"Ошибка загрузки лица владельца: {e}")
                self.owner_encodings = []
        else:
            self.owner_encodings = []

    def save_owner(self, encodings, name="Владелец"):
        try:
            with open(self.owner_file, "wb") as f:
                pickle.dump({
                    "encodings": encodings,
                    "name": name
                }, f)
            self.owner_encodings = encodings
            self.owner_name = name
            return True
        except Exception as e:
            print(f"Ошибка сохранения лица владельца: {e}")
            return False

    def get_face_encoding(self, img_path):
        """Получает эмбеддинг лица из файла изображения."""
        # Проверка: файл должен существовать и иметь размер > 0
        if not os.path.exists(img_path):
            if self.log:
                self.log(f"❌ Файл не существует: {img_path}", "error")
            return None
        if os.path.getsize(img_path) == 0:
            if self.log:
                self.log(f"❌ Файл пустой: {img_path}", "error")
            return None

        try:
            from deepface import DeepFace
            representations = DeepFace.represent(
                img_path=img_path,
                model_name=self.model_name,
                enforce_detection=False
            )
            if len(representations) > 0:
                return np.array(representations[0]["embedding"])
            else:
                if self.log:
                    self.log("⚠️ DeepFace не нашёл лицо на изображении", "warning")
                return None
        except ImportError as e:
            if self.log:
                self.log(f"❌ DeepFace не установлен: {e}", "error")
            return None
        except Exception as e:
            if self.log:
                self.log(f"❌ Ошибка DeepFace: {type(e).__name__}: {e}", "error")
            return None

    def _euclidean_distance(self, a, b):
        """Вычисляет евклидово расстояние через Rust (быстрее NumPy).
        Безопасно: если Rust недоступен или упадёт — тихо fallback на NumPy.
        """
        try:
            import rust_bridge
            vec_a = np.asarray(a, dtype=np.float32).tolist()
            vec_b = np.asarray(b, dtype=np.float32).tolist()
            return rust_bridge.euclidean_distance(vec_a, vec_b)
        except Exception:
            return float(np.linalg.norm(np.asarray(a) - np.asarray(b)))

    def register_owner(self, name="Владелец", num_samples=5):
        """Регистрирует лицо владельца через камеру."""
        import cv2
        from PIL import Image, ImageTk, ImageDraw

        if not self.app:
            self.log("❌ Главное приложение не доступно для отображения камеры", "error")
            return False

        self.log("🎥 Открываю камеру...", "info")
        self.camera = cv2.VideoCapture(0)
        if not self.camera.isOpened():
            self.log("❌ Камера не открывается!", "error")
            return False

        self.log("✅ Камера открыта. Смотри в неё!", "success")
        encodings = []
        samples_taken = 0
        self._registration_cancelled = False

        # Создаём окно через главное приложение (потокобезопасно)
        cam_window = ctk.CTkToplevel(self.app)
        cam_window.title("Регистрация лица - СМОТРИ В КАМЕРУ")
        cam_window.geometry("700x550")
        cam_window.attributes('-topmost', True)

        info_label = ctk.CTkLabel(
            cam_window,
            text=f"Снимок: {samples_taken}/{num_samples} | ПРОБЕЛ = снять | Q = выход",
            font=("Arial", 12, "bold"),
            text_color="lime"
        )
        info_label.pack(side="bottom", fill="x", pady=10)

        video_label = ctk.CTkLabel(cam_window, text="")
        video_label.pack(expand=True, fill="both")

        def update_frame():
            """Обновляет кадр камеры (вызывается через after)."""
            nonlocal samples_taken
            if self._registration_cancelled or samples_taken >= num_samples:
                cam_window.destroy()
                return
            ret, frame = self.camera.read()
            if not ret:
                cam_window.destroy()
                return

            # Конвертируем BGR → RGB → PIL
            rgb_frame = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
            pil_image = Image.fromarray(rgb_frame)

            # Рисуем подсказку
            draw = ImageDraw.Draw(pil_image)
            draw.text((10, 10), f"Sample {samples_taken+1}/{num_samples}",
                      fill=(0, 255, 0))
            draw.text((10, 30), "Press SPACE to capture",
                      fill=(255, 255, 0))

            # Масштабируем
            pil_image = pil_image.resize((640, 480))

            # Конвертируем в формат для CTk
            tk_image = ImageTk.PhotoImage(pil_image)
            video_label.configure(image=tk_image, text="")
            video_label.image = tk_image  # Сохраняем ссылку

            # Продолжаем обновление
            cam_window.after(30, update_frame)

        def on_key(event):
            nonlocal samples_taken
            key = event.char.lower() if event.char else None
            if key == ' ':
                # Делаем снимок
                ret, frame = self.camera.read()
                if ret:
                    # Используем tempfile — всегда доступен для записи
                    temp_file = _temp_path(".jpg")
                    try:
                        if not _safe_imwrite(temp_file, frame):
                            self.log(f"❌ Не удалось сохранить снимок", "error")
                            return

                        self.log(f"📸 Обрабатываю снимок {samples_taken+1}...", "info")
                        encoding = self.get_face_encoding(temp_file)

                        if encoding is not None:
                            encodings.append(encoding)
                            samples_taken += 1
                            self.log(f"✅ Снимок {samples_taken}/{num_samples} принят", "success")
                            info_label.configure(
                                text=f"Снимок: {samples_taken}/{num_samples} | ПРОБЕЛ = снять | Q = выход",
                                text_color="lime"
                            )
                        else:
                            self.log("⚠️ Лицо не найдено. Попробуй ещё раз.", "warning")
                            info_label.configure(
                                text="Лицо не найдено! Попробуй ещё раз (ПРОБЕЛ)",
                                text_color="red"
                            )
                    finally:
                        # Удаляем временный файл
                        try:
                            if os.path.exists(temp_file):
                                os.remove(temp_file)
                        except Exception:
                            pass
            elif key == 'q':
                self._registration_cancelled = True
                self.log("⚠️ Регистрация отменена", "warning")
                cam_window.destroy()

        cam_window.bind('<Key>', on_key)
        cam_window.bind('<space>', lambda e: on_key(type('Event', (), {'char': ' '})()))
        cam_window.focus_force()

        # Запускаем обновление кадров
        cam_window.after(30, update_frame)

        # Ждём завершения регистрации (блокируем поток до закрытия окна)
        try:
            cam_window.grab_set()  # Модальное окно
            cam_window.wait_window()
        except Exception:
            pass

        # Освобождаем камеру
        if self.camera:
            self.camera.release()

        # Проверяем результат
        if self._registration_cancelled:
            return False
        if len(encodings) >= 3:
            self.save_owner(encodings, name)
            self.log(f"✅ Регистрация завершена! Сохранено {len(encodings)} образцов.", "success")
            return True
        else:
            self.log(f"❌ Мало образцов ({len(encodings)} из {num_samples}).", "error")
            return False

    def recognize_owner(self, timeout=10):
        """Распознаёт лицо владельца с подробным логированием расстояний."""
        import cv2

        if not self.owner_encodings:
            return False, 0.0

        self.camera = cv2.VideoCapture(0)
        if not self.camera.isOpened():
            return False, 0.0

        start_time = time.time()
        threshold = 0.60

        try:
            while time.time() - start_time < timeout:
                ret, frame = self.camera.read()
                if not ret:
                    continue

                # Используем tempfile для временного файла
                temp_file = _temp_path(".jpg")
                try:
                    if not _safe_imwrite(temp_file, frame):
                        continue

                    encoding = self.get_face_encoding(temp_file)

                    if encoding is not None:
                        best_distance = float('inf')
                        # Проверяем расстояние до каждого сохранённого эмбеддинга
                        for i, owner_encoding in enumerate(self.owner_encodings):
                            distance = self._euclidean_distance(encoding, owner_encoding)
                            best_distance = min(best_distance, distance)
                            # Логируем каждое расстояние (для отладки)
                            if self.log:
                                self.log(f"   Расстояние до образца {i+1}: {distance:.4f}", "info")

                        # Нелинейная формула уверенности (корень для мягкости)
                        if best_distance < threshold:
                            confidence = max(0, 1 - (best_distance / threshold)) ** 0.5
                            if self.log:
                                self.log(f"✅ Лицо распознано! Расстояние: {best_distance:.4f}, уверенность: {confidence:.1%}", "success")
                            return True, confidence
                        else:
                            if self.log:
                                self.log(f"⚠️ Минимальное расстояние {best_distance:.4f} >= порога {threshold}", "warning")
                finally:
                    # Удаляем временный файл
                    try:
                        if os.path.exists(temp_file):
                            os.remove(temp_file)
                    except Exception:
                        pass

                time.sleep(0.5)

            return False, 0.0
        finally:
            if self.camera:
                self.camera.release()

    def reset_owner(self):
        try:
            if os.path.exists(self.owner_file):
                os.remove(self.owner_file)
                self.owner_encodings = []
                self.owner_name = "Владелец"
                return True
            else:
                return True
        except Exception as e:
            print(f"Ошибка удаления данных лица: {e}")
            return False

    def is_owner_registered(self):
        return len(self.owner_encodings) > 0

    def is_deepface_available(self):
        try:
            from deepface import DeepFace
            return True
        except ImportError:
            return False


# ============================================================
# 5. МЕНЕДЖЕР ГОЛОСОВОЙ БИОМЕТРИИ
# ============================================================
class VoiceBiometricManager:
    """Верификация диктора на чистом numpy (MFCC-признаки)."""

    SAMPLE_RATE = 16000
    NUM_WORDS = {0: "ноль", 1: "один", 2: "два", 3: "три", 4: "четыре",
                 5: "пять", 6: "шесть", 7: "семь", 8: "восемь", 9: "девять"}

    def __init__(self, profile_file=None, threshold=0.75, log_callback=None):
        self.profile_file = profile_file or _data_path("owner_voice.dat")
        self.threshold = threshold
        self.log = log_callback or (lambda m, l="info": print(m))
        self.owner_embedding = None
        self.load_profile()

    @staticmethod
    def _pre_emphasis(signal, coeff=0.97):
        return np.append(signal[0], signal[1:] - coeff * signal[:-1])

    @staticmethod
    def _frame_signal(signal, frame_size, frame_stride):
        frame_length = int(frame_size * VoiceBiometricManager.SAMPLE_RATE)
        frame_step = int(frame_stride * VoiceBiometricManager.SAMPLE_RATE)
        signal_length = len(signal)
        num_frames = max(1, int(np.ceil((signal_length - frame_length) / frame_step)) + 1)
        pad_signal_length = num_frames * frame_step + frame_length
        z = np.zeros((pad_signal_length - signal_length))
        pad_signal = np.append(signal, z)
        indices = np.arange(0, frame_length).reshape(1, -1) + np.arange(0, num_frames * frame_step, frame_step).reshape(-1, 1)
        frames = pad_signal[indices.astype(np.int32)]
        return frames

    @staticmethod
    def _hamming_window(frame_size):
        n = np.arange(frame_size)
        return 0.54 - 0.46 * np.cos(2.0 * np.pi * n / (frame_size - 1))

    @staticmethod
    def _power_spectrum(frames, nfft=512):
        mag = np.abs(np.fft.rfft(frames, n=nfft))
        return (mag ** 2) / nfft

    @staticmethod
    def _mel_filterbank(nfilt=40, nfft=512):
        low_freq_mel = 0
        high_freq_mel = 2595 * np.log10(1 + (VoiceBiometricManager.SAMPLE_RATE / 2) / 700)
        mel_points = np.linspace(low_freq_mel, high_freq_mel, nfilt + 2)
        hz_points = 700 * (10 ** (mel_points / 2595) - 1)
        bin = np.floor((nfft + 1) * hz_points / VoiceBiometricManager.SAMPLE_RATE)
        fbank = np.zeros((nfilt, int(np.floor(nfft / 2 + 1))))
        for m in range(1, nfilt + 1):
            f_m_minus = int(bin[m - 1])
            f_m = int(bin[m])
            f_m_plus = int(bin[m + 1])
            for k in range(f_m_minus, f_m):
                fbank[m - 1, k] = (k - bin[m - 1]) / (bin[m] - bin[m - 1])
            for k in range(f_m, f_m_plus):
                fbank[m - 1, k] = (bin[m + 1] - k) / (bin[m + 1] - bin[m])
        return fbank

    @staticmethod
    def _extract_mfcc(signal, num_ceps=13, nfilt=40, nfft=512):
        signal = VoiceBiometricManager._pre_emphasis(signal)
        frames = VoiceBiometricManager._frame_signal(signal, 0.025, 0.01)
        window = VoiceBiometricManager._hamming_window(frames.shape[1])
        frames = frames * window
        pspec = VoiceBiometricManager._power_spectrum(frames, nfft)
        pspec = np.where(pspec == 0, np.finfo(float).eps, pspec)
        fbank = VoiceBiometricManager._mel_filterbank(nfilt, nfft)
        energy = np.sum(pspec, axis=1)
        energy = np.where(energy == 0, np.finfo(float).eps, energy)
        filter_banks = np.dot(pspec, fbank.T)
        filter_banks = np.where(filter_banks == 0, np.finfo(float).eps, filter_banks)
        filter_banks = 20 * np.log10(filter_banks)
        mfcc = np.zeros((filter_banks.shape[0], num_ceps))
        for i in range(num_ceps):
            mfcc[:, i] = np.sum(filter_banks * np.cos(np.pi * i * (np.arange(nfilt) + 0.5) / nfilt), axis=1)
        return mfcc

    def _embed(self, audio_f32):
        mfcc = self._extract_mfcc(audio_f32)
        embedding = np.mean(mfcc, axis=0)
        embedding = embedding / (np.linalg.norm(embedding) + 1e-9)
        return embedding

    def _record(self, seconds):
        frames = int(seconds * self.SAMPLE_RATE)
        last_error = None
        for _attempt in range(2):
            try:
                pcm = sd.rec(frames, samplerate=self.SAMPLE_RATE, channels=1, dtype='int16')
                sd.wait()
                pcm = pcm.flatten()
                return pcm.tobytes(), pcm.astype(np.float32) / 32768.0
            except Exception as e:
                last_error = e
                time.sleep(0.5)
        raise last_error

    def enroll(self, num_samples=5, seconds=4):
        self.log(f"🎤 Начинаю регистрацию голоса ({num_samples} образцов по {seconds} сек)", "info")
        embeddings = []
        for i in range(num_samples):
            self.log(f"🎤 Образец {i+1}/{num_samples}: говори что-нибудь {seconds} сек...", "info")
            _, audio = self._record(seconds)
            if np.max(np.abs(audio)) < 0.01:
                self.log("⚠️ Тишина, проверь микрофон", "warning")
                continue
            embeddings.append(self._embed(audio))
        if len(embeddings) < 3:
            self.log("❌ Мало образцов, регистрация отменена", "error")
            return False
        mean = np.mean(embeddings, axis=0)
        self.owner_embedding = mean / (np.linalg.norm(mean) + 1e-9)
        self._save()
        self.log(f"✅ Голосовой отпечаток сохранён ({len(embeddings)} образцов)", "success")
        return True

    def _save(self):
        try:
            with open(self.profile_file, "wb") as f:
                pickle.dump({
                    "embedding": self.owner_embedding,
                    "threshold": self.threshold
                }, f)
        except Exception as e:
            print(f"Ошибка сохранения голоса: {e}")

    def load_profile(self):
        if not os.path.exists(self.profile_file):
            return
        try:
            with open(self.profile_file, "rb") as f:
                data = pickle.load(f)
            self.owner_embedding = data["embedding"]
            self.threshold = data.get("threshold", self.threshold)
            self.log("✅ Голосовой отпечаток владельца загружен", "info")
        except Exception as e:
            self.log(f"❌ Ошибка загрузки отпечатка: {e}", "error")

    def reset(self):
        self.owner_embedding = None
        if os.path.exists(self.profile_file):
            os.remove(self.profile_file)
        return True

    def is_enrolled(self):
        return self.owner_embedding is not None

    @staticmethod
    def _cosine(a, b):
        """Вычисляет косинусное сходство через Rust (быстрее NumPy).
        Безопасно: если Rust недоступен или упадёт — тихо fallback на NumPy.
        """
        try:
            import rust_bridge
            vec_a = np.asarray(a, dtype=np.float32).tolist()
            vec_b = np.asarray(b, dtype=np.float32).tolist()
            return rust_bridge.cosine_similarity(vec_a, vec_b)
        except Exception:
            return float(np.dot(a, b) / (np.linalg.norm(a) * np.linalg.norm(b) + 1e-9))

    def verify(self, seconds=4):
        if self.owner_embedding is None:
            return False, 0.0
        try:
            _, audio = self._record(seconds)
        except Exception as e:
            self.log(f"❌ Не удалось записать голос для проверки: {e}", "error")
            return False, 0.0
        if len(audio) == 0 or np.max(np.abs(audio)) < 0.01:
            self.log("⚠️ Проверка голоса: тишина, микрофон молчит", "warning")
            return False, 0.0
        score = self._cosine(self._embed(audio), self.owner_embedding)
        return score >= self.threshold, score

    def verify_with_challenge(self, vosk_model, seconds=6, announce_callback=None):
        if self.owner_embedding is None:
            return False, {"reason": "not_enrolled"}
        digits = [random.randint(0, 9) for _ in range(3)]
        phrase = " ".join(self.NUM_WORDS[d] for d in digits)
        self.log(f"🔐 Скажи: «{phrase}»", "warning")
        if announce_callback is not None:
            try:
                announce_callback(phrase)
            except Exception as e:
                self.log(f"⚠️ Не удалось озвучить фразу challenge: {e}", "warning")
        try:
            pcm_bytes, audio = self._record(seconds)
        except Exception as e:
            return False, {"voice_ok": False, "score": 0.0, "phrase_ok": False,
                            "expected": phrase, "heard": "", "error": str(e)}
        score = self._cosine(self._embed(audio), self.owner_embedding)
        voice_ok = score >= self.threshold
        from vosk import KaldiRecognizer
        import json as _json
        rec = KaldiRecognizer(vosk_model, self.SAMPLE_RATE)
        rec.AcceptWaveform(pcm_bytes)
        heard = _json.loads(rec.FinalResult()).get("text", "")
        # Нормализация: цифры -> слова, пунктуация убирается, фраза должна
        # содержаться в услышанном как последовательность токенов
        heard_norm = re.sub(r"\d", lambda m: " " + self.NUM_WORDS[int(m.group(0))] + " ", heard.lower())
        heard_tokens = re.findall(r"[0-9a-zа-яё]+", heard_norm)
        phrase_tokens = phrase.split()
        phrase_ok = bool(phrase_tokens) and any(
            heard_tokens[i:i + len(phrase_tokens)] == phrase_tokens
            for i in range(len(heard_tokens) - len(phrase_tokens) + 1))
        return (voice_ok and phrase_ok), {
            "voice_ok": voice_ok, "score": round(score, 3),
            "phrase_ok": phrase_ok, "expected": phrase, "heard": heard
        }