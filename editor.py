# editor.py - Графический редактор команд и профилей
import customtkinter as ctk
from tkinter import messagebox, filedialog
import json
import os
import tkinter as tk

# --- ШАБЛОНЫ ГОТОВЫХ КОМАНД ---
COMMAND_TEMPLATES = {
    "📸 Скриншот": {
        "actions": [
            {"action": "key", "key": "printscreen"},
            {"action": "say", "text": "Скриншот сделан"}
        ]
    },
    "🗔 Свернуть всё": {
        "actions": [
            {"action": "hotkey", "keys": ["win", "d"]},
            {"action": "say", "text": "Свернуто"}
        ]
    },
    "🔊 Громче": {
        "actions": [
            {"action": "key", "key": "volumeup"}
        ]
    },
    "🔉 Тише": {
        "actions": [
            {"action": "key", "key": "volumedown"}
        ]
    },
    "⏯️ Пауза/Воспроизведение": {
        "actions": [
            {"action": "key", "key": "playpause"}
        ]
    },
    "🌐 Открыть браузер": {
        "actions": [
            {"action": "run", "path": "chrome"},
            {"action": "say", "text": "Браузер запущен"}
        ]
    },
    "📝 Открыть блокнот": {
        "actions": [
            {"action": "run", "path": "notepad"}
        ]
    },
    "⏸️ Пауза 1 секунда": {
        "actions": [
            {"action": "wait", "seconds": 1.0}
        ]
    },
    "🖱️ Клик в центре экрана": {
        "actions": [
            {"action": "move", "x": 960, "y": 540},
            {"action": "click", "button": "left"}
        ]
    },
    "📜 Прокрутка вниз": {
        "actions": [
            {"action": "scroll", "amount": -300}
        ]
    },
    "📜 Прокрутка вверх": {
        "actions": [
            {"action": "scroll", "amount": 300}
        ]
    },
    "🎮 Игровой прыжок": {
        "actions": [
            {"action": "key", "key": "space"}
        ]
    },
    "💬 Напечатать текст": {
        "actions": [
            {"action": "type", "text": "Привет, мир!"}
        ]
    },
    "🗔 Активировать окно": {
        "actions": [
            {"action": "focus", "title": "Блокнот"}
        ]
    },
    "🔑 Комбинация Ctrl+C": {
        "actions": [
            {"action": "hotkey", "keys": ["ctrl", "c"]}
        ]
    },
    "🔑 Комбинация Ctrl+V": {
        "actions": [
            {"action": "hotkey", "keys": ["ctrl", "v"]}
        ]
    },
    "🎬 Запись экрана (OBS)": {
        "actions": [
            {"action": "hotkey", "keys": ["alt", "f9"]},
            {"action": "say", "text": "Запись переключена"}
        ]
    },
    "🔪 Закрыть блокнот": {
        "actions": [
            {"action": "kill_process", "process": "notepad.exe", "force": True},
            {"action": "say", "text": "Блокнот закрыт"}
        ]
    },
    "🔪 Закрыть браузер": {
        "actions": [
            {"action": "kill_process", "process": "chrome.exe", "force": True},
            {"action": "say", "text": "Браузер закрыт"}
        ]
    },
    "🔒 Заблокировать компьютер": {
        "actions": [
            {"action": "hotkey", "keys": ["win", "l"]},
            {"action": "say", "text": "Компьютер заблокирован"}
        ]
    }
}


