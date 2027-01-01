import sys
import tty
import termios
import questionary
from questionary import Style
from rich.console import Console
from rich.panel import Panel
from rich.text import Text
from rich.theme import Theme
from rich.markup import escape as rich_escape
from rich.progress import Progress, BarColumn, TextColumn, TimeRemainingColumn
from rich.progress import DownloadColumn, TransferSpeedColumn
from rich.spinner import Spinner
from rich.live import Live
from rich.table import Table
from typing import List, Optional, Tuple, Any
from config.themes import THEMES
from config.languages import get_text
from utils.helpers import detect_russian_layout


def resolve_theme(theme_name: str):
    """(ключ, тема) с фолбэком на arch_blue для неизвестных имён из конфига"""
    if theme_name in THEMES:
        return theme_name, THEMES[theme_name]
    return "arch_blue", THEMES["arch_blue"]


class Prompts:
    def __init__(self, language: str = "en", theme_name: str = "arch_blue"):
        self.language = language
        self.theme_name, self.theme = resolve_theme(theme_name)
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
        self.console.print(f"\n[bold]{rich_escape(str(text))}[/bold]\n")

    def print_label(self, text: str):
        """Вывести метку (:: Label)"""
        primary = self.theme['colors']['primary']
        self.console.print(f"[{primary}]::[/{primary}] {rich_escape(str(text))}\n")

    def print_success(self, text: str):
        """Вывести сообщение об успехе"""
        self.console.print(f"[success]   {rich_escape(str(text))}[/success]")

    def print_error(self, text: str):
        """Вывести сообщение об ошибке"""
        self.console.print(f"[error]   {rich_escape(str(text))}[/error]")

    def print_warning(self, text: str):
        """Вывести предупреждение"""
        self.console.print(f"[warning]   {rich_escape(str(text))}[/warning]")

    def print_info(self, text: str):
        """Вывести информацию"""
        self.console.print(f"[info]   {rich_escape(str(text))}[/info]")

    def print_kv(self, key: str, value: str):
        """Вывести пару ключ-значение"""
        self.console.print(
            f"   [key]{rich_escape(str(key))}[/key]: [value]{rich_escape(str(value))}[/value]"
        )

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

    def _confirm_from_line(self, message: str, default: bool) -> bool:
        """Подтверждение чтением строки (stdin не является TTY)"""
        default_text = "Y/n" if default else "y/N"
        self.console.print(f"[bold]?[/bold]    {rich_escape(str(message))} ({default_text}) ", end='')

        while True:
            line = sys.stdin.readline()
            if not line:
                # EOF на входе (например, пустой пайп): не зацикливаться
                self.console.print("Yes" if default else "No")
                return default

            value = line.strip().lower()
            if value in ('y', 'yes'):
                self.console.print('Yes')
                return True
            if value in ('n', 'no'):
                self.console.print('No')
                return False
            if value == '':
                self.console.print("Yes" if default else "No")
                return default

            self.console.print(f"[bold]?[/bold]    ({default_text}) ", end='')

    def _confirm_auto(self, message: str, default: bool) -> Optional[bool]:
        """Подтверждение с автоматическим вводом (без Enter)"""
        # Без TTY termios недоступен — читаем обычную строку
        if not getattr(sys.stdin, 'isatty', lambda: False)():
            return self._confirm_from_line(message, default)

        default_text = "Y/n" if default else "y/N"

        # Цикл вместо рекурсии: длинная серия неверных клавиш
        # не должна приводить к RecursionError.
        while True:
            self.console.print(f"[bold]?[/bold]    {rich_escape(str(message))} ({default_text}) ", end='')

            try:
                fd = sys.stdin.fileno()
                old_settings = termios.tcgetattr(fd)
            except Exception:
                return self._confirm_from_line(message, default)

            try:
                tty.setraw(fd)
                char = sys.stdin.read(1)
            finally:
                try:
                    termios.tcsetattr(fd, termios.TCSADRAIN, old_settings)
                except Exception:
                    pass

            if not char:
                # EOF в raw-режиме: вернуть значение по умолчанию
                self.console.print("Yes" if default else "No")
                return default

            # Проверить раскладку
            if detect_russian_layout(char):
                self.console.print()
                self.print_warning(self.t('common', 'change_layout'))
                continue

            lower_char = char.lower()

            if lower_char == 'y':
                self.console.print('Yes')
                return True
            elif lower_char == 'n':
                self.console.print('No')
                return False
            elif char in ('\r', '\n', ' '):
                self.console.print("Yes" if default else "No")
                return default
            elif char == '\x03':  # Ctrl+C
                self.console.print()
                raise KeyboardInterrupt
            else:
                self.console.print()
                continue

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
        _, preview_theme = resolve_theme(theme_name)

        self.print_label(self.t('setup', 'preview_label'))

        # Создать отдельный консоль с темой для предпросмотра
        preview_console = Console(theme=preview_theme['theme'])

        # Переведённые строки — обычный текст, экранируем разметку
        # (например, "[1] ★ ..." в preview_file не должна трактоваться
        # как Rich-тег стиля).
        preview_console.print(f"   [success]{rich_escape(self.t('setup', 'preview_success'))}[/success]")
        preview_console.print(f"   [error]{rich_escape(self.t('setup', 'preview_error'))}[/error]")
        preview_console.print(f"   [warning]{rich_escape(self.t('setup', 'preview_warning'))}[/warning]")
        preview_console.print(
            f"   [key]{rich_escape(self.t('setup', 'preview_key'))}[/key]: "
            f"[value]{rich_escape(self.t('setup', 'preview_value'))}[/value]")
        preview_console.print(f"   [highlight]{rich_escape(self.t('setup', 'preview_file'))}[/highlight]")

        self.console.print()

    def show_info_panel(self, title: str, content: str):
        """Показать информационную панель"""
        info_color = self.theme['colors'].get('secondary', 'blue')

        panel = Panel(
            Text(str(content).strip()),
            title=Text(str(title), style='bold'),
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

        self.console.print(f"\n[dim]   {rich_escape(str(message))}[/dim]", end='')

        # stdin не TTY (пайп/редирект): termios недоступен, просто продолжаем
        if not getattr(sys.stdin, 'isatty', lambda: False)():
            self.console.print()
            return

        try:
            fd = sys.stdin.fileno()
            old_settings = termios.tcgetattr(fd)
        except Exception:
            self.console.print()
            return

        try:
            tty.setraw(fd)
            sys.stdin.read(1)
        finally:
            try:
                termios.tcsetattr(fd, termios.TCSADRAIN, old_settings)
            except Exception:
                pass

        self.console.print()


class ProgressDisplay:
    """Отображение прогресса"""

    def __init__(self, theme_name: str = "arch_blue"):
        self.theme_name, self.theme = resolve_theme(theme_name)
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
        self.theme_name, self.theme = resolve_theme(theme_name)
        self.console = Console(theme=self.theme['theme'])

    def show_table(self, title: str, columns: List[str], rows: List[List[str]]):
        """Показать таблицу"""
        primary = self.theme['colors']['primary']
        secondary = self.theme['colors']['secondary']

        table = Table(
            title=Text(str(title), style='bold'),
            border_style=secondary,
            header_style=f"bold {primary}"
        )

        for column in columns:
            table.add_column(str(column))

        for row in rows:
            # Text(...) исключает трактовку значений как Rich-разметки
            table.add_row(*[Text(str(cell)) for cell in row])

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
                Text(str(file['name'])),
                Text(str(file['size_formatted'])),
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