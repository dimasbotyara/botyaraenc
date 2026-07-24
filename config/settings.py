import os
import re
import toml
from pathlib import Path
from typing import Optional, Dict, Any
from datetime import datetime, timedelta


class Settings:
    def __init__(self):
        self.config: Dict[str, Any] = {}
        self.config_path: Optional[Path] = None

    def get_default_config(self) -> Dict[str, Any]:
        """Конфигурация по умолчанию"""
        return {
            "language": "en",
            "theme": "arch_blue",
            "encryption": {
                "show_sha256": "ask"
            },
            "paths": {
                "config_dir": None,
                "files_dir": None
            },
            "network": {
                "nickname": "Anonymous",
                "max_file_size": 5368709120,
                "blacklist": {}
            },
            "first_run": True
        }

    def load(self, config_path: Path) -> bool:
        """Загрузить конфигурацию"""
        self.config_path = config_path

        if not config_path.exists():
            self.config = self.get_default_config()
            return False

        try:
            with open(config_path, 'r', encoding='utf-8') as f:
                self.config = toml.load(f)
            return True
        except Exception:
            self.config = self.get_default_config()
            return False

    def save(self) -> bool:
        """Сохранить конфигурацию"""
        if not self.config_path:
            return False

        try:
            self.config_path.parent.mkdir(parents=True, exist_ok=True)

            with open(self.config_path, 'w', encoding='utf-8') as f:
                toml.dump(self.config, f)
            return True
        except Exception:
            return False

    def get(self, key: str, default: Any = None) -> Any:
        """Получить значение"""
        keys = key.split('.')
        value = self.config

        for k in keys:
            if isinstance(value, dict):
                value = value.get(k)
            else:
                return default

        return value if value is not None else default

    def set(self, key: str, value: Any):
        """Установить значение"""
        keys = key.split('.')
        config = self.config

        for k in keys[:-1]:
            if k not in config:
                config[k] = {}
            config = config[k]

        config[keys[-1]] = value

    def get_config_dir_options(self) -> list:
        """Варианты директорий для конфига"""
        home = Path.home()
        script_dir = Path(__file__).parent.parent.resolve()

        xdg_config = os.environ.get('XDG_CONFIG_HOME')
        if xdg_config:
            xdg_path = Path(xdg_config) / 'botyaraenc'
        else:
            xdg_path = home / '.config' / 'botyaraenc'

        return [
            ('xdg', str(xdg_path)),
            ('script', str(script_dir)),
            ('home', str(home / '.botyaraenc')),
            ('custom', None)
        ]

    def get_files_dir_options(self) -> list:
        """Варианты директорий для файлов"""
        home = Path.home()
        script_dir = Path(__file__).parent.parent.resolve()

        xdg_docs = os.environ.get('XDG_DOCUMENTS_DIR')
        if xdg_docs:
            xdg_path = Path(xdg_docs) / 'botyaraenc'
        else:
            xdg_path = home / 'Documents' / 'botyaraenc'

        downloads = home / 'Downloads' / 'botyaraenc'

        return [
            ('xdg', str(xdg_path)),
            ('script', str(script_dir / 'encrypted_files')),
            ('downloads', str(downloads)),
            ('custom', None)
        ]

    def check_blacklist(self, ip: str) -> Any:
        """Проверить IP в чёрном списке"""
        blacklist = self.get('network.blacklist', {})

        if ip not in blacklist:
            return None

        until = blacklist[ip].get('until')
        if until == 'permanent':
            return 'permanent'

        try:
            until_dt = datetime.fromisoformat(until)
            if datetime.now() < until_dt:
                return until_dt
            else:
                del blacklist[ip]
                self.set('network.blacklist', blacklist)
                self.save()
                return None
        except Exception:
            return None

    def add_to_blacklist(self, ip: str, duration: str) -> bool:
        """Добавить IP в чёрный список"""
        blacklist = self.get('network.blacklist', {})

        if duration == 'permanent':
            until = 'permanent'
        else:
            match = re.match(r'(\d+)([smhd]|[смчд])', duration.lower())
            if not match:
                return False

            amount = int(match.group(1))
            unit = match.group(2)

            unit_mapping = {
                's': 'seconds', 'с': 'seconds',
                'm': 'minutes', 'м': 'minutes',
                'h': 'hours', 'ч': 'hours',
                'd': 'days', 'д': 'days'
            }

            delta_kwargs = {unit_mapping[unit]: amount}
            until_dt = datetime.now() + timedelta(**delta_kwargs)
            until = until_dt.isoformat()

        blacklist[ip] = {
            'until': until,
            'added_at': datetime.now().isoformat()
        }

        self.set('network.blacklist', blacklist)
        return self.save()

    def get_default_password(self) -> str:
        """Получить пароль по умолчанию"""
        if self.config_path:
            password_file = self.config_path.parent / '.default_password'
            if password_file.exists():
                try:
                    with open(password_file, 'r', encoding='utf-8') as f:
                        return f.read().strip()
                except Exception:
                    pass

        return "dimasbotyara"

    def set_default_password(self, password: Optional[str]):
        """Установить пароль по умолчанию"""
        if not self.config_path:
            return

        password_file = self.config_path.parent / '.default_password'

        if password:
            password_file.parent.mkdir(parents=True, exist_ok=True)
            with open(password_file, 'w', encoding='utf-8') as f:
                f.write(password)
        else:
            if password_file.exists():
                password_file.unlink()


settings = Settings()