class ActionEditor(ctk.CTkFrame):
    """Виджет для редактирования одного действия."""
    
    def __init__(self, master, action_data=None, on_delete=None):
        super().__init__(master)
        self.on_delete = on_delete
        
        self.type_var = ctk.StringVar(value=action_data.get("action", "key") if action_data else "key")
        self.type_label = ctk.CTkLabel(self, text="Действие:", width=100)
        self.type_label.grid(row=0, column=0, padx=5, pady=5, sticky="w")
        
        # Русские названия для типов действий
        action_types_ru = {
            "key": "Нажатие клавиши",
            "hotkey": "Комбинация клавиш",
            "type": "Ввод текста",
            "click": "Клик мыши",
            "move": "Перемещение курсора",
            "scroll": "Прокрутка",
            "wait": "Пауза",
            "run": "Запуск программы",
            "kill_process": "Завершить процесс",
            "say": "Озвучить текст",
            "focus": "Активировать окно",
            "close_window": "Закрыть окно",
            "minimize_window": "Свернуть окно",
            "maximize_window": "Развернуть окно",
            "check_face": "Проверить лицо владельца",
            "unlock_system": "Разблокировать систему",
            "who_am_i": "Идентифицировать пользователя",
            "reregister_face": "Перерегистрировать лицо"
        }
        
        self.action_types_ru = action_types_ru
        self.action_types_en = {v: k for k, v in action_types_ru.items()}
        
        display_value = action_types_ru.get(self.type_var.get(), self.type_var.get())
        
        self.type_combo = ctk.CTkComboBox(
            self, 
            variable=self.type_var, 
            width=200,
            values=list(action_types_ru.values())
        )
        self.type_combo.set(display_value)
        self.type_combo.grid(row=0, column=1, padx=5, pady=5, sticky="w")
        self.type_combo.bind("<<ComboboxSelected>>", self.on_type_change)
        
        self.params_frame = ctk.CTkFrame(self, fg_color="transparent")
        self.params_frame.grid(row=1, column=0, columnspan=3, padx=5, pady=5, sticky="ew")
        
        self.delete_btn = ctk.CTkButton(self, text="✕", width=30, height=30, 
                                        fg_color="#E03E3E", command=self.delete)
        self.delete_btn.grid(row=0, column=2, padx=5, pady=5)
        
        self.params = {}
        self.on_type_change(None)
        
        if action_data:
            self.load_data(action_data)
    
    def on_type_change(self, event):
        for widget in self.params_frame.winfo_children():
            widget.destroy()
        self.params = {}
        
        display_type = self.type_var.get()
        action_type = self.action_types_en.get(display_type, display_type)
        
        if action_type == "key":
            self.params["key"] = self._create_field("Клавиша:", "space")
        
        elif action_type == "hotkey":
            self.params["keys"] = self._create_field("Комбинация (через запятую):", "ctrl,c")
        
        elif action_type == "type":
            self.params["text"] = self._create_field("Текст:", "Привет!")
        
        elif action_type == "click":
            self.params["button"] = self._create_field("Кнопка:", "left")
            self.params["clicks"] = self._create_field("Количество кликов:", "1")
        
        elif action_type == "move":
            self.params["x"] = self._create_field("Координата X:", "500")
            self.params["y"] = self._create_field("Координата Y:", "300")
        
        elif action_type == "scroll":
            self.params["amount"] = self._create_field("Прокрутка (+ вверх, - вниз):", "-100")
        
        elif action_type == "wait":
            self.params["seconds"] = self._create_field("Секунды:", "0.5")
        
        elif action_type == "run":
            self.params["path"] = self._create_field_with_browse("Путь к программе:", "notepad")
        
        elif action_type == "kill_process":
            self.params["process"] = self._create_field("Имя процесса:", "notepad.exe")
            frame = ctk.CTkFrame(self.params_frame, fg_color="transparent")
            frame.pack(fill="x", pady=2)
            lbl = ctk.CTkLabel(frame, text="Принудительное завершение:", width=180, anchor="w")
            lbl.pack(side="left", padx=5)
            self.params["force"] = ctk.CTkCheckBox(frame, text="Да (рекомендуется)")
            self.params["force"].select()
            self.params["force"].pack(side="left", padx=5)
        
        elif action_type == "say":
            self.params["text"] = self._create_field("Текст для озвучки:", "Привет!")
        
        elif action_type == "focus":
            self.params["title"] = self._create_field("Заголовок окна:", "Блокнот")
        
        elif action_type == "close_window":
            self.params["title"] = self._create_field("Заголовок окна:", "Блокнот")
        
        elif action_type == "minimize_window":
            self.params["title"] = self._create_field("Заголовок окна:", "Блокнот")
        
        elif action_type == "maximize_window":
            self.params["title"] = self._create_field("Заголовок окна:", "Блокнот")
        
        elif action_type in ["check_face", "unlock_system", "who_am_i", "reregister_face"]:
            info_label = ctk.CTkLabel(
                self.params_frame, 
                text="ℹ️ Это действие не требует дополнительных параметров",
                font=("Arial", 10),
                text_color="#95A5A6"
            )
            info_label.pack(pady=10)
    
    def _create_field(self, label, default_value):
        frame = ctk.CTkFrame(self.params_frame, fg_color="transparent")
        frame.pack(fill="x", pady=2)
        
        lbl = ctk.CTkLabel(frame, text=label, width=180, anchor="w")
        lbl.pack(side="left", padx=5)
        
        entry = ctk.CTkEntry(frame, width=250)
        entry.insert(0, default_value)
        entry.pack(side="left", padx=5, fill="x", expand=True)
        
        return entry
    
    def _create_field_with_browse(self, label, default_value):
        frame = ctk.CTkFrame(self.params_frame, fg_color="transparent")
        frame.pack(fill="x", pady=2)
        
        lbl = ctk.CTkLabel(frame, text=label, width=180, anchor="w")
        lbl.pack(side="left", padx=5)
        
        entry = ctk.CTkEntry(frame, width=200)
        entry.insert(0, default_value)
        entry.pack(side="left", padx=5, fill="x", expand=True)
        
        browse_btn = ctk.CTkButton(
            frame, 
            text="Обзор...", 
            width=80,
            command=lambda: self.browse_file(entry)
        )
        browse_btn.pack(side="left", padx=5)
        
        return entry
    
    def browse_file(self, entry):
        filename = filedialog.askopenfilename(
            title="Выберите программу",
            filetypes=[
                ("Исполняемые файлы", "*.exe *.bat *.cmd"),
                ("Все файлы", "*.*")
            ]
        )
        if filename:
            entry.delete(0, "end")
            entry.insert(0, filename)
    
    def load_data(self, data):
        for key, entry in self.params.items():
            if key in data:
                value = data[key]
                if isinstance(value, list):
                    value = ",".join(value)
                elif isinstance(value, bool):
                    if hasattr(entry, 'select'):
                        if value:
                            entry.select()
                        else:
                            entry.deselect()
                        continue
                entry.delete(0, "end")
                entry.insert(0, str(value))
    
    def get_data(self):
        display_type = self.type_var.get()
        action_type = self.action_types_en.get(display_type, display_type)
        
        result = {"action": action_type}
        
        for key, entry in self.params.items():
            if key == "force":
                value = bool(entry.get())
            else:
                value = entry.get().strip()
                
                if key in ["x", "y", "amount", "clicks"]:
                    try:
                        value = int(value)
                    except:
                        value = 0
                elif key == "seconds":
                    try:
                        value = float(value)
                    except:
                        value = 0.5
                elif key == "keys":
                    value = [k.strip() for k in value.split(",")]
            
            result[key] = value
        
        return result
    
    def delete(self):
        if self.on_delete:
            self.on_delete(self)
        self.destroy()


