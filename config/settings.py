import os
import re
import toml
import tempfile
from pathlib import Path
from typing import Optional, Dict, Any
from datetime import datetime, timedelta


# Уровни силы шифрования (число итераций PBKDF2)
ENCRYPTION_STRENGTH_ITERATIONS = {
    'standard': 100000,
    'strong': 500000,
    'maximum': 1000000,
}
DEFAULT_ITERATIONS = 100000


def _strip_none(value: Any) -> Any:
    """Рекурсивно убрать ключи со значением None (toml их не поддерживает)"""
    if isinstance(value, dict):
        return {k: _strip_none(v) for k, v in value.items() if v is not None}
    return value


def _deep_merge(base: Dict[str, Any], override: Dict[str, Any]) -> Dict[str, Any]:
    """Слияние словарей: override выигрывает, вложенные словари сливаются"""
    result = dict(base)
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(result.get(key), dict):
            result[key] = _deep_merge(result[key], value)
        else:
            result[key] = value
    return result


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
                loaded = toml.load(f)
            if not isinstance(loaded, dict):
                raise ValueError("Config root must be a TOML table")
            # Дополнить отсутствующие ключи значениями по умолчанию,
            # чтобы старые/частичные конфиги не ломали код.
            self.config = _deep_merge(self.get_default_config(), loaded)
            return True
        except Exception:
            self.config = self.get_default_config()
            return False

    def save(self) -> bool:
        """Сохранить конфигурацию (атомарно: сначала во временный файл)"""
        if not self.config_path:
            return False

        tmp_path = None
        try:
            self.config_path.parent.mkdir(parents=True, exist_ok=True)

            fd, tmp_name = tempfile.mkstemp(
                dir=str(self.config_path.parent),
                prefix='.config.',
                suffix='.tmp',
            )
            tmp_path = Path(tmp_name)
            with os.fdopen(fd, 'w', encoding='utf-8') as f:
                toml.dump(_strip_none(self.config), f)
            os.replace(tmp_path, self.config_path)
            tmp_path = None
            return True
        except Exception:
            if tmp_path is not None:
                try:
                    tmp_path.unlink()
                except Exception:
                    pass
            return False

    def get_iteration_count(self) -> int:
        """Число итераций PBKDF2: явное значение или уровень силы"""
        iterations = self.get('encryption.iterations')
        if isinstance(iterations, int) and not isinstance(iterations, bool) and iterations > 0:
            return iterations

        strength = self.get('encryption.strength')
        if isinstance(strength, str):
            mapped = ENCRYPTION_STRENGTH_ITERATIONS.get(strength.lower())
            if mapped:
                return mapped

        return DEFAULT_ITERATIONS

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
            if not isinstance(config.get(k), dict):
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

        if not isinstance(blacklist, dict) or ip not in blacklist:
            return None

        entry = blacklist.get(ip)
        if not isinstance(entry, dict):
            # Битая запись в конфиге: считаем, что блокировки нет
            return None

        until = entry.get('until')
        if until == 'permanent':
            return 'permanent'

        try:
            if isinstance(until, datetime):
                until_dt = until
            else:
                until_dt = datetime.fromisoformat(str(until))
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
        if not isinstance(blacklist, dict):
            blacklist = {}

        if not isinstance(duration, str):
            return False
        duration = duration.strip().lower()

        if duration == 'permanent':
            until = 'permanent'
        else:
            match = re.match(r'^(\d+)([smhd]|[смчд])$', duration)
            if not match:
                return False

            amount = int(match.group(1))
            if amount <= 0:
                return False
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
                        password = f.read().strip()
                    if password:
                        return password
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
