import os
import sys
import re
from pathlib import Path
from typing import Optional, Tuple


def clear_screen():
    """Полностью очистить терминал"""
    os.system('clear' if os.name != 'nt' else 'cls')


def format_size(size_bytes: int) -> str:
    """Форматировать размер в человекочитаемый вид"""
    for unit in ['B', 'KB', 'MB', 'GB', 'TB']:
        if size_bytes < 1024.0:
            return f"{size_bytes:.2f} {unit}"
        size_bytes /= 1024.0
    return f"{size_bytes:.2f} PB"


def parse_size(size_str: str) -> Optional[int]:
    """Парсить размер из строки (например, '5GB' -> байты)"""
    match = re.match(r'(\d+(?:\.\d+)?)\s*(gb|mb|kb|b|гб|мб|кб|б)?', size_str.lower())
    if not match:
        return None

    amount = float(match.group(1))
    unit = match.group(2) or 'b'

    unit_mapping = {
        'b': 1, 'б': 1,
        'kb': 1024, 'кб': 1024,
        'mb': 1024 ** 2, 'мб': 1024 ** 2,
        'gb': 1024 ** 3, 'гб': 1024 ** 3,
        'tb': 1024 ** 4, 'тб': 1024 ** 4
    }

    return int(amount * unit_mapping.get(unit, 1))


def validate_ip(ip: str) -> bool:
    """Проверить валидность IP адреса"""
    pattern = re.compile(r'^(\d{1,3}\.){3}\d{1,3}$')
    if not pattern.match(ip):
        return False

    parts = ip.split('.')
    return all(0 <= int(part) <= 255 for part in parts)


def get_file_extension(filename: str) -> str:
    """Получить расширение файла"""
    return Path(filename).suffix.lower()


def is_compressible_extension(ext: str) -> bool:
    """Проверить, сжимается ли расширение мессенджерами"""
    compressible = [
        '.mp3', '.mp4', '.avi', '.mkv', '.mov',
        '.jpg', '.jpeg', '.png', '.gif', '.bmp',
        '.webp', '.heic', '.heif'
    ]
    return ext.lower() in compressible


def get_masquerade_extensions() -> list:
    """Получить список расширений для маскировки"""
    return [
        ('.txt', '📄 Text file'),
        ('.pdf', '📕 PDF document'),
        ('.doc', '📘 Word document'),
        ('.zip', '📦 ZIP archive'),
        ('.mp3', '🎵 MP3 audio (⚠️ may compress)'),
        ('.mp4', '🎬 MP4 video (⚠️ may compress)'),
        ('.jpg', '🖼️ JPEG image (⚠️ may compress)'),
        ('.png', '🖼️ PNG image (⚠️ may compress)'),
        ('.gif', '🎞️ GIF image (⚠️ may compress)'),
        ('.dat', '💾 Data file'),
        ('.bin', '⚙️ Binary file'),
    ]


def detect_russian_layout(text: str) -> bool:
    """Определить, набран ли текст на русской раскладке"""
    russian_chars = set('йцукенгшщзхъфывапролджэячсмитьбюЙЦУКЕНГШЩЗХЪФЫВАПРОЛДЖЭЯЧСМИТЬБЮ')
    return any(char in russian_chars for char in text)


def expand_path(path: str) -> Path:
    """Развернуть путь с поддержкой ~ и переменных окружения"""
    return Path(os.path.expanduser(os.path.expandvars(path))).resolve()


def ensure_directory(path: Path) -> bool:
    """Убедиться что директория существует, создать если нет"""
    try:
        path.mkdir(parents=True, exist_ok=True)
        return True
    except Exception as e:
        print(f"Error creating directory: {e}")
        return False


def get_local_ip() -> str:
    """Получить локальный IP адрес"""
    import socket
    try:
        # Создать UDP соединение (не отправляет данные)
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except:
        return "127.0.0.1"


def truncate_string(text: str, max_length: int = 50) -> str:
    """Обрезать строку до максимальной длины"""
    if len(text) <= max_length:
        return text
    return text[:max_length - 3] + "..."


def sanitize_filename(filename: str) -> str:
    """Очистить имя файла от недопустимых символов"""
    # Удалить или заменить недопустимые символы
    invalid_chars = '<>:"/\\|?*'
    for char in invalid_chars:
        filename = filename.replace(char, '_')
    return filename


def is_encrypted_file(filepath: Path) -> bool:
    """Проверить, является ли файл зашифрованным"""
    # Проверяем расширение .enc или магические байты
    if filepath.suffix == '.enc':
        return True

    # Проверяем магические байты (первые байты файла)
    try:
        with open(filepath, 'rb') as f:
            magic = f.read(8)
            # Наша магическая последовательность для зашифрованных файлов
            return magic[:4] == b'BENC'  # BotyaraENC
    except:
        return False


def add_magic_bytes(data: bytes) -> bytes:
    """Добавить магические байты к зашифрованным данным"""
    version = b'\x01\x00'  # Версия формата
    return b'BENC' + version + data


def check_magic_bytes(data: bytes) -> Tuple[bool, bytes]:
    """Проверить и удалить магические байты"""
    if len(data) < 6:
        return False, data

    if data[:4] != b'BENC':
        return False, data

    # Проверить версию
    version = data[4:6]
    if version != b'\x01\x00':
        return False, data

    return True, data[6:]


def format_transfer_speed(bytes_per_second: float) -> str:
    """Форматировать скорость передачи"""
    return f"{format_size(int(bytes_per_second))}/s"


def calculate_eta(bytes_remaining: int, bytes_per_second: float) -> str:
    """Рассчитать оставшееся время"""
    if bytes_per_second == 0:
        return "∞"

    seconds = bytes_remaining / bytes_per_second

    if seconds < 60:
        return f"{int(seconds)}s"
    elif seconds < 3600:
        return f"{int(seconds / 60)}m {int(seconds % 60)}s"
    else:
        hours = int(seconds / 3600)
        minutes = int((seconds % 3600) / 60)
        return f"{hours}h {minutes}m"


def get_terminal_size() -> Tuple[int, int]:
    """Получить размер терминала (ширина, высота)"""
    try:
        size = os.get_terminal_size()
        return size.columns, size.lines
    except:
        return 80, 24


def validate_path(path: str) -> bool:
    """Проверить валидность пути"""
    try:
        Path(path)
        return True
    except:
        return False