class CommandEditor(ctk.CTkToplevel):
    """Окно редактора команд."""
    
    def __init__(self, master, commands_file, on_save=None, tts=None):
        super().__init__(master)
        self.title("Редактор команд")
        self.geometry("1000x750")
        self.commands_file = commands_file
        self.on_save = on_save
        self.tts = tts
        
        self.commands = {}
        if os.path.exists(commands_file):
            with open(commands_file, "r", encoding="utf-8") as f:
                self.commands = json.load(f)
        
        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(0, weight=1)
        
        # Левая панель
        self.left_frame = ctk.CTkFrame(self, width=280)
        self.left_frame.grid(row=0, column=0, padx=10, pady=10, sticky="nsew")
        
        ctk.CTkLabel(self.left_frame, text="Список команд:", font=("Arial", 14, "bold")).pack(pady=10)
        
        self.cmd_listbox = tk.Listbox(self.left_frame, font=("Consolas", 11), selectmode=tk.SINGLE)
        self.cmd_listbox.pack(fill="both", expand=True, padx=10, pady=5)
        self.cmd_listbox.bind("<<ListboxSelect>>", self.on_select_command)
        
        btn_frame = ctk.CTkFrame(self.left_frame, fg_color="transparent")
        btn_frame.pack(fill="x", padx=10, pady=10)
        
        ctk.CTkButton(btn_frame, text="+ Добавить команду", command=self.add_command).pack(fill="x", pady=2)
        ctk.CTkButton(btn_frame, text="✕ Удалить команду", command=self.delete_command, fg_color="#E03E3E").pack(fill="x", pady=2)
        ctk.CTkButton(btn_frame, text="📋 Шаблоны", command=self.show_templates, fg_color="#1F6AA5").pack(fill="x", pady=2)
        
        # Правая панель
        self.right_frame = ctk.CTkFrame(self)
        self.right_frame.grid(row=0, column=1, padx=10, pady=10, sticky="nsew")
        self.right_frame.grid_columnconfigure(0, weight=1)
        self.right_frame.grid_rowconfigure(1, weight=1)
        
        # Триггер
        trigger_frame = ctk.CTkFrame(self.right_frame, fg_color="transparent")
        trigger_frame.grid(row=0, column=0, padx=10, pady=10, sticky="ew")
        
        ctk.CTkLabel(trigger_frame, text="Голосовая команда (триггер):", font=("Arial", 12, "bold")).pack(side="left", padx=5)
        self.trigger_entry = ctk.CTkEntry(trigger_frame, width=350, font=("Arial", 12))
        self.trigger_entry.pack(side="left", padx=5, fill="x", expand=True)
        self.trigger_entry.insert(0, "новая команда")
        
        # Действия
        actions_header = ctk.CTkFrame(self.right_frame, fg_color="transparent")
        actions_header.grid(row=1, column=0, padx=10, pady=5, sticky="ew")
        
        ctk.CTkLabel(actions_header, text="Действия команды:", font=("Arial", 12, "bold")).pack(side="left", padx=5)
        
        self.test_btn = ctk.CTkButton(actions_header, text="▶️ Тестировать", command=self.test_command, 
                                      fg_color="#2CC985", width=120)
        self.test_btn.pack(side="right", padx=5)
        
        self.actions_scroll = ctk.CTkScrollableFrame(self.right_frame)
        self.actions_scroll.grid(row=2, column=0, padx=10, pady=5, sticky="nsew")
        
        self.action_editors = []
        
        action_btn_frame = ctk.CTkFrame(self.right_frame, fg_color="transparent")
        action_btn_frame.grid(row=3, column=0, padx=10, pady=10, sticky="ew")
        
        ctk.CTkButton(action_btn_frame, text="+ Добавить действие", command=self.add_action).pack(side="left", padx=5)
        
        # Условие
        cond_frame = ctk.CTkFrame(self.right_frame, fg_color="transparent")
        cond_frame.grid(row=4, column=0, padx=10, pady=10, sticky="ew")
        
        ctk.CTkLabel(cond_frame, text="Условие выполнения (опционально):", font=("Arial", 12)).pack(side="left", padx=5)
        self.condition_var = ctk.StringVar(value="Нет")
        self.condition_combo = ctk.CTkComboBox(cond_frame, variable=self.condition_var, width=200,
                                               values=["Нет", "window_active", "window_exists"])
        self.condition_combo.pack(side="left", padx=5)
        
        self.condition_title_entry = ctk.CTkEntry(cond_frame, width=200, placeholder_text="Заголовок окна")
        self.condition_title_entry.pack(side="left", padx=5)
        
        # Блок безопасности
        security_frame = ctk.CTkFrame(self.right_frame, fg_color="#1a1a2e", corner_radius=10)
        security_frame.grid(row=5, column=0, padx=10, pady=10, sticky="ew")
        
        ctk.CTkLabel(security_frame, text="🔒 Настройки безопасности:", font=("Arial", 12, "bold"), 
                    text_color="#FFA500").pack(anchor="w", padx=10, pady=(10, 5))
        
        security_options = ctk.CTkFrame(security_frame, fg_color="transparent")
        security_options.pack(fill="x", padx=10, pady=(0, 10))
        
        self.require_face_var = ctk.BooleanVar(value=False)
        ctk.CTkCheckBox(
            security_options,
            text="Требовать распознавание лица (камера)",
            variable=self.require_face_var,
            font=("Arial", 11)
        ).pack(anchor="w", pady=2)
        
        self.require_voice_var = ctk.BooleanVar(value=False)
        ctk.CTkCheckBox(
            security_options,
            text="Требовать голосовое подтверждение ('да'/'нет')",
            variable=self.require_voice_var,
            font=("Arial", 11)
        ).pack(anchor="w", pady=2)
        
        self.require_voiceprint_var = ctk.BooleanVar(value=False)
        ctk.CTkCheckBox(
            security_options,
            text="Требовать МОЙ голос + случайную фразу (защита от записи)",
            variable=self.require_voiceprint_var,
            font=("Arial", 11)
        ).pack(anchor="w", pady=2)
        
        ctk.CTkLabel(
            security_frame,
            text="💡 Используйте для опасных команд: выключение ПК, запуск игр, удаление файлов",
            font=("Arial", 9),
            text_color="#95A5A6",
            justify="left"
        ).pack(anchor="w", padx=10, pady=(0, 10))
        
        # Кнопки сохранения
        save_frame = ctk.CTkFrame(self.right_frame, fg_color="transparent")
        save_frame.grid(row=6, column=0, padx=10, pady=10, sticky="ew")
        
        ctk.CTkButton(save_frame, text="💾 Сохранить все команды", command=self.save, fg_color="#2CC985", font=("Arial", 12, "bold")).pack(side="right", padx=5)
        
        # Лог тестирования
        self.test_log = ctk.CTkTextbox(self.right_frame, height=100, font=("Consolas", 10))
        self.test_log.grid(row=7, column=0, padx=10, pady=5, sticky="ew")
        ctk.CTkLabel(self.right_frame, text="Результаты тестирования:", font=("Arial", 10)).grid(row=7, column=0, padx=10, pady=0, sticky="nw")
        
        self.refresh_list()
        
        if not self.action_editors:
            self.add_action()
    
    def show_templates(self):
        template_window = ctk.CTkToplevel(self)
        template_window.title("Шаблоны команд")
        template_window.geometry("600x650")
        
        ctk.CTkLabel(template_window, text="Выберите готовый шаблон:", font=("Arial", 14, "bold")).pack(pady=10)
        
        scroll_frame = ctk.CTkScrollableFrame(template_window)
        scroll_frame.pack(fill="both", expand=True, padx=10, pady=10)
        
        for template_name, template_data in COMMAND_TEMPLATES.items():
            frame = ctk.CTkFrame(scroll_frame)
            frame.pack(fill="x", pady=5, padx=5)
            
            ctk.CTkLabel(frame, text=template_name, font=("Arial", 12, "bold")).pack(side="left", padx=10, pady=10)
            
            actions_desc = ", ".join([a.get("action", "?") for a in template_data.get("actions", [])])
            ctk.CTkLabel(frame, text=f"[{actions_desc}]", font=("Arial", 10), text_color="gray").pack(side="left", padx=5)
            
            ctk.CTkButton(frame, text="Применить", width=120,
                         command=lambda t=template_data: self.apply_template(t, template_window)).pack(side="right", padx=10, pady=10)
    
    def apply_template(self, template_data, template_window):
        for editor in self.action_editors:
            editor.destroy()
        self.action_editors = []
        
        for action_data in template_data.get("actions", []):
            self.add_action(action_data)
        
        template_window.destroy()
        self.log_test(f"✅ Шаблон успешно применён")
    
    def test_command(self):
        self.log_test("=" * 50)
        self.log_test("🧪 Начало тестирования команды")
        
        trigger = self.trigger_entry.get().strip()
        if not trigger:
            self.log_test("❌ Ошибка: триггер не указан")
            return
        
        actions = []
        for editor in self.action_editors:
            actions.append(editor.get_data())
        
        if not actions:
            self.log_test("❌ Ошибка: нет действий для выполнения")
            return
        
        self.log_test(f"📝 Триггер: '{trigger}'")
        self.log_test(f"🔧 Действий: {len(actions)}")
        
        try:
            for i, action_config in enumerate(actions, 1):
                action = action_config.get("action")
                self.log_test(f"\n[{i}/{len(actions)}] Выполняю: {action}")
                self.execute_action(action_config)
            
            self.log_test("\n✅ Тестирование завершено успешно!")
        except Exception as e:
            self.log_test(f"\n❌ Ошибка при тестировании: {e}")
    
    def execute_action(self, action_config):
        import pyautogui
        import pyperclip
        import time
        import subprocess
        
        action = action_config.get("action")
        
        if action == "type":
            text = action_config.get("text", "")
            self.log_test(f"   → Печатаю: '{text}'")
            pyperclip.copy(text)
            pyautogui.hotkey('ctrl', 'v')
            time.sleep(0.1)
        
        elif action == "key":
            key = action_config.get("key", "")
            self.log_test(f"   → Нажимаю: {key}")
            pyautogui.press(key)
        
        elif action == "hotkey":
            keys = action_config.get("keys", [])
            self.log_test(f"   → Комбинация: {'+'.join(keys)}")
            pyautogui.hotkey(*keys)
        
        elif action == "move":
            x = action_config.get("x", 0)
            y = action_config.get("y", 0)
            self.log_test(f"   → Перемещаю курсор: ({x}, {y})")
            pyautogui.moveTo(x, y)
        
        elif action == "click":
            button = action_config.get("button", "left")
            clicks = action_config.get("clicks", 1)
            self.log_test(f"   → Клик: {button} ({clicks}x)")
            pyautogui.click(button=button, clicks=clicks)
        
        elif action == "scroll":
            amount = action_config.get("amount", -100)
            self.log_test(f"   → Прокрутка: {amount}")
            pyautogui.scroll(amount)
        
        elif action == "wait":
            seconds = action_config.get("seconds", 0.5)
            self.log_test(f"   → Пауза: {seconds}с")
            time.sleep(seconds)
        
        elif action == "run":
            path = action_config.get("path", "")
            self.log_test(f"   → Запускаю: {path}")
            subprocess.Popen(path, shell=True)
        
        elif action == "kill_process":
            process_name = action_config.get("process", "")
            force = action_config.get("force", True)
            self.log_test(f"   → Завершаю процесс: {process_name} (принудительно: {force})")
            
            import sys
            sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
            from managers import WindowManager
            
            if WindowManager.kill_process(process_name, force):
                self.log_test(f"   ✅ Процесс завершён")
            else:
                self.log_test(f"   ⚠️ Не удалось завершить процесс")
        
        elif action == "say":
            text = action_config.get("text", "")
            self.log_test(f"   → Озвучиваю: '{text}'")
            if self.tts:
                self.tts.say(text)
        
        elif action in ["focus", "close_window", "minimize_window", "maximize_window"]:
            title = action_config.get("title", "")
            self.log_test(f"   → Окно: {action}('{title}')")
            import pygetwindow as gw
            windows = gw.getWindowsWithTitle(title)
            if windows:
                win = windows[0]
                if action == "focus":
                    if win.isMinimized:
                        win.restore()
                    win.activate()
                elif action == "close_window":
                    if win.isMinimized:
                        win.restore()
                    win.activate()
                    time.sleep(0.2)
                    pyautogui.hotkey('alt', 'f4')
                elif action == "minimize_window":
                    win.minimize()
                elif action == "maximize_window":
                    win.maximize()
            else:
                self.log_test(f"   ⚠️ Окно '{title}' не найдено")
        
        elif action in ["check_face", "unlock_system", "who_am_i", "reregister_face"]:
            self.log_test(f"   → Действие '{action}' требует основной программы для тестирования")
    
    def log_test(self, msg):
        self.test_log.insert("end", msg + "\n")
        self.test_log.see("end")
    
    def refresh_list(self):
        self.cmd_listbox.delete(0, tk.END)
        for trigger in self.commands.keys():
            self.cmd_listbox.insert(tk.END, trigger)
    
    def on_select_command(self, event):
        selection = self.cmd_listbox.curselection()
        if not selection:
            return
        
        trigger = self.cmd_listbox.get(selection[0])
        cmd_data = self.commands.get(trigger, {})
        
        self.trigger_entry.delete(0, "end")
        self.trigger_entry.insert(0, trigger)
        
        for editor in self.action_editors:
            editor.destroy()
        self.action_editors = []
        
        actions = cmd_data.get("actions", [cmd_data])
        for action_data in actions:
            self.add_action(action_data)
        
        condition = cmd_data.get("condition", {})
        if condition:
            self.condition_var.set(condition.get("type", "Нет"))
            self.condition_title_entry.delete(0, "end")
            self.condition_title_entry.insert(0, condition.get("title", ""))
        else:
            self.condition_var.set("Нет")
            self.condition_title_entry.delete(0, "end")
        
        self.require_face_var.set(cmd_data.get("require_face_verification", False))
        self.require_voice_var.set(cmd_data.get("require_voice_confirmation", False))
        self.require_voiceprint_var.set(cmd_data.get("require_voiceprint", False))
        
        self.test_log.delete("1.0", "end")
    
    def add_command(self):
        self.save_current_command()
        
        trigger = f"команда_{len(self.commands) + 1}"
        self.commands[trigger] = {
            "actions": [{"action": "key", "key": "space"}]
        }
        
        self.refresh_list()
        self.cmd_listbox.selection_clear(0, tk.END)
        self.cmd_listbox.selection_set(tk.END)
        self.on_select_command(None)
    
    def delete_command(self):
        selection = self.cmd_listbox.curselection()
        if not selection:
            messagebox.showwarning("Внимание", "Выберите команду для удаления")
            return
        
        trigger = self.cmd_listbox.get(selection[0])
        if messagebox.askyesno("Подтверждение", f"Удалить команду '{trigger}'?"):
            del self.commands[trigger]
            self.refresh_list()
            self.trigger_entry.delete(0, "end")
            for editor in self.action_editors:
                editor.destroy()
            self.action_editors = []
    
    def add_action(self, action_data=None):
        editor = ActionEditor(self.actions_scroll, action_data, on_delete=self.remove_action)
        editor.pack(fill="x", pady=5)
        self.action_editors.append(editor)
    
    def remove_action(self, editor):
        if editor in self.action_editors:
            self.action_editors.remove(editor)
    
    def save_current_command(self):
        trigger = self.trigger_entry.get().strip()
        if not trigger:
            return
        
        actions = []
        for editor in self.action_editors:
            actions.append(editor.get_data())
        
        condition = {}
        cond_type = self.condition_var.get()
        if cond_type != "Нет":
            condition = {
                "type": cond_type,
                "title": self.condition_title_entry.get().strip()
            }
        
        require_face = self.require_face_var.get()
        require_voice = self.require_voice_var.get()
        require_voiceprint = self.require_voiceprint_var.get()
        
        cmd_data = {"actions": actions}
        if condition:
            cmd_data["condition"] = condition
        if require_face:
            cmd_data["require_face_verification"] = True
        if require_voice:
            cmd_data["require_voice_confirmation"] = True
        if require_voiceprint:
            cmd_data["require_voiceprint"] = True
        
        selection = self.cmd_listbox.curselection()
        if selection:
            old_trigger = self.cmd_listbox.get(selection[0])
            if old_trigger != trigger and old_trigger in self.commands:
                del self.commands[old_trigger]
        
        self.commands[trigger] = cmd_data
    
    def save(self):
        self.save_current_command()
        
        with open(self.commands_file, "w", encoding="utf-8") as f:
            json.dump(self.commands, f, ensure_ascii=False, indent=4)
        
        messagebox.showinfo("Успех", "Команды успешно сохранены!")
        
        if self.on_save:
            self.on_save()


