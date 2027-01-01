import os
import hashlib
import base64
from pathlib import Path
from typing import Optional, Tuple
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC
from cryptography.hazmat.backends import default_backend
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes


# Форматы данных.
# Текст (base64 после кодирования):
#   v2 (текущий): b'BET1' + iterations(4) + salt(16) + iv(16) + ciphertext
#   v1 (legacy):  salt(16) + iv(16) + ciphertext
# Файл:
#   v2 (текущий): b'BENC' + version(2) + iterations(4) + salt(16) + iv(16)
#                 + original_size(8) + name_length(2) + name + ciphertext
#   v1 (legacy):  b'BENC' + version(2) + salt(16) + iv(16) + ...
# Число итераций хранится в данных: расшифровка не зависит от текущей
# настройки "силы шифрования" на машине, где происходит расшифровка.
TEXT_MAGIC = b'BET1'
FILE_MAGIC = b'BENC'
FILE_VERSION_V1 = b'\x01\x00'
FILE_VERSION_V2 = b'\x02\x00'
BLOCK_SIZE = 16
CHUNK_SIZE = 64 * 1024  # 64 KB


def _valid_iterations(value) -> Optional[int]:
    """Вернуть iterations, если это положительное int, иначе None"""
    if isinstance(value, bool) or not isinstance(value, int):
        return None
    return value if value > 0 else None


def _safe_output_name(original_name: str) -> str:
    """Безопасное имя файла из заголовка (без пути и разделителей)"""
    # Отбросить каталоги из недоверенного заголовка: '../../etc/evil' -> 'evil'
    name = Path(str(original_name).replace('\\', '/')).name
    if name in ('', '.', '..'):
        return 'decrypted_file'
    return name


