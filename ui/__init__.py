from rich.console import Console
from rich.theme import Theme
from config.themes import THEMES

# Глобальный консоль
console = Console()


def setup_console(theme_name: str = "arch_blue"):
    """Настроить глобальный консоль с темой"""
    global console

    theme = THEMES.get(theme_name, THEMES["arch_blue"])
    console = Console(theme=theme['theme'])

    return console


def get_console() -> Console:
    """Получить глобальный консоль"""
    return console


__all__ = ['console', 'setup_console', 'get_console']