class ProfileEditor(ctk.CTkToplevel):
    """Окно редактора профилей."""
    
    def __init__(self, master, profiles_file, on_save=None):
        super().__init__(master)
        self.title("Редактор профилей")
        self.geometry("950x650")
        self.profiles_file = profiles_file
        self.on_save = on_save
        
        self.profiles = {}
        if os.path.exists(profiles_file):
            with open(profiles_file, "r", encoding="utf-8") as f:
                self.profiles = json.load(f)
        
        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(0, weight=1)
        
        self.left_frame = ctk.CTkFrame(self, width=280)
        self.left_frame.grid(row=0, column=0, padx=10, pady=10, sticky="nsew")
        
        ctk.CTkLabel(self.left_frame, text="Список профилей:", font=("Arial", 14, "bold")).pack(pady=10)
        
        self.profile_listbox = tk.Listbox(self.left_frame, font=("Consolas", 11), selectmode=tk.SINGLE)
        self.profile_listbox.pack(fill="both", expand=True, padx=10, pady=5)
        self.profile_listbox.bind("<<ListboxSelect>>", self.on_select_profile)
        
        btn_frame = ctk.CTkFrame(self.left_frame, fg_color="transparent")
        btn_frame.pack(fill="x", padx=10, pady=10)
        
        ctk.CTkButton(btn_frame, text="+ Добавить профиль", command=self.add_profile).pack(fill="x", pady=2)
        ctk.CTkButton(btn_frame, text="✕ Удалить профиль", command=self.delete_profile, fg_color="#E03E3E").pack(fill="x", pady=2)
        
        self.right_frame = ctk.CTkFrame(self)
        self.right_frame.grid(row=0, column=1, padx=10, pady=10, sticky="nsew")
        self.right_frame.grid_columnconfigure(0, weight=1)
        
        name_frame = ctk.CTkFrame(self.right_frame, fg_color="transparent")
        name_frame.grid(row=0, column=0, padx=10, pady=10, sticky="ew")
        
        ctk.CTkLabel(name_frame, text="Название профиля:", font=("Arial", 12, "bold")).pack(side="left", padx=5)
        self.name_entry = ctk.CTkEntry(name_frame, width=350, font=("Arial", 12))
        self.name_entry.pack(side="left", padx=5, fill="x", expand=True)
        
        desc_frame = ctk.CTkFrame(self.right_frame, fg_color="transparent")
        desc_frame.grid(row=1, column=0, padx=10, pady=5, sticky="ew")
        
        ctk.CTkLabel(desc_frame, text="Описание:", font=("Arial", 12)).pack(side="left", padx=5)
        self.desc_entry = ctk.CTkEntry(desc_frame, width=350, font=("Arial", 12))
        self.desc_entry.pack(side="left", padx=5, fill="x", expand=True)
        
        auto_frame = ctk.CTkFrame(self.right_frame, fg_color="transparent")
        auto_frame.grid(row=2, column=0, padx=10, pady=5, sticky="ew")
        
        ctk.CTkLabel(auto_frame, text="Автоактивация (заголовок окна):", font=("Arial", 12)).pack(side="left", padx=5)
        self.auto_entry = ctk.CTkEntry(auto_frame, width=350, font=("Arial", 12))
        self.auto_entry.pack(side="left", padx=5, fill="x", expand=True)
        
        ctk.CTkLabel(self.right_frame, text="Команды профиля:", font=("Arial", 12, "bold")).grid(row=3, column=0, padx=10, pady=10, sticky="w")
        
        self.cmd_scroll = ctk.CTkScrollableFrame(self.right_frame, height=300)
        self.cmd_scroll.grid(row=4, column=0, padx=10, pady=5, sticky="nsew")
        
        self.profile_commands = {}
        
        btn_frame2 = ctk.CTkFrame(self.right_frame, fg_color="transparent")
        btn_frame2.grid(row=5, column=0, padx=10, pady=10, sticky="ew")
        
        ctk.CTkButton(btn_frame2, text="+ Добавить команду", command=self.add_profile_command).pack(side="left", padx=5)
        ctk.CTkButton(btn_frame2, text="💾 Сохранить все профили", command=self.save, fg_color="#2CC985", font=("Arial", 12, "bold")).pack(side="right", padx=5)
        
        self.refresh_list()
    
    def refresh_list(self):
        self.profile_listbox.delete(0, tk.END)
        for name in self.profiles.keys():
            self.profile_listbox.insert(tk.END, name)
    
    def on_select_profile(self, event):
        selection = self.profile_listbox.curselection()
        if not selection:
            return
        
        name = self.profile_listbox.get(selection[0])
        profile_data = self.profiles.get(name, {})
        
        self.name_entry.delete(0, "end")
        self.name_entry.insert(0, name)
        
        self.desc_entry.delete(0, "end")
        self.desc_entry.insert(0, profile_data.get("description", ""))
        
        self.auto_entry.delete(0, "end")
        self.auto_entry.insert(0, profile_data.get("auto_activate", "") or "")
        
        self.profile_commands = profile_data.get("commands", {})
        self.refresh_profile_commands()
    
    def refresh_profile_commands(self):
        for widget in self.cmd_scroll.winfo_children():
            widget.destroy()
        
        for trigger, cmd_data in self.profile_commands.items():
            frame = ctk.CTkFrame(self.cmd_scroll)
            frame.pack(fill="x", pady=5, padx=5)
            
            ctk.CTkLabel(frame, text=trigger, font=("Arial", 11, "bold")).pack(side="left", padx=5)
            
            ctk.CTkButton(frame, text="✏️ Редактировать", width=120, 
                         command=lambda t=trigger: self.edit_profile_command(t)).pack(side="right", padx=2)
            
            ctk.CTkButton(frame, text="✕", width=30, fg_color="#E03E3E", 
                         command=lambda t=trigger: self.delete_profile_command(t)).pack(side="right", padx=2)
    
    def add_profile(self):
        self.save_current_profile()
        
        name = f"профиль_{len(self.profiles) + 1}"
        self.profiles[name] = {
            "description": "Новый профиль",
            "auto_activate": None,
            "commands": {}
        }
        
        self.refresh_list()
        self.profile_listbox.selection_clear(0, tk.END)
        self.profile_listbox.selection_set(tk.END)
        self.on_select_profile(None)
    
    def delete_profile(self):
        selection = self.profile_listbox.curselection()
        if not selection:
            messagebox.showwarning("Внимание", "Выберите профиль для удаления")
            return
        
        name = self.profile_listbox.get(selection[0])
        if name == "default":
            messagebox.showerror("Ошибка", "Нельзя удалить профиль 'default'")
            return
        
        if messagebox.askyesno("Подтверждение", f"Удалить профиль '{name}'?"):
            del self.profiles[name]
            self.refresh_list()
    
    def add_profile_command(self):
        self.save_current_profile()
        
        temp_file = "temp_profile_cmd.json"
        with open(temp_file, "w", encoding="utf-8") as f:
            json.dump(self.profile_commands, f, ensure_ascii=False, indent=4)
        
        editor = CommandEditor(self, temp_file, on_save=lambda: self.load_temp_commands(temp_file))
        editor.protocol("WM_DELETE_WINDOW", lambda: self.close_temp_editor(editor, temp_file))
    
    def load_temp_commands(self, temp_file):
        if os.path.exists(temp_file):
            with open(temp_file, "r", encoding="utf-8") as f:
                self.profile_commands = json.load(f)
            os.remove(temp_file)
            self.refresh_profile_commands()
    
    def close_temp_editor(self, editor, temp_file):
        editor.destroy()
        if os.path.exists(temp_file):
            os.remove(temp_file)
    
    def edit_profile_command(self, trigger):
        self.save_current_profile()
        
        temp_file = "temp_profile_cmd.json"
        with open(temp_file, "w", encoding="utf-8") as f:
            json.dump({trigger: self.profile_commands[trigger]}, f, ensure_ascii=False, indent=4)
        
        editor = CommandEditor(self, temp_file, on_save=lambda: self.load_temp_commands(temp_file))
        editor.protocol("WM_DELETE_WINDOW", lambda: self.close_temp_editor(editor, temp_file))
    
    def delete_profile_command(self, trigger):
        if messagebox.askyesno("Подтверждение", f"Удалить команду '{trigger}'?"):
            del self.profile_commands[trigger]
            self.refresh_profile_commands()
    
    def save_current_profile(self):
        selection = self.profile_listbox.curselection()
        if not selection:
            return
        
        old_name = self.profile_listbox.get(selection[0])
        new_name = self.name_entry.get().strip()
        
        if not new_name:
            return
        
        profile_data = {
            "description": self.desc_entry.get().strip(),
            "auto_activate": self.auto_entry.get().strip() or None,
            "commands": self.profile_commands
        }
        
        if old_name != new_name and old_name in self.profiles:
            del self.profiles[old_name]
        
        self.profiles[new_name] = profile_data
    
    def save(self):
        self.save_current_profile()
        
        with open(self.profiles_file, "w", encoding="utf-8") as f:
            json.dump(self.profiles, f, ensure_ascii=False, indent=4)
        
        messagebox.showinfo("Успех", "Профили успешно сохранены!")
        
        if self.on_save:
            self.on_save()


