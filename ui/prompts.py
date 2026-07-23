import sys
import tty
import termios
import questionary
from questionary import Style
from rich.console import Console
from rich.panel import Panel
from rich.text import Text
from rich.theme import Theme
from rich.progress import Progress, BarColumn, TextColumn, TimeRemainingColumn
from rich.progress import DownloadColumn, TransferSpeedColumn
from rich.spinner import Spinner
from rich.live import Live
from rich.table import Table
from typing import List, Optional, Tuple, Any
from config.themes import THEMES
from config.languages import get_text
from utils.helpers import detect_russian_layout


class Prompts:
    def __init__(self, language: str = "en", theme_name: str = "arch_blue"):
        self.language = language
        self.theme_name = theme_name
        self.theme = THEMES[theme_name]
        self.console = Console(theme=self.theme['theme'])
        self.style = self._create_questionary_style()

    def _create_questionary_style(self) -> Style:
        """Создать стиль для questionary на основе темы"""
        colors = self.theme['colors']

        # Для questionary нужно преобразовать цвета
        primary = self._color_to_hex(colors["primary"])
        success = self._color_to_hex(colors["success"])
        secondary = self._color_to_hex(colors["secondary"])

        return Style([
            ('qmark', f'fg:{primary} bold'),
            ('question', 'bold'),
            ('answer', f'fg:{primary} bold'),
            ('pointer', f'fg:{primary} bold'),
            ('highlighted', f'fg:{primary} bold'),
            ('selected', f'fg:{success}'),
            ('separator', f'fg:{secondary}'),
            ('instruction', ''),
            ('text', ''),
            ('disabled', 'fg:#858585 italic')
        ])

    def _color_to_hex(self, color: str) -> str:
        """Преобразовать имя цвета в hex для questionary"""
        color_map = {
            "cyan": "#00cccc",
            "blue": "#0066ff",
            "red": "#ff0000",
            "yellow": "#ffff00",
            "green": "#00ff00",
            "magenta": "#ff00ff",
            "white": "#ffffff",
        }

        if color.startswith("#"):
            return color

        return color_map.get(color, "#00cccc")

    def t(self, section: str, key: str, default: str = "") -> str:
        """Сокращение для get_text"""
        return get_text(self.language, section, key, default)

    def print_header(self, text: str):
        """Вывести заголовок"""
        self.console.print(f"\n[bold]{text}[/bold]\n")

    def print_label(self, text: str):
        """Вывести метку (:: Label)"""
        primary = self.theme['colors']['primary']
        self.console.print(f"[{primary}]::[/{primary}] {text}\n")

    def print_success(self, text: str):
        """Вывести сообщение об успехе"""
        self.console.print(f"[success]   {text}[/success]")

    def print_error(self, text: str):
        """Вывести сообщение об ошибке"""
        self.console.print(f"[error]   {text}[/error]")

    def print_warning(self, text: str):
        """Вывести предупреждение"""
        self.console.print(f"[warning]   {text}[/warning]")

    def print_info(self, text: str):
        """Вывести информацию"""
        self.console.print(f"[info]   {text}[/info]")

    def print_kv(self, key: str, value: str):
        """Вывести пару ключ-значение"""
        self.console.print(f"   [key]{key}[/key]: [value]{value}[/value]")

    def select(self, message: str, choices: List[Any], default: Any = None) -> Any:
        """Выбор из списка"""
        return questionary.select(
            message,
            choices=choices,
            default=default,
            style=self.style,
            qmark="? ",
            pointer="»"
        ).ask()

    def text_input(self, message: str, default: str = "",
                   password: bool = False, validate=None) -> Optional[str]:
        """Текстовый ввод"""
        if password:
            result = questionary.password(
                message,
                default=default,
                style=self.style,
                qmark="? "
            ).ask()
        else:
            result = questionary.text(
                message,
                default=default,
                style=self.style,
                qmark="? ",
                validate=validate
            ).ask()

        return result

    def confirm(self, message: str, default: bool = True,
                auto_enter: bool = False) -> Optional[bool]:
        """Подтверждение Y/n"""
        if auto_enter:
            return self._confirm_auto(message, default)
        else:
            return questionary.confirm(
                message,
                default=default,
                style=self.style,
                qmark="? ",
                auto_enter=False
            ).ask()

    def _confirm_auto(self, message: str, default: bool) -> Optional[bool]:
        """Подтверждение с автоматическим вводом (без Enter)"""
        default_text = "Y/n" if default else "y/N"
        self.console.print(f"[bold]?[/bold]    {message} ({default_text}) ", end='')

        fd = sys.stdin.fileno()
        old_settings = termios.tcgetattr(fd)

        try:
            tty.setraw(sys.stdin.fileno())
            char = sys.stdin.read(1)
        finally:
            termios.tcsetattr(fd, termios.TCSADRAIN, old_settings)

        lower_char = char.lower()

        # Проверить раскладку
        if detect_russian_layout(char):
            self.console.print()
            self.print_warning(self.t('common', 'change_layout'))
            return self._confirm_auto(message, default)

        if lower_char == 'y':
            self.console.print('Yes')
            return True
        elif lower_char == 'n':
            self.console.print('No')
            return False
        elif char in ('\r', '\n', ' '):
            result_text = "Yes" if default else "No"
            self.console.print(result_text)
            return default
        elif char == '\x03':  # Ctrl+C
            self.console.print()
            raise KeyboardInterrupt
        else:
            self.console.print()
            return self._confirm_auto(message, default)

    def path_input(self, message: str, default: str = "",
                   only_directories: bool = False) -> Optional[str]:
        """Ввод пути с автодополнением"""
        return questionary.path(
            message,
            default=default,
            only_directories=only_directories,
            style=self.style,
            qmark="? "
        ).ask()

    def multiselect(self, message: str, choices: List[Any]) -> List[Any]:
        """Множественный выбор"""
        return questionary.checkbox(
            message,
            choices=choices,
            style=self.style,
            qmark="? ",
            pointer="»"
        ).ask()

    def show_preview(self, theme_name: str):
        """Показать предпросмотр темы"""
        preview_theme = THEMES[theme_name]

        self.print_label(self.t('setup', 'preview_label'))

        # Создать отдельный консоль с темой для предпросмотра
        preview_console = Console(theme=preview_theme['theme'])

        preview_console.print(f"   [success]{self.t('setup', 'preview_success')}[/success]")
        preview_console.print(f"   [error]{self.t('setup', 'preview_error')}[/error]")
        preview_console.print(f"   [warning]{self.t('setup', 'preview_warning')}[/warning]")
        preview_console.print(
            f"   [key]{self.t('setup', 'preview_key')}[/key]: [value]{self.t('setup', 'preview_value')}[/value]")
        preview_console.print(f"   [highlight]{self.t('setup', 'preview_file')}[/highlight]")

        self.console.print()

    def show_info_panel(self, title: str, content: str):
        """Показать информационную панель"""
        info_color = self.theme['colors'].get('secondary', 'blue')

        panel = Panel(
            content.strip(),
            title=f"[bold]{title}[/bold]",
            border_style=info_color,
            padding=(1, 2)
        )
        self.console.print(panel)

    def show_summary(self, items: List[Tuple[str, str]]):
        """Показать сводку настроек"""
        self.print_label(self.t('setup', 'summary_title'))
        self.console.print()

        for key, value in items:
            self.print_kv(key, value)

        self.console.print()

    def wait_for_key(self, message: str = None):
        """Ждать нажатия клавиши"""
        if message is None:
            if self.language == 'ru':
                message = "Нажмите любую клавишу для продолжения..."
            else:
                message = "Press any key to continue..."

        self.console.print(f"\n[dim]   {message}[/dim]", end='')

        fd = sys.stdin.fileno()
        old_settings = termios.tcgetattr(fd)

        try:
            tty.setraw(sys.stdin.fileno())
            sys.stdin.read(1)
        finally:
            termios.tcsetattr(fd, termios.TCSADRAIN, old_settings)

        self.console.print()


