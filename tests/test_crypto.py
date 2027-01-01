import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import base64
import os
import tempfile

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

from core.crypto import Crypto, get_crypto_instance


def pattern(size: int) -> bytes:
    return bytes((i * 37 + 11) % 256 for i in range(size))


class TextCryptoTest(unittest.TestCase):
    def test_roundtrip(self):
        crypto = Crypto(iterations=1000)
        encrypted = crypto.encrypt_text("hello, мир!", "pw")
        self.assertEqual(crypto.decrypt_text(encrypted, "pw"), "hello, мир!")

    def test_empty_text_roundtrip(self):
        crypto = Crypto(iterations=1000)
        encrypted = crypto.encrypt_text("", "pw")
        self.assertEqual(crypto.decrypt_text(encrypted, "pw"), "")

    def test_iteration_count_stored_in_ciphertext(self):
        # Число итераций хранится в зашифрованном тексте: расшифровка
        # другим экземпляром с иной настройкой обязана сработать.
        encrypted = Crypto(iterations=1000).encrypt_text("secret", "pw")
        self.assertEqual(Crypto(iterations=5000).decrypt_text(encrypted, "pw"), "secret")

    def test_wrong_password_returns_none(self):
        crypto = Crypto(iterations=1000)
        encrypted = crypto.encrypt_text("secret text", "right")
        self.assertIsNone(crypto.decrypt_text(encrypted, "wrong"))

    def test_garbage_returns_none(self):
        crypto = Crypto(iterations=1000)
        self.assertIsNone(crypto.decrypt_text("!!!not-base64!!!", "pw"))
        self.assertIsNone(crypto.decrypt_text("", "pw"))
        self.assertIsNone(
            crypto.decrypt_text(base64.b64encode(b"short").decode(), "pw"))

    def test_legacy_ciphertext_still_decrypts(self):
        # Legacy формат: salt(16) + iv(16) + ciphertext, без magic/iterations.
        password = "pw"
        salt = bytes(range(16))
        iv = bytes(range(16, 32))
        kdf = PBKDF2HMAC(algorithm=hashes.SHA256(), length=32, salt=salt, iterations=1000)
        key = kdf.derive(password.encode())
        encryptor = Cipher(algorithms.AES(key), modes.CBC(iv)).encryptor()
        data = "legacy hello".encode()
        padding = 16 - (len(data) % 16)
        encrypted = encryptor.update(data + bytes([padding] * padding)) + encryptor.finalize()
        legacy = base64.b64encode(salt + iv + encrypted).decode()
        self.assertEqual(Crypto(iterations=1000).decrypt_text(legacy, password), "legacy hello")

    def test_invalid_iterations_rejected(self):
        with self.assertRaises(ValueError):
            Crypto(iterations=0)
        with self.assertRaises(ValueError):
            Crypto(iterations=-5)

    def test_get_crypto_instance_fallback(self):
        self.assertEqual(get_crypto_instance(iterations=1234).iterations, 1234)
        self.assertGreater(get_crypto_instance().iterations, 0)


class FileCryptoTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.crypto = Crypto(iterations=1000)

    def roundtrip(self, data: bytes, name: str = "data.bin"):
        src = self.tmp / name
        src.write_bytes(data)
        enc = self.tmp / f"{name}.enc"
        out = self.tmp / f"{name}.out"

        ok, err = self.crypto.encrypt_file(src, enc, "pw")
        self.assertTrue(ok, err)

        ok, err = Crypto(iterations=5000).decrypt_file(enc, out, "pw")
        self.assertTrue(ok, err)
        self.assertEqual(out.read_bytes(), data)

    def test_roundtrip_various_sizes(self):
        for size in (0, 1, 15, 16, 17, 100, 64 * 1024, 64 * 1024 + 12345, 200000):
            with self.subTest(size=size):
                self.roundtrip(pattern(size), name=f"f_{size}.bin")

    def test_wrong_password_fails_and_removes_output(self):
        src = self.tmp / "secret.txt"
        src.write_bytes(b"top secret " * 50)
        enc = self.tmp / "secret.enc"
        out = self.tmp / "secret.out"
        ok, _ = self.crypto.encrypt_file(src, enc, "right")
        self.assertTrue(ok)

        ok, _ = self.crypto.decrypt_file(enc, out, "WRONG")
        self.assertFalse(ok)
        self.assertFalse(out.exists())

    def test_truncated_file_fails_and_removes_output(self):
        src = self.tmp / "data.txt"
        src.write_bytes(pattern(5000))
        enc = self.tmp / "data.enc"
        out = self.tmp / "data.out"
        ok, _ = self.crypto.encrypt_file(src, enc, "pw")
        self.assertTrue(ok)

        truncated = self.tmp / "trunc.enc"
        truncated.write_bytes(enc.read_bytes()[: len(enc.read_bytes()) // 2])

        ok, _ = self.crypto.decrypt_file(truncated, out, "pw")
        self.assertFalse(ok)
        self.assertFalse(out.exists())

    def test_encrypt_in_place_rejected_and_file_kept(self):
        src = self.tmp / "victim.txt"
        original = b"important data" * 10
        src.write_bytes(original)
        ok, _ = self.crypto.encrypt_file(src, src, "pw")
        self.assertFalse(ok)
        self.assertEqual(src.read_bytes(), original)

    def test_decrypt_in_place_rejected_and_file_kept(self):
        src = self.tmp / "data.txt"
        src.write_bytes(b"hello" * 20)
        enc = self.tmp / "data.enc"
        ok, _ = self.crypto.encrypt_file(src, enc, "pw")
        self.assertTrue(ok)
        before = enc.read_bytes()
        ok, _ = self.crypto.decrypt_file(enc, enc, "pw")
        self.assertFalse(ok)
        self.assertEqual(enc.read_bytes(), before)

    def test_legacy_v1_file_still_decrypts(self):
        # Формат v1: BENC + 01 00 + salt + iv + size + namelen + name + ct
        password = "pw"
        salt = bytes(range(16))
        iv = bytes(range(16, 32))
        kdf = PBKDF2HMAC(algorithm=hashes.SHA256(), length=32, salt=salt, iterations=1000)
        key = kdf.derive(password.encode())
        encryptor = Cipher(algorithms.AES(key), modes.CBC(iv)).encryptor()
        data = b"legacy file content" * 10
        padding = 16 - (len(data) % 16)
        ct = encryptor.update(data + bytes([padding] * padding)) + encryptor.finalize()
        name = b"legacy.txt"
        blob = (
            b"BENC" + b"\x01\x00" + salt + iv
            + len(data).to_bytes(8, "big")
            + len(name).to_bytes(2, "big") + name + ct
        )
        enc = self.tmp / "legacy.enc"
        enc.write_bytes(blob)
        out = self.tmp / "legacy.out"
        ok, err = Crypto(iterations=1000).decrypt_file(enc, out, password)
        self.assertTrue(ok, err)
        self.assertEqual(out.read_bytes(), data)

    def test_header_path_traversal_uses_basename_inside_dir(self):
        src = self.tmp / "aa.txt"
        src.write_bytes(b"payload" * 20)
        enc = self.tmp / "aa.txt.enc"
        ok, _ = self.crypto.encrypt_file(src, enc, "pw")
        self.assertTrue(ok)

        # Подменяем имя в заголовке на path traversal той же длины:
        # "aa.txt" (6) -> "../aaX" (6)
        raw = bytearray(enc.read_bytes())
        idx = raw.find(b"aa.txt")
        self.assertGreaterEqual(idx, 0)
        raw[idx:idx + 6] = b"../aaX"
        evil = self.tmp / "evil.enc"
        evil.write_bytes(bytes(raw))

        out_dir = self.tmp / "outdir"
        out_dir.mkdir()
        ok, err = self.crypto.decrypt_file(evil, out_dir, "pw")
        self.assertTrue(ok, err)
        self.assertTrue((out_dir / "aaX").is_file())
        self.assertFalse((self.tmp / "aaX").exists())

    def test_decrypt_to_dir_uses_original_name(self):
        src = self.tmp / "report.txt"
        src.write_bytes(b"report-body" * 30)
        enc = self.tmp / "report.txt.enc"
        ok, _ = self.crypto.encrypt_file(src, enc, "pw")
        self.assertTrue(ok)

        out_dir = self.tmp / "restored"
        out_dir.mkdir()
        ok, err = self.crypto.decrypt_file(enc, out_dir, "pw")
        self.assertTrue(ok, err)
        self.assertEqual((out_dir / "report.txt").read_bytes(), b"report-body" * 30)


if __name__ == "__main__":
    unittest.main()
