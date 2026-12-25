# plugins/loader.py
"""Загрузчик плагинов для VoiceControl Home."""

import os
import sys
import json
import zipfile
import shutil
import importlib
import tkinter.filedialog as filedialog
from pathlib import Path

from plugins.base_plugin import BasePlugin


class PluginLoader:
    """Загрузчик и менеджер плагинов."""
    
    def __init__(self, app):
        """
        Инициализация загрузчика.
        
        Args:
            app: Ссылка на главное приложение App
        """
        self.app = app
        self.plugins_dir = Path(__file__).parent
        self.loaded_plugins = {}  # {name: plugin_instance}
    
    def load_all_plugins(self):
        """Загружает все плагины из папки plugins/."""
        self.app.log("🔍 Загрузка плагинов...", "info")
        
        for plugin_dir in self.plugins_dir.iterdir():
            if not plugin_dir.is_dir():
                continue
            if plugin_dir.name.startswith('_'):
                continue
            
            plugin_file = plugin_dir / "plugin.py"
            if not plugin_file.exists():
                continue
            
            try:
                self._load_plugin(plugin_dir, plugin_file)
            except Exception as e:
                self.app.log(f"❌ Ошибка загрузки плагина {plugin_dir.name}: {e}", "error")
        
        self.app.log(f"✅ Загружено плагинов: {len(self.loaded_plugins)}", "success")
    
    def _load_plugin(self, plugin_dir, plugin_file):
        """Загружает один плагин."""
        # Добавляем папку плагина в sys.path
        sys.path.insert(0, str(plugin_dir))
        
        try:
            # Импортируем модуль
            spec = importlib.util.spec_from_file_location(
                f"plugins.{plugin_dir.name}", plugin_file)
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
            
            # Ищем класс плагина (наследник BasePlugin)
            plugin_class = None
            for attr_name in dir(module):
                attr = getattr(module, attr_name)
                if (isinstance(attr, type) and 
                    issubclass(attr, BasePlugin) and 
                    attr != BasePlugin):
                    plugin_class = attr
                    break
            
            if plugin_class is None:
                self.app.log(f"⚠️ В {plugin_dir.name} не найден класс плагина", "warning")
                return
            
            # Создаём экземпляр
            plugin = plugin_class(self.app, plugin_dir)
            plugin.on_load()
            
            # Регистрируем инструменты с привязкой к плагину и их обработчики
            tools = plugin.get_tools()
            handlers = plugin.get_tool_handlers() or {}
            for tool in tools:
                tool_name = tool.get("function", {}).get("name")
                self.app.tool_mgr.register_tool(
                    tool, plugin_name=plugin.name,
                    handler=handlers.get(tool_name))
            
            # Сохраняем в словарь
            self.loaded_plugins[plugin.name] = plugin
            
            self.app.log(f"✅ Плагин загружен: {plugin.name} v{plugin.version}", "success")
        
        finally:
            # Удаляем папку плагина из sys.path
            if str(plugin_dir) in sys.path:
                sys.path.remove(str(plugin_dir))
    
    def unload_plugin(self, plugin_name):
        """Выгружает плагин."""
        if plugin_name in self.loaded_plugins:
            plugin = self.loaded_plugins[plugin_name]
            plugin.on_unload()
            
            # Удаляем инструменты плагина из ToolManager
            self.app.tool_mgr.unregister_tools(plugin_name)
            
            del self.loaded_plugins[plugin_name]
            self.app.log(f"🗑️ Плагин выгружен: {plugin_name}", "info")
    
    def install_plugin_from_zip(self, zip_path):
        """
        Устанавливает плагин из ZIP-архива.
        
        Args:
            zip_path: Путь к ZIP-файлу
        
        Returns:
            bool: True если установка успешна
        """
        try:
            with zipfile.ZipFile(zip_path, 'r') as zip_ref:
                # Проверяем структуру архива
                names = zip_ref.namelist()
                
                # Ищем корневую папку плагина
                plugin_folder = None
                for name in names:
                    if name.endswith('plugin.py'):
                        # Извлекаем имя папки
                        parts = name.split('/')
                        if len(parts) >= 2:
                            plugin_folder = parts[0]
                            break
                
                if not plugin_folder:
                    self.app.log("❌ В архиве не найден plugin.py", "error")
                    return False
                
                # Проверяем, не существует ли уже такой плагин
                target_dir = self.plugins_dir / plugin_folder
                if target_dir.exists():
                    self.app.log(f"⚠️ Плагин '{plugin_folder}' уже установлен", "warning")
                    return False
                
                # Распаковываем
                zip_ref.extractall(self.plugins_dir)
                
                self.app.log(f"📦 Плагин '{plugin_folder}' установлен", "success")
                
                # Перезагружаем плагины
                self.load_all_plugins()
                
                return True
        
        except Exception as e:
            self.app.log(f"❌ Ошибка установки плагина: {e}", "error")
            return False
    
    def uninstall_plugin(self, plugin_name):
        """
        Удаляет плагин.
        
        Args:
            plugin_name: Имя плагина
        
        Returns:
            bool: True если удаление успешно
        """
        if plugin_name not in self.loaded_plugins:
            self.app.log(f"⚠️ Плагин '{plugin_name}' не найден", "warning")
            return False
        
        plugin = self.loaded_plugins[plugin_name]
        
        # Выгружаем плагин
        self.unload_plugin(plugin_name)
        
        # Удаляем папку плагина
        if plugin.plugin_dir and plugin.plugin_dir.exists():
            try:
                shutil.rmtree(plugin.plugin_dir)
                self.app.log(f"🗑️ Плагин '{plugin_name}' удалён", "success")
                return True
            except Exception as e:
                self.app.log(f"❌ Ошибка удаления папки плагина: {e}", "error")
                return False
        
        return False
    
    def get_plugin_info_list(self):
        """Возвращает список информации о загруженных плагинах."""
        return [plugin.get_info() for plugin in self.loaded_plugins.values()]
    
    def get_plugin(self, plugin_name):
        """Возвращает экземпляр плагина по имени."""
        return self.loaded_plugins.get(plugin_name)