class ProgressDisplay:
    """Отображение прогресса"""

    def __init__(self, theme_name: str = "arch_blue"):
        self.theme = THEMES[theme_name]
        self.console = Console(theme=self.theme['theme'])

    def show_progress_bar(self, description: str, total: int):
        """Создать прогресс-бар"""
        primary = self.theme['colors']['primary']
        success = self.theme['colors']['success']

        progress = Progress(
            TextColumn("[bold]{task.description}"),
            BarColumn(
                bar_width=None,
                style=primary,
                complete_style=success,
                finished_style=success
            ),
            TextColumn("[bold]{task.percentage:>3.0f}%[/bold]"),
            DownloadColumn(),
            TransferSpeedColumn(),
            TimeRemainingColumn(),
            console=self.console
        )

        return progress

    def show_spinner(self, text: str):
        """Показать спиннер"""
        primary = self.theme['colors']['primary']

        spinner = Spinner(
            "dots",
            text=f"[bold] {text}[/bold]",
            style=primary
        )

        return Live(spinner, console=self.console)


class TableDisplay:
    """Отображение таблиц"""

    def __init__(self, theme_name: str = "arch_blue"):
        self.theme = THEMES[theme_name]
        self.console = Console(theme=self.theme['theme'])

    def show_table(self, title: str, columns: List[str], rows: List[List[str]]):
        """Показать таблицу"""
        primary = self.theme['colors']['primary']
        secondary = self.theme['colors']['secondary']

        table = Table(
            title=f"[bold]{title}[/bold]",
            border_style=secondary,
            header_style=f"bold {primary}"
        )

        for column in columns:
            table.add_column(column)

        for row in rows:
            table.add_row(*row)

        self.console.print(table)

    def show_file_list(self, files: List[dict]):
        """Показать список файлов"""
        primary = self.theme['colors']['primary']
        secondary = self.theme['colors']['secondary']

        table = Table(
            border_style=secondary,
            header_style=f"bold {primary}",
            show_header=True,
            show_lines=False
        )

        table.add_column("#", style="dim", width=4)
        table.add_column("Name", style="bold")
        table.add_column("Size", justify="right")
        table.add_column("Status")

        for i, file in enumerate(files, 1):
            status = "🔒" if file.get('is_encrypted') else "📄"
            table.add_row(
                str(i),
                file['name'],
                file['size_formatted'],
                status
            )

        self.console.print(table)


def create_prompts(language: str = "en", theme: str = "arch_blue") -> Prompts:
    """Создать экземпляр Prompts"""
    return Prompts(language=language, theme_name=theme)


def create_progress_display(theme: str = "arch_blue") -> ProgressDisplay:
    """Создать экземпляр ProgressDisplay"""
    return ProgressDisplay(theme_name=theme)


def create_table_display(theme: str = "arch_blue") -> TableDisplay:
    """Создать экземпляр TableDisplay"""
    return TableDisplay(theme_name=theme)