class EventsEditor(ctk.CTkToplevel):
    """Окно редактора событий."""
    
    def __init__(self, master, events_file, on_save=None):
        super().__init__(master)
        self.title("Редактор событий")
        self.geometry("850x550")
        self.events_file = events_file
        self.on_save = on_save
        
        self.events = []
        if os.path.exists(events_file):
            with open(events_file, "r", encoding="utf-8") as f:
                self.events = json.load(f)
        
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(1, weight=1)
        
        ctk.CTkLabel(self, text="Список событий:", font=("Arial", 14, "bold")).grid(row=0, column=0, padx=10, pady=10, sticky="w")
        
        self.events_scroll = ctk.CTkScrollableFrame(self)
        self.events_scroll.grid(row=1, column=0, padx=10, pady=5, sticky="nsew")
        
        self.event_editors = []
        
        btn_frame = ctk.CTkFrame(self, fg_color="transparent")
        btn_frame.grid(row=2, column=0, padx=10, pady=10, sticky="ew")
        
        ctk.CTkButton(btn_frame, text="+ Добавить событие", command=self.add_event).pack(side="left", padx=5)
        ctk.CTkButton(btn_frame, text="💾 Сохранить все события", command=self.save, fg_color="#2CC985", font=("Arial", 12, "bold")).pack(side="right", padx=5)
        
        self.refresh_events()
    
    def refresh_events(self):
        for widget in self.events_scroll.winfo_children():
            widget.destroy()
        self.event_editors = []
        
        for event_data in self.events:
            editor = EventEditor(self.events_scroll, event_data, on_delete=self.remove_event)
            editor.pack(fill="x", pady=5, padx=5)
            self.event_editors.append(editor)
    
    def add_event(self):
        new_event = {
            "type": "window_changed",
            "command": "привет"
        }
        editor = EventEditor(self.events_scroll, new_event, on_delete=self.remove_event)
        editor.pack(fill="x", pady=5, padx=5)
        self.event_editors.append(editor)
    
    def remove_event(self, editor):
        if editor in self.event_editors:
            self.event_editors.remove(editor)
    
    def save(self):
        events = []
        for editor in self.event_editors:
            events.append(editor.get_data())
        
        with open(self.events_file, "w", encoding="utf-8") as f:
            json.dump(events, f, ensure_ascii=False, indent=4)
        
        messagebox.showinfo("Успех", "События успешно сохранены!")
        
        if self.on_save:
            self.on_save()


