import os
import shutil
from pathlib import Path
from typing import Optional, Tuple, List
from utils.helpers import (
    format_size, get_file_extension, is_compressible_extension,
    sanitize_filename, is_encrypted_file, add_magic_bytes, check_magic_bytes
)


class FileHandler:
    def __init__(self, default_directory: Path = None):
        self.default_directory = default_directory or Path.cwd()

    def get_file_info(self, filepath: Path) -> dict:
        """Получить информацию о файле"""
        if not filepath.exists():
            return None

        stat = filepath.stat()

        return {
            'name': filepath.name,
            'path': str(filepath),
            'size': stat.st_size,
            'size_formatted': format_size(stat.st_size),
            'extension': get_file_extension(filepath.name),
            'is_encrypted': is_encrypted_file(filepath),
            'modified': stat.st_mtime
        }

    def prepare_output_path(self, input_path: Path, output_dir: Path = None,
                            extension: str = '.enc', masquerade: str = None) -> Path:
        """Подготовить путь для выходного файла"""
        if output_dir is None:
            output_dir = self.default_directory

        # Создать директорию если не существует
        output_dir.mkdir(parents=True, exist_ok=True)

        # Определить имя файла
        if masquerade:
            # Маскировка под другое расширение
            base_name = input_path.stem
            output_name = f"{base_name}{masquerade}"
        else:
            # Стандартное расширение .enc
            output_name = f"{input_path.name}{extension}"

        # Санитизация имени файла
        output_name = sanitize_filename(output_name)

        output_path = output_dir / output_name

        # Если файл существует, добавить номер
        counter = 1
        while output_path.exists():
            if masquerade:
                name_without_ext = Path(output_name).stem
                output_name = f"{name_without_ext}_{counter}{masquerade}"
            else:
                name_without_ext = output_name.replace(extension, '')
                output_name = f"{name_without_ext}_{counter}{extension}"

            output_path = output_dir / output_name
            counter += 1

        return output_path

    def check_file_size(self, filepath: Path, max_size: int) -> Tuple[bool, Optional[str]]:
        """Проверить размер файла"""
        if not filepath.exists():
            return False, "File not found"

        file_size = filepath.stat().st_size

        if max_size > 0 and file_size > max_size:
            return False, f"File too large: {format_size(file_size)} (max: {format_size(max_size)})"

        return True, None

    def is_compressible(self, filepath: Path) -> bool:
        """Проверить, может ли файл быть сжат мессенджерами"""
        ext = get_file_extension(filepath.name)
        return is_compressible_extension(ext)

    def get_decrypted_name(self, encrypted_path: Path) -> str:
        """Получить имя для расшифрованного файла"""
        name = encrypted_path.name

        # Убрать расширение .enc если есть
        if name.endswith('.enc'):
            return name[:-4]

        # Иначе добавить _decrypted
        stem = encrypted_path.stem
        ext = encrypted_path.suffix
        return f"{stem}_decrypted{ext}"

    def copy_file(self, source: Path, destination: Path,
                  progress_callback=None) -> bool:
        """Копировать файл с прогрессом"""
        try:
            file_size = source.stat().st_size
            bytes_copied = 0
            chunk_size = 64 * 1024  # 64 KB

            with open(source, 'rb') as src, open(destination, 'wb') as dst:
                while True:
                    chunk = src.read(chunk_size)
                    if not chunk:
                        break

                    dst.write(chunk)
                    bytes_copied += len(chunk)

                    if progress_callback:
                        progress = min(100, int((bytes_copied / file_size) * 100))
                        progress_callback(progress, bytes_copied, file_size)

            return True
        except Exception as e:
            return False

    def delete_file(self, filepath: Path) -> bool:
        """Удалить файл"""
        try:
            if filepath.exists():
                filepath.unlink()
                return True
            return False
        except:
            return False

    def find_files(self, directory: Path, pattern: str = "*",
                   recursive: bool = False) -> List[Path]:
        """Найти файлы в директории"""
        if not directory.exists():
            return []

        if recursive:
            return list(directory.rglob(pattern))
        else:
            return list(directory.glob(pattern))

    def get_encrypted_files(self, directory: Path = None) -> List[Path]:
        """Получить список зашифрованных файлов в директории"""
        if directory is None:
            directory = self.default_directory

        if not directory.exists():
            return []

        encrypted_files = []

        for filepath in directory.iterdir():
            if filepath.is_file() and is_encrypted_file(filepath):
                encrypted_files.append(filepath)

        return encrypted_files

    def validate_path(self, path_str: str) -> Tuple[bool, Optional[Path]]:
        """Валидировать путь"""
        try:
            path = Path(path_str).expanduser().resolve()
            return True, path
        except:
            return False, None

    def ensure_directory_exists(self, directory: Path) -> bool:
        """Убедиться что директория существует"""
        try:
            directory.mkdir(parents=True, exist_ok=True)
            return True
        except:
            return False


def get_file_handler() -> FileHandler:
    """Получить экземпляр FileHandler с настройками из конфига"""
    from config.settings import settings

    files_dir = settings.get('paths.files_dir')
    if files_dir:
        default_dir = Path(files_dir)
    else:
        default_dir = Path.cwd()

    return FileHandler(default_directory=default_dir)