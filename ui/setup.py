import os
from pathlib import Path
from typing import Optional, Dict, Any
from rich.console import Console
from config.themes import THEMES, get_theme_list
from config.languages import get_text
from config.settings import Settings, settings as global_settings
from ui.prompts import Prompts, create_prompts
from utils.helpers import clear_screen, expand_path, ensure_directory, format_size


class SetupWizard:
    def __init__(self, settings_obj=None):
        self.console = Console()
        # Работаем с тем же объектом настроек, что и всё приложение
        # (по умолчанию — глобальный singleton). Отдельный экземпляр
        # приводил к тому, что сохранённый конфиг не был виден
        # глобальному settings, и наоборот.
        self.settings = settings_obj if settings_obj is not None else global_settings
        self.result: Dict[str, Any] = {}
        self.prompts = create_prompts("en", "arch_blue")

    def run(self) -> Optional[Settings]:
        """Запустить мастер настройки"""
        try:
            # 1. Язык
            language = self._step_language()
            if language is None:
                return None
            self.result['language'] = language
            self.prompts = create_prompts(language, "arch_blue")

            # 2. Тема
            theme = self._step_theme()
            if theme is None:
                return None
            self.result['theme'] = theme
            self.prompts = create_prompts(language, theme)

            # 3. SHA256
            sha256 = self._step_sha256()
            if sha256 is None:
                return None
            self.result['show_sha256'] = sha256

            # 4. Пароль по умолчанию
            default_password = self._step_default_password()
            if default_password == "__CANCEL__":
                return None
            self.result['default_password'] = default_password

            # 5. Директория конфига
            config_dir = self._step_config_directory()
            if config_dir is None:
                return None
            self.result['config_dir'] = config_dir

            # 6. Директория файлов
            files_dir = self._step_files_directory()
            if files_dir is None:
                return None
            self.result['files_dir'] = files_dir

            # 7. Максимальный размер файла
            max_size = self._step_max_file_size()
            if max_size is None:
                return None
            self.result['max_file_size'] = max_size

            # 8. Сетевой ник
            nickname = self._step_nickname()
            if nickname == "__CANCEL__":
                return None
            self.result['nickname'] = nickname

            # 9. Сводка
            confirmed = self._step_summary()
            if not confirmed:
                return None

            return self._save_config()

        except KeyboardInterrupt:
            self.console.print()
            self.prompts.print_error(self.prompts.t('setup', 'cancelled'))
            return None

    def _step_language(self) -> Optional[str]:
        """Выбор языка"""
        self.console.print()

        primary = THEMES["arch_blue"]["colors"]["primary"]
        self.console.print(f"[{primary}]::[/{primary}] Select language / Выберите язык\n")

        choices_data = [
            {"name": "   English", "value": "en"},
            {"name": "   Русский", "value": "ru"}
        ]

        result = self.prompts.select(
            "",
            choices=[c["name"] for c in choices_data],
            default=choices_data[0]["name"]
        )

        if result is None:
            return None

        for c in choices_data:
            if c["name"] == result:
                return c["value"]

        return "en"

    def _step_theme(self) -> Optional[str]:
        """Выбор темы"""
        self.console.print()
        self.prompts.print_label(self.prompts.t('setup', 'theme_prompt'))

        theme_list = get_theme_list()
        theme_names = [t[1] for t in theme_list]
        theme_keys = [t[0] for t in theme_list]

        result = self.prompts.select(
            "",
            choices=theme_names,
            default=theme_names[0]
        )

        if result is None:
            return None

        idx = theme_names.index(result)
        selected_key = theme_keys[idx]

        self.prompts.show_preview(selected_key)

        return selected_key

    def _step_sha256(self) -> Optional[str]:
        """SHA256 отображение"""
        self.prompts.print_label(self.prompts.t('setup', 'sha256_output_prompt'))

        choices_data = [
            {"name": self.prompts.t('setup', 'sha256_yes'), "value": "always"},
            {"name": self.prompts.t('setup', 'sha256_no'), "value": "never"},
            {"name": self.prompts.t('setup', 'sha256_ask'), "value": "ask"},
            {"name": self.prompts.t('setup', 'sha256_info_button'), "value": "info"},
        ]

        while True:
            result = self.prompts.select(
                "",
                choices=[c["name"] for c in choices_data],
                default=choices_data[0]["name"]
            )

            if result is None:
                return None

            for c in choices_data:
                if c["name"] == result:
                    if c["value"] == "info":
                        self.console.print()
                        self.prompts.show_info_panel(
                            "SHA256",
                            self.prompts.t('setup', 'sha256_explanation')
                        )
                        self.console.print()
                        break
                    else:
                        return c["value"]

    def _step_default_password(self) -> Optional[str]:
        """Пароль по умолчанию"""
        self.prompts.print_label(self.prompts.t('setup', 'default_password_prompt'))
        self.console.print(f"   [dim]{self.prompts.t('setup', 'default_password_info')}[/dim]")
        self.console.print()

        choices_data = [
            {"name": self.prompts.t('setup', 'default_password_no'), "value": "no"},
            {"name": self.prompts.t('setup', 'default_password_yes'), "value": "yes"},
        ]

        result = self.prompts.select(
            "",
            choices=[c["name"] for c in choices_data],
            default=choices_data[0]["name"]
        )

        if result is None:
            return "__CANCEL__"

        for c in choices_data:
            if c["name"] == result:
                if c["value"] == "no":
                    return None
                break

        while True:
            password = self.prompts.text_input(
                self.prompts.t('setup', 'default_password_input'),
                password=True
            )

            if password is None:
                return "__CANCEL__"

            if not password.strip():
                continue

            confirm = self.prompts.text_input(
                self.prompts.t('setup', 'default_password_confirm'),
                password=True
            )

            if confirm is None:
                return "__CANCEL__"

            if password == confirm:
                return password
            else:
                self.prompts.print_error(self.prompts.t('setup', 'password_mismatch'))
                self.console.print()

    def _ask_custom_directory(self) -> Optional[str]:
        """Запросить custom-директорию, не принимая пустой ввод"""
        while True:
            custom_path = self.prompts.path_input(
                self.prompts.t('setup', 'custom_path_input'),
                only_directories=True
            )
            if custom_path is None:
                return None
            if not str(custom_path).strip():
                # Пустая строка в expand_path() превращалась в cwd
                if self.prompts.language == 'ru':
                    self.prompts.print_error("Неверный путь")
                else:
                    self.prompts.print_error("Invalid path")
                continue
            return str(expand_path(custom_path))

    def _step_config_directory(self) -> Optional[str]:
        """Директория конфига"""
        self.prompts.print_label(self.prompts.t('setup', 'config_path_prompt'))

        options = self.settings.get_config_dir_options()

        choices_names = []
        choices_data = []

        for key, path in options:
            if key == 'xdg':
                name = f"{self.prompts.t('setup', 'config_xdg')} ({path})"
            elif key == 'script':
                name = f"{self.prompts.t('setup', 'config_script')} ({path})"
            elif key == 'home':
                name = f"{self.prompts.t('setup', 'config_home')} ({path})"
            elif key == 'custom':
                name = self.prompts.t('setup', 'config_custom')
            else:
                name = path

            choices_names.append(name)
            choices_data.append({"name": name, "key": key, "path": path})

        result = self.prompts.select("", choices=choices_names, default=choices_names[0])

        if result is None:
            return None

        for c in choices_data:
            if c["name"] == result:
                if c["key"] == "custom":
                    return self._ask_custom_directory()
                else:
                    return c["path"]

        return None

    def _step_files_directory(self) -> Optional[str]:
        """Директория для файлов"""
        self.prompts.print_label(self.prompts.t('setup', 'files_path_prompt'))

        options = self.settings.get_files_dir_options()

        choices_names = []
        choices_data = []

        for key, path in options:
            if key == 'xdg':
                name = f"{self.prompts.t('setup', 'files_xdg')} ({path})"
            elif key == 'script':
                name = f"{self.prompts.t('setup', 'files_script')} ({path})"
            elif key == 'downloads':
                name = f"{self.prompts.t('setup', 'files_downloads')} ({path})"
            elif key == 'custom':
                name = self.prompts.t('setup', 'files_custom')
            else:
                name = path

            choices_names.append(name)
            choices_data.append({"name": name, "key": key, "path": path})

        result = self.prompts.select("", choices=choices_names, default=choices_names[0])

        if result is None:
            return None

        for c in choices_data:
            if c["name"] == result:
                if c["key"] == "custom":
                    return self._ask_custom_directory()
                else:
                    return c["path"]

        return None

    def _step_max_file_size(self) -> Optional[int]:
        """Максимальный размер файла"""
        self.prompts.print_label(self.prompts.t('setup', 'max_file_size_prompt'))

        choices_data = [
            {"name": self.prompts.t('setup', 'max_file_size_1gb'), "value": 1 * 1024**3},
            {"name": self.prompts.t('setup', 'max_file_size_5gb'), "value": 5 * 1024**3},
            {"name": self.prompts.t('setup', 'max_file_size_10gb'), "value": 10 * 1024**3},
            {"name": self.prompts.t('setup', 'max_file_size_unlimited'), "value": 0},
            {"name": self.prompts.t('setup', 'max_file_size_custom'), "value": -1},
        ]

        result = self.prompts.select(
            "",
            choices=[c["name"] for c in choices_data],
            default=choices_data[1]["name"]
        )

        if result is None:
            return None

        for c in choices_data:
            if c["name"] == result:
                if c["value"] == -1:
                    # Цикл вместо рекурсии; отрицательный/нулевой размер
                    # недопустим (0 зарезервирован под "Unlimited" выше).
                    while True:
                        custom_size = self.prompts.text_input(
                            self.prompts.t('setup', 'custom_size_input')
                        )
                        if custom_size is None:
                            return None
                        try:
                            import math
                            size_gb = float(str(custom_size).replace(',', '.'))
                            if not math.isfinite(size_gb) or size_gb <= 0:
                                raise ValueError("size must be positive")
                            size_bytes = int(size_gb * 1024**3)
                            if size_bytes <= 0:
                                raise ValueError("size must be positive")
                            return size_bytes
                        except ValueError:
                            self.prompts.print_error("Invalid number")
                else:
                    return c["value"]

        return 5 * 1024**3

    def _step_nickname(self) -> Optional[str]:
        """Сетевой ник"""
        self.prompts.print_label(self.prompts.t('setup', 'network_nickname_prompt'))

        choices_data = [
            {"name": self.prompts.t('setup', 'network_nickname_input'), "value": "input"},
            {"name": self.prompts.t('setup', 'network_nickname_skip'), "value": "skip"},
        ]

        result = self.prompts.select(
            "",
            choices=[c["name"] for c in choices_data],
            default=choices_data[0]["name"]
        )

        if result is None:
            return "__CANCEL__"

        for c in choices_data:
            if c["name"] == result:
                if c["value"] == "skip":
                    lang = self.result.get('language', 'en')
                    return "Аноним" if lang == 'ru' else "Anonymous"
                break

        nickname = self.prompts.text_input(
            self.prompts.t('setup', 'network_nickname_input'),
            default=""
        )

        if nickname is None:
            return "__CANCEL__"

        if not nickname.strip():
            lang = self.result.get('language', 'en')
            return "Аноним" if lang == 'ru' else "Anonymous"

        return nickname.strip()

    def _step_summary(self) -> bool:
        """Сводка и подтверждение"""
        self.console.print()

        lang = self.result.get('language', 'en')
        theme_key = self.result.get('theme', 'arch_blue')
        theme_name = THEMES[theme_key]['name']

        lang_names = {'en': 'English', 'ru': 'Русский'}
        lang_str = lang_names.get(lang, lang)

        sha256_options = {
            'always': self.prompts.t('setup', 'sha256_yes'),
            'never': self.prompts.t('setup', 'sha256_no'),
            'ask': self.prompts.t('setup', 'sha256_ask')
        }
        sha256_str = sha256_options.get(self.result.get('show_sha256', 'ask'))

        has_password = self.result.get('default_password') is not None
        password_str = (
            self.prompts.t('setup', 'summary_password_set') if has_password
            else self.prompts.t('setup', 'summary_password_not_set')
        )

        max_size = self.result.get('max_file_size', 5 * 1024**3)
        if max_size == 0:
            max_size_str = "Unlimited" if lang == 'en' else "Без ограничений"
        else:
            max_size_str = format_size(max_size)

        items = [
            (self.prompts.t('setup', 'summary_language'), lang_str),
            (self.prompts.t('setup', 'summary_theme'), theme_name),
            (self.prompts.t('setup', 'summary_sha256'), sha256_str),
            (self.prompts.t('setup', 'summary_default_password'), password_str),
            (self.prompts.t('setup', 'summary_config_dir'), self.result.get('config_dir', '')),
            (self.prompts.t('setup', 'summary_files_dir'), self.result.get('files_dir', '')),
            (self.prompts.t('setup', 'summary_max_size'), max_size_str),
            (self.prompts.t('setup', 'summary_nickname'), self.result.get('nickname', 'Anonymous')),
        ]

        self.prompts.show_summary(items)

        confirmed = self.prompts.confirm(
            self.prompts.t('setup', 'save_confirm'),
            default=True,
            auto_enter=True
        )

        if confirmed is None or not confirmed:
            self.prompts.print_error(f"   {self.prompts.t('setup', 'cancelled')}")
            return False

        return True

    def _save_config(self) -> Optional[Settings]:
        """Сохранить конфигурацию"""
        try:
            config_dir = Path(self.result['config_dir'])
            ensure_directory(config_dir)

            config_path = config_dir / 'config.toml'
            self.settings.config_path = config_path

            self.settings.config = {
                'language': self.result['language'],
                'theme': self.result['theme'],
                'encryption': {
                    'show_sha256': self.result['show_sha256']
                },
                'paths': {
                    'config_dir': self.result['config_dir'],
                    'files_dir': self.result['files_dir']
                },
                'network': {
                    'nickname': self.result['nickname'],
                    'max_file_size': self.result['max_file_size'],
                    'blacklist': {}
                },
                'first_run': False
            }

            if self.settings.save():
                files_dir = Path(self.result['files_dir'])
                ensure_directory(files_dir)

                if self.result.get('default_password'):
                    self.settings.set_default_password(self.result['default_password'])
                else:
                    self.settings.set_default_password("dimasbotyara")

                self.console.print()
                self.prompts.print_success(self.prompts.t('setup', 'saved'))

                return self.settings
            else:
                self.prompts.print_error(self.prompts.t('setup', 'error'))
                return None

        except Exception as e:
            self.prompts.print_error(f"{self.prompts.t('setup', 'error')} {str(e)}")
            return None