class EventEditor(ctk.CTkFrame):
    """Виджет для редактирования одного события."""
    
    def __init__(self, master, event_data=None, on_delete=None):
        super().__init__(master)
        self.on_delete = on_delete
        
        type_frame = ctk.CTkFrame(self, fg_color="transparent")
        type_frame.pack(fill="x", pady=2)
        
        ctk.CTkLabel(type_frame, text="Тип события:", width=180, anchor="w").pack(side="left", padx=5)
        self.type_var = ctk.StringVar(value=event_data.get("type", "window_changed") if event_data else "window_changed")
        
        event_types_ru = {
            "window_changed": "Изменение активного окна",
            "window_opened": "Открытие окна",
            "window_closed": "Закрытие окна",
            "process_started": "Запуск процесса",
            "process_stopped": "Остановка процесса"
        }
        
        self.event_types_ru = event_types_ru
        self.event_types_en = {v: k for k, v in event_types_ru.items()}
        
        display_value = event_types_ru.get(self.type_var.get(), self.type_var.get())
        
        self.type_combo = ctk.CTkComboBox(type_frame, variable=self.type_var, width=250,
                                          values=list(event_types_ru.values()))
        self.type_combo.set(display_value)
        self.type_combo.pack(side="left", padx=5)
        self.type_combo.bind("<<ComboboxSelected>>", self.on_type_change)
        
        self.params_frame = ctk.CTkFrame(self, fg_color="transparent")
        self.params_frame.pack(fill="x", pady=2)
        
        self.params = {}
        self.on_type_change(None)
        
        cmd_frame = ctk.CTkFrame(self, fg_color="transparent")
        cmd_frame.pack(fill="x", pady=2)
        
        ctk.CTkLabel(cmd_frame, text="Команда для выполнения:", width=180, anchor="w").pack(side="left", padx=5)
        self.cmd_entry = ctk.CTkEntry(cmd_frame, width=350)
        self.cmd_entry.pack(side="left", padx=5, fill="x", expand=True)
        if event_data:
            self.cmd_entry.insert(0, event_data.get("command", ""))
        
        self.delete_btn = ctk.CTkButton(self, text="✕", width=30, height=30, 
                                        fg_color="#E03E3E", command=self.delete)
        self.delete_btn.place(relx=1.0, rely=0.0, x=-10, y=10, anchor="ne")
        
        if event_data:
            self.load_data(event_data)
    
    def on_type_change(self, event):
        for widget in self.params_frame.winfo_children():
            widget.destroy()
        self.params = {}
        
        display_type = self.type_var.get()
        event_type = self.event_types_en.get(display_type, display_type)
        
        if event_type in ["window_opened", "window_closed"]:
            self.params["title"] = self._create_field("Заголовок окна:", "Notepad")
        
        elif event_type in ["process_started", "process_stopped"]:
            self.params["process"] = self._create_field("Имя процесса:", "chrome.exe")
    
    def _create_field(self, label, default_value):
        frame = ctk.CTkFrame(self.params_frame, fg_color="transparent")
        frame.pack(fill="x", pady=2)
        
        lbl = ctk.CTkLabel(frame, text=label, width=180, anchor="w")
        lbl.pack(side="left", padx=5)
        
        entry = ctk.CTkEntry(frame, width=250)
        entry.insert(0, default_value)
        entry.pack(side="left", padx=5, fill="x", expand=True)
        
        return entry
    
    def load_data(self, data):
        for key, entry in self.params.items():
            if key in data:
                entry.delete(0, "end")
                entry.insert(0, str(data[key]))
    
    def get_data(self):
        display_type = self.type_var.get()
        event_type = self.event_types_en.get(display_type, display_type)
        
        result = {
            "type": event_type,
            "command": self.cmd_entry.get().strip()
        }
        
        for key, entry in self.params.items():
            result[key] = entry.get().strip()
        
        return result
    
    def delete(self):
        if self.on_delete:
            self.on_delete(self)
        self.destroy()