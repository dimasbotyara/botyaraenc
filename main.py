#!/usr/bin/env python3
"""
botyaraenc - Encryption CLI tool
Шифрование файлов и текста с передачей по сети
"""

import sys
import os
from pathlib import Path

# Добавить корневую директорию в путь
ROOT_DIR = Path(__file__).parent.resolve()
sys.path.insert(0, str(ROOT_DIR))

from rich.console import Console
from rich.markup import escape as rich_escape
from config.settings import Settings, settings as global_settings
from config.themes import THEMES
from ui.setup import SetupWizard, find_existing_config
from ui.menu import MainMenu
from utils.helpers import clear_screen


def check_dependencies():
    """Проверить наличие необходимых зависимостей"""
    missing = []

    try:
        import rich
    except ImportError:
        missing.append("rich")

    try:
        import questionary
    except ImportError:
        missing.append("questionary")

    try:
        import toml
    except ImportError:
        missing.append("toml")

    try:
        import cryptography
    except ImportError:
        missing.append("cryptography")

    try:
        import socketio
    except ImportError:
        missing.append("python-socketio")

    try:
        import aiohttp
    except ImportError:
        missing.append("aiohttp")

    if missing:
        console = Console()
        console.print()
        console.print("[bold red]Missing dependencies![/bold red]")
        console.print()
        console.print("Install them with:")
        console.print(f"[bold]pip install {' '.join(missing)}[/bold]")
        console.print()
        console.print("Or install all at once:")
        console.print("[bold]pip install -r requirements.txt[/bold]")
        console.print()
        sys.exit(1)


def load_settings() -> Settings:
    """Загрузить настройки или запустить setup"""
    # Работаем с глобальным singleton: вспомогательные фабрики
    # (get_crypto_instance/get_file_handler/get_network_transfer)
    # читают именно его. Раньше здесь создавался отдельный экземпляр,
    # и singleton навсегда оставался пустым.
    settings = global_settings

    # Попробовать найти существующий конфиг
    config_path = find_existing_config()

    if config_path:
        loaded = settings.load(config_path)

        if loaded and not settings.get('first_run', True):
            return settings

    # Запустить setup
    wizard = SetupWizard(settings)
    result = wizard.run()

    if result is None:
        console = Console()
        console.print()
        console.print("[dim]Setup cancelled. Exiting...[/dim]")
        console.print()
        sys.exit(0)

    return result


def main():
    """Главная функция"""
    # Проверить зависимости
    check_dependencies()

    try:
        # Загрузить настройки
        settings = load_settings()

        # Применить тему
        theme_name = settings.get('theme', 'arch_blue')
        theme = THEMES.get(theme_name, THEMES['arch_blue'])

        console = Console(theme=theme['theme'])

        # Запустить главное меню
        menu = MainMenu(settings)
        menu.run()

    except KeyboardInterrupt:
        console = Console()
        console.print()
        console.print("[dim]Interrupted. Bye![/dim]")
        console.print()
        sys.exit(0)
    except Exception as e:
        console = Console()
        console.print()
        console.print(f"[bold red]Fatal error:[/bold red] {rich_escape(str(e))}")
        console.print()

        # Показать traceback в debug режиме
        if os.environ.get('BOTYARAENC_DEBUG'):
            import traceback
            console.print_exception()
        else:
            console.print("[dim]Set BOTYARAENC_DEBUG=1 for full traceback[/dim]")

        console.print()
        sys.exit(1)


if __name__ == "__main__":
    main()