def find_existing_config() -> Optional[Path]:
    """Найти существующий конфиг"""
    # Явное переопределение: полезно при custom-директории конфига,
    # иначе приложение не сможет найти конфиг на следующем запуске.
    env_config = os.environ.get('BOTYARAENC_CONFIG')
    if env_config:
        env_path = Path(env_config).expanduser()
        if env_path.is_dir():
            env_path = env_path / 'config.toml'
        if env_path.exists():
            return env_path

    possible_paths = []

    xdg_config = os.environ.get('XDG_CONFIG_HOME')
    if xdg_config:
        possible_paths.append(Path(xdg_config) / 'botyaraenc' / 'config.toml')
    else:
        possible_paths.append(Path.home() / '.config' / 'botyaraenc' / 'config.toml')

    possible_paths.append(Path.home() / '.botyaraenc' / 'config.toml')

    script_dir = Path(__file__).parent.parent.resolve()
    possible_paths.append(script_dir / 'config.toml')

    # Конфиг из текущей рабочей директории (если отличается от script_dir)
    cwd_config = Path.cwd() / 'config.toml'
    if cwd_config not in possible_paths:
        possible_paths.append(cwd_config)

    for path in possible_paths:
        if path.exists():
            return path

    return None


def run_setup() -> Optional[Settings]:
    """Запустить мастер настройки"""
    wizard = SetupWizard()
    return wizard.run()