class Crypto:
    def __init__(self, iterations: int = 100000):
        iterations = _valid_iterations(iterations)
        if iterations is None:
            raise ValueError("PBKDF2 iterations must be a positive integer")
        self.iterations = iterations
        self.backend = default_backend()

    def derive_key(self, password: str, salt: bytes,
                   iterations: Optional[int] = None) -> bytes:
        """Получить ключ из пароля используя PBKDF2HMAC"""
        if iterations is None:
            iterations = self.iterations
        kdf = PBKDF2HMAC(
            algorithm=hashes.SHA256(),
            length=32,
            salt=salt,
            iterations=iterations,
            backend=self.backend
        )
        return kdf.derive(password.encode('utf-8'))

    # ------------------------------------------------------------------
    # Текст
    # ------------------------------------------------------------------

    def encrypt_text(self, text: str, password: str) -> str:
        """Зашифровать текст"""
        salt = os.urandom(16)
        key = self.derive_key(password, salt)
        iv = os.urandom(16)

        cipher = Cipher(
            algorithms.AES(key),
            modes.CBC(iv),
            backend=self.backend
        )
        encryptor = cipher.encryptor()

        text_bytes = text.encode('utf-8')
        padding_length = BLOCK_SIZE - (len(text_bytes) % BLOCK_SIZE)
        padded_text = text_bytes + bytes([padding_length] * padding_length)

        encrypted = encryptor.update(padded_text) + encryptor.finalize()

        # Magic + iterations + salt + IV + зашифрованные данные
        result = (
            TEXT_MAGIC
            + self.iterations.to_bytes(4, byteorder='big')
            + salt
            + iv
            + encrypted
        )

        return base64.b64encode(result).decode('utf-8')

    def decrypt_text(self, encrypted_text: str, password: str) -> Optional[str]:
        """Расшифровать текст"""
        try:
            if isinstance(encrypted_text, (bytes, bytearray)):
                encrypted_text = bytes(encrypted_text).decode('ascii')
            # Допускаем пробелы/переносы строк при вставке из терминала,
            # но отвергаем прочие посторонние символы.
            compact = ''.join(str(encrypted_text).split())
            data = base64.b64decode(compact, validate=True)

            iterations = self.iterations
            offset = 0
            if data[:4] == TEXT_MAGIC:
                if len(data) < 4 + 4 + 16 + 16 + BLOCK_SIZE:
                    return None
                stored = int.from_bytes(data[4:8], byteorder='big')
                if stored <= 0:
                    return None
                iterations = stored
                offset = 8

            salt = data[offset:offset + 16]
            iv = data[offset + 16:offset + 32]
            encrypted = data[offset + 32:]

            if len(salt) != 16 or len(iv) != 16:
                return None
            if not encrypted or len(encrypted) % BLOCK_SIZE != 0:
                return None

            key = self.derive_key(password, salt, iterations)

            cipher = Cipher(
                algorithms.AES(key),
                modes.CBC(iv),
                backend=self.backend
            )
            decryptor = cipher.decryptor()

            decrypted_padded = decryptor.update(encrypted) + decryptor.finalize()

            if not decrypted_padded:
                return None

            # Убрать дополнение, проверив корректность PKCS#7 padding.
            # Именно эта проверка отличает неверный пароль от правильного.
            padding_length = decrypted_padded[-1]

            if padding_length > BLOCK_SIZE or padding_length == 0:
                return None
            if padding_length > len(decrypted_padded):
                return None

            if not all(b == padding_length for b in decrypted_padded[-padding_length:]):
                return None

            decrypted = decrypted_padded[:-padding_length]

            return decrypted.decode('utf-8')
        except Exception:
            return None

    # ------------------------------------------------------------------
    # Файлы
    # ------------------------------------------------------------------

    def encrypt_file(self, input_path: Path, output_path: Path,
                     password: str, progress_callback=None) -> Tuple[bool, Optional[str]]:
        """Зашифровать файл"""
        try:
            if not input_path.is_file():
                return False, "File not found"

            # Нельзя шифровать файл "в себя": открытие на запись
            # уничтожает содержимое до чтения.
            if input_path.resolve() == output_path.resolve():
                return False, "Output path must be different from input path"

            original_name = input_path.name.encode('utf-8')
            if len(original_name) > 0xFFFF:
                return False, "Filename too long"

            salt = os.urandom(16)
            key = self.derive_key(password, salt)
            iv = os.urandom(16)

            cipher = Cipher(
                algorithms.AES(key),
                modes.CBC(iv),
                backend=self.backend
            )
            encryptor = cipher.encryptor()

            file_size = input_path.stat().st_size

            if output_path.parent and str(output_path.parent) != '':
                output_path.parent.mkdir(parents=True, exist_ok=True)

            bytes_processed = 0

            with open(input_path, 'rb') as in_file, open(output_path, 'wb') as out_file:
                # Заголовок v2: magic + версия + iterations + salt + iv
                out_file.write(FILE_MAGIC)
                out_file.write(FILE_VERSION_V2)
                out_file.write(self.iterations.to_bytes(4, byteorder='big'))
                out_file.write(salt)
                out_file.write(iv)
                out_file.write(file_size.to_bytes(8, byteorder='big'))
                out_file.write(len(original_name).to_bytes(2, byteorder='big'))
                out_file.write(original_name)

                # Читаем с опережением на один чанк, чтобы точно знать,
                # какой чанк последний, и дополнять только его.
                # Промежуточные чанки нельзя дополнять padding-байтами:
                # это вставляло бы лишние байты в середину данных.
                chunk = in_file.read(CHUNK_SIZE)
                if not chunk:
                    # Пустой файл: один блок PKCS#7 padding (16 байт 0x10)
                    out_file.write(encryptor.update(bytes([BLOCK_SIZE] * BLOCK_SIZE)))
                    if progress_callback:
                        progress_callback(100, 0, 0)
                else:
                    while True:
                        next_chunk = in_file.read(CHUNK_SIZE)
                        is_last = not next_chunk

                        bytes_processed += len(chunk)

                        if is_last:
                            padding_length = BLOCK_SIZE - (len(chunk) % BLOCK_SIZE)
                            chunk += bytes([padding_length] * padding_length)

                        out_file.write(encryptor.update(chunk))

                        if progress_callback:
                            if file_size > 0:
                                progress = min(100, int((bytes_processed / file_size) * 100))
                            else:
                                progress = 100
                            progress_callback(progress, bytes_processed, file_size)

                        if is_last:
                            break
                        chunk = next_chunk

                final_data = encryptor.finalize()
                if final_data:
                    out_file.write(final_data)

            # Файл не должен уменьшаться во время чтения
            if bytes_processed != file_size:
                if output_path.is_file():
                    output_path.unlink()
                return False, "File changed during encryption"

            sha256_hash = self.calculate_file_hash(output_path)

            return True, sha256_hash

        except Exception as e:
            if output_path.is_file():
                try:
                    output_path.unlink()
                except Exception:
                    pass
            return False, str(e)

    def decrypt_file(self, input_path: Path, output_path: Path,
                     password: str, progress_callback=None) -> Tuple[bool, Optional[str]]:
        """Расшифровать файл"""
        try:
            if not input_path.is_file():
                return False, "File not found"

            if output_path.is_dir():
                # Имя из заголовка недоверенное: отбросить путь,
                # чтобы нельзя было записать за пределы директории.
                _, header_name = self._read_file_header_name(input_path)
                output_path = output_path / _safe_output_name(header_name)
                # Не перезаписывать существующий файл молча
                from utils.helpers import get_unique_path
                output_path = get_unique_path(output_path)
            elif input_path.resolve() == output_path.resolve():
                return False, "Output path must be different from input path"

            iterations, original_size = self._decrypt_stream(
                input_path, output_path, password, progress_callback
            )

            if iterations is None:
                return False, "Wrong password or corrupted file"

            return True, str(output_path)

        except Exception as e:
            if output_path.is_file():
                try:
                    output_path.unlink()
                except Exception:
                    pass
            return False, str(e)

    def _read_exact(self, f, size: int) -> bytes:
        """Прочитать ровно size байт или бросить ValueError"""
        data = f.read(size)
        if len(data) != size:
            raise ValueError("Truncated encrypted file")
        return data

    def _read_file_header_name(self, input_path: Path) -> Tuple[int, str]:
        """Прочитать (original_size, original_name) из заголовка без расшифровки"""
        with open(input_path, 'rb') as f:
            if self._read_exact(f, 4) != FILE_MAGIC:
                raise ValueError("Not a valid encrypted file")
            version = self._read_exact(f, 2)
            if version == FILE_VERSION_V2:
                self._read_exact(f, 4)  # iterations
            elif version != FILE_VERSION_V1:
                raise ValueError("Unsupported file version")
            self._read_exact(f, 16)  # salt
            self._read_exact(f, 16)  # iv
            original_size = int.from_bytes(self._read_exact(f, 8), byteorder='big')
            name_length = int.from_bytes(self._read_exact(f, 2), byteorder='big')
            original_name = self._read_exact(f, name_length).decode('utf-8')
        return original_size, original_name

    def _decrypt_stream(self, input_path: Path, output_path: Path,
                        password: str, progress_callback=None
                        ) -> Tuple[Optional[int], int]:
        """Расшифровать поток в файл.

        Возвращает (iterations, original_size) при успехе и (None, 0),
        если padding/длина не сошлись (неверный пароль или повреждение).
        Временный мусор при этом удаляется.
        """
        with open(input_path, 'rb') as in_file:
            magic = in_file.read(4)
            if magic != FILE_MAGIC:
                return None, 0

            version = in_file.read(2)
            if version == FILE_VERSION_V2:
                raw_iterations = self._read_exact(in_file, 4)
                iterations = int.from_bytes(raw_iterations, byteorder='big')
                if iterations <= 0:
                    return None, 0
            elif version == FILE_VERSION_V1:
                # Legacy: число итераций в файле не хранилось,
                # используем текущую настройку.
                iterations = self.iterations
            else:
                return None, 0

            salt = self._read_exact(in_file, 16)
            iv = self._read_exact(in_file, 16)
            original_size = int.from_bytes(self._read_exact(in_file, 8), byteorder='big')
            name_length = int.from_bytes(self._read_exact(in_file, 2), byteorder='big')
            # Имя файла здесь не используется (путь задаёт вызывающий код),
            # но его нужно корректно пропустить.
            self._read_exact(in_file, name_length)

            key = self.derive_key(password, salt, iterations)

            cipher = Cipher(
                algorithms.AES(key),
                modes.CBC(iv),
                backend=self.backend
            )
            decryptor = cipher.decryptor()

            if output_path.parent and str(output_path.parent) != '':
                output_path.parent.mkdir(parents=True, exist_ok=True)

            ciphertext_size = 0
            plaintext_size = 0
            valid = True

            # 'w+b': после записи нужно прочитать последний блок (padding)
            with open(output_path, 'w+b') as out_file:
                while True:
                    chunk = in_file.read(CHUNK_SIZE)
                    if not chunk:
                        break

                    ciphertext_size += len(chunk)

                    try:
                        decrypted_chunk = decryptor.update(chunk)
                    except Exception:
                        valid = False
                        break

                    if decrypted_chunk:
                        out_file.write(decrypted_chunk)
                        plaintext_size += len(decrypted_chunk)

                    if progress_callback:
                        done = min(plaintext_size, original_size)
                        if original_size > 0:
                            progress = min(100, int((done / original_size) * 100))
                        else:
                            progress = 100
                        progress_callback(progress, done, original_size)

                if valid:
                    try:
                        final_data = decryptor.finalize()
                    except Exception:
                        valid = False
                        final_data = b''

                    if final_data:
                        out_file.write(final_data)
                        plaintext_size += len(final_data)

                # --- Проверка результата ---
                # Зашифрованные данные должны быть кратны блоку и
                # содержать ровно один завершающий PKCS#7 padding,
                # а расшифрованный размер — original_size + padding.
                padding_length = plaintext_size - original_size

                if valid:
                    if ciphertext_size == 0 or ciphertext_size % BLOCK_SIZE != 0:
                        valid = False
                    elif padding_length < 1 or padding_length > BLOCK_SIZE:
                        valid = False
                    elif plaintext_size < padding_length:
                        valid = False

                if valid:
                    # Последние байты расшифрованного потока — padding:
                    # все они должны быть равны его длине. При неверном
                    # пароле это (практически) никогда не выполняется,
                    # в отличие от старой проверки "файл не пустой".
                    out_file.flush()
                    out_file.seek(plaintext_size - padding_length)
                    padding_bytes = out_file.read(padding_length)
                    if padding_bytes != bytes([padding_length] * padding_length):
                        valid = False

                if valid:
                    # Отбросить padding: оставить ровно original_size байт
                    out_file.truncate(original_size)

            if not valid:
                if output_path.is_file():
                    try:
                        output_path.unlink()
                    except Exception:
                        pass
                return None, 0

            return iterations, original_size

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
    iterations = _valid_iterations(iterations)
    if iterations is None:
        try:
            from config.settings import settings
            iterations = _valid_iterations(settings.get_iteration_count())
        except Exception:
            iterations = None
    if iterations is None:
        iterations = 100000

    return Crypto(iterations=iterations)
