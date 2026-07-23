import os
import hashlib
import base64
from pathlib import Path
from typing import Optional, Tuple
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC
from cryptography.hazmat.backends import default_backend
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes


class Crypto:
    def __init__(self, iterations: int = 100000):
        self.iterations = iterations
        self.backend = default_backend()

    def derive_key(self, password: str, salt: bytes) -> bytes:
        """Получить ключ из пароля используя PBKDF2HMAC"""
        kdf = PBKDF2HMAC(
            algorithm=hashes.SHA256(),
            length=32,
            salt=salt,
            iterations=self.iterations,
            backend=self.backend
        )
        return kdf.derive(password.encode('utf-8'))

    def encrypt_text(self, text: str, password: str) -> str:
        """Зашифровать текст"""
        # Генерировать соль
        salt = os.urandom(16)

        # Получить ключ
        key = self.derive_key(password, salt)

        # Генерировать IV
        iv = os.urandom(16)

        # Создать шифр
        cipher = Cipher(
            algorithms.AES(key),
            modes.CBC(iv),
            backend=self.backend
        )
        encryptor = cipher.encryptor()

        # Дополнить текст до кратности 16 байт
        text_bytes = text.encode('utf-8')
        padding_length = 16 - (len(text_bytes) % 16)
        padded_text = text_bytes + bytes([padding_length] * padding_length)

        # Зашифровать
        encrypted = encryptor.update(padded_text) + encryptor.finalize()

        # Объединить соль + IV + зашифрованные данные
        result = salt + iv + encrypted

        # Кодировать в base64
        return base64.b64encode(result).decode('utf-8')

    def decrypt_text(self, encrypted_text: str, password: str) -> Optional[str]:
        """Расшифровать текст"""
        try:
            # Декодировать из base64
            data = base64.b64decode(encrypted_text)

            # Извлечь соль, IV и зашифрованные данные
            salt = data[:16]
            iv = data[16:32]
            encrypted = data[32:]

            # Получить ключ
            key = self.derive_key(password, salt)

            # Создать шифр
            cipher = Cipher(
                algorithms.AES(key),
                modes.CBC(iv),
                backend=self.backend
            )
            decryptor = cipher.decryptor()

            # Расшифровать
            decrypted_padded = decryptor.update(encrypted) + decryptor.finalize()

            # Убрать дополнение
            padding_length = decrypted_padded[-1]

            # Проверить корректность padding
            if padding_length > 16 or padding_length == 0:
                return None

            if not all(b == padding_length for b in decrypted_padded[-padding_length:]):
                return None

            decrypted = decrypted_padded[:-padding_length]

            return decrypted.decode('utf-8')
        except Exception:
            return None

    def encrypt_file(self, input_path: Path, output_path: Path,
                     password: str, progress_callback=None) -> Tuple[bool, Optional[str]]:
        """Зашифровать файл"""
        try:
            # Проверить существование файла
            if not input_path.exists():
                return False, "File not found"

            # Генерировать соль
            salt = os.urandom(16)

            # Получить ключ
            key = self.derive_key(password, salt)

            # Генерировать IV
            iv = os.urandom(16)

            # Создать шифр
            cipher = Cipher(
                algorithms.AES(key),
                modes.CBC(iv),
                backend=self.backend
            )
            encryptor = cipher.encryptor()

            # Получить размер файла
            file_size = input_path.stat().st_size

            # Записать заголовок и данные
            with open(output_path, 'wb') as out_file:
                # Магические байты
                out_file.write(b'BENC')
                out_file.write(b'\x01\x00')  # Версия

                # Соль и IV
                out_file.write(salt)
                out_file.write(iv)

                # Размер оригинального файла
                out_file.write(file_size.to_bytes(8, byteorder='big'))

                # Оригинальное имя файла
                original_name = input_path.name.encode('utf-8')
                name_length = len(original_name)
                out_file.write(name_length.to_bytes(2, byteorder='big'))
                out_file.write(original_name)

                # Шифровать файл по частям
                bytes_processed = 0
                chunk_size = 64 * 1024  # 64 KB

                with open(input_path, 'rb') as in_file:
                    while True:
                        chunk = in_file.read(chunk_size)
                        if not chunk:
                            break

                        bytes_processed += len(chunk)

                        # Дополнить последний блок
                        if bytes_processed >= file_size:
                            padding_length = 16 - (len(chunk) % 16)
                            if padding_length == 0:
                                padding_length = 16
                            chunk += bytes([padding_length] * padding_length)
                        elif len(chunk) % 16 != 0:
                            padding_length = 16 - (len(chunk) % 16)
                            chunk += bytes([padding_length] * padding_length)

                        # Зашифровать чанк
                        encrypted_chunk = encryptor.update(chunk)
                        out_file.write(encrypted_chunk)

                        # Callback для прогресса
                        if progress_callback:
                            progress = min(100, int((bytes_processed / file_size) * 100))
                            progress_callback(progress, bytes_processed, file_size)

                # Финализировать
                final_data = encryptor.finalize()
                if final_data:
                    out_file.write(final_data)

            # Вычислить SHA256 хеш
            sha256_hash = self.calculate_file_hash(output_path)

            return True, sha256_hash

        except Exception as e:
            # Удалить неполный файл при ошибке
            if output_path.exists():
                try:
                    output_path.unlink()
                except:
                    pass
            return False, str(e)

    def decrypt_file(self, input_path: Path, output_path: Path,
                     password: str, progress_callback=None) -> Tuple[bool, Optional[str]]:
        """Расшифровать файл"""
        try:
            # Проверить существование файла
            if not input_path.exists():
                return False, "File not found"

            with open(input_path, 'rb') as in_file:
                # Проверить магические байты
                magic = in_file.read(4)
                if magic != b'BENC':
                    return False, "Not a valid encrypted file"

                # Проверить версию
                version = in_file.read(2)
                if version != b'\x01\x00':
                    return False, "Unsupported file version"

                # Прочитать соль и IV
                salt = in_file.read(16)
                iv = in_file.read(16)

                # Прочитать размер оригинального файла
                original_size = int.from_bytes(in_file.read(8), byteorder='big')

                # Прочитать оригинальное имя файла
                name_length = int.from_bytes(in_file.read(2), byteorder='big')
                original_name = in_file.read(name_length).decode('utf-8')

                # Получить ключ
                key = self.derive_key(password, salt)

                # Создать шифр
                cipher = Cipher(
                    algorithms.AES(key),
                    modes.CBC(iv),
                    backend=self.backend
                )
                decryptor = cipher.decryptor()

                # Если output_path — директория, использовать оригинальное имя
                if output_path.is_dir():
                    output_path = output_path / original_name

                # Расшифровать файл по частям
                bytes_written = 0
                chunk_size = 64 * 1024  # 64 KB

                with open(output_path, 'wb') as out_file:
                    while True:
                        chunk = in_file.read(chunk_size)
                        if not chunk:
                            break

                        # Расшифровать чанк
                        decrypted_chunk = decryptor.update(chunk)

                        # Записать только необходимое количество байт
                        remaining = original_size - bytes_written
                        to_write = min(len(decrypted_chunk), remaining)

                        if to_write > 0:
                            out_file.write(decrypted_chunk[:to_write])
                            bytes_written += to_write

                        # Callback для прогресса
                        if progress_callback:
                            progress = min(100, int((bytes_written / original_size) * 100))
                            progress_callback(progress, bytes_written, original_size)

                        if bytes_written >= original_size:
                            break

                    # Финализировать
                    try:
                        final_data = decryptor.finalize()
                        remaining = original_size - bytes_written
                        if final_data and remaining > 0:
                            to_write = min(len(final_data), remaining)
                            out_file.write(final_data[:to_write])
                    except Exception:
                        # Ошибка финализации — неверный пароль
                        pass

            # Проверить что файл записан полностью
            if output_path.exists():
                actual_size = output_path.stat().st_size
                if actual_size == 0:
                    output_path.unlink()
                    return False, "Wrong password or corrupted file"

            return True, str(output_path)

        except Exception as e:
            # Удалить частично расшифрованный файл при ошибке
            if output_path.exists():
                try:
                    output_path.unlink()
                except:
                    pass
            return False, str(e)

    def calculate_file_hash(self, filepath: Path) -> str:
        """Вычислить SHA256 хеш файла"""
        sha256 = hashlib.sha256()

        with open(filepath, 'rb') as f:
            while True:
                chunk = f.read(8192)
                if not chunk:
                    break
                sha256.update(chunk)

        return sha256.hexdigest()

    def calculate_text_hash(self, text: str) -> str:
        """Вычислить SHA256 хеш текста"""
        return hashlib.sha256(text.encode('utf-8')).hexdigest()

    def encrypt_nickname(self, nickname: str) -> str:
        """Зашифровать никнейм для передачи по сети"""
        fixed_password = "enc_nickname_botyaraenc"
        return self.encrypt_text(nickname, fixed_password)

    def decrypt_nickname(self, encrypted_nickname: str) -> Optional[str]:
        """Расшифровать никнейм"""
        fixed_password = "enc_nickname_botyaraenc"
        return self.decrypt_text(encrypted_nickname, fixed_password)


def get_crypto_instance(iterations: int = None) -> Crypto:
    """Получить экземпляр Crypto с настройками из конфига"""
    if iterations is None:
        try:
            from config.settings import settings
            iterations = settings.get_iteration_count()
        except Exception:
            iterations = 100000

    return Crypto(iterations=iterations)