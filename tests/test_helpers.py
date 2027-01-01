import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import tempfile

from core.file_handler import FileHandler
from utils.helpers import (
    parse_size, validate_ip, is_encrypted_file, sanitize_filename,
    get_unique_path, truncate_string, check_magic_bytes,
)


class ParseSizeTest(unittest.TestCase):
    def test_valid(self):
        self.assertEqual(parse_size("5gb"), 5 * 1024 ** 3)
        self.assertEqual(parse_size("5 GB"), 5 * 1024 ** 3)
        self.assertEqual(parse_size("1.5mb"), int(1.5 * 1024 ** 2))
        self.assertEqual(parse_size("1024"), 1024)
        self.assertEqual(parse_size("5гб"), 5 * 1024 ** 3)

    def test_trailing_junk_rejected(self):
        self.assertIsNone(parse_size("5gbJUNK"))
        self.assertIsNone(parse_size("5abc"))
        self.assertIsNone(parse_size("5gb extra"))

    def test_invalid(self):
        self.assertIsNone(parse_size("-5gb"))
        self.assertIsNone(parse_size(""))
        self.assertIsNone(parse_size("gb"))
        self.assertIsNone(parse_size(None))


class ValidateIpTest(unittest.TestCase):
    def test_valid(self):
        self.assertTrue(validate_ip("192.168.1.1"))
        self.assertTrue(validate_ip("127.0.0.1"))
        self.assertTrue(validate_ip(" 10.0.0.1 "))

    def test_invalid(self):
        self.assertFalse(validate_ip("256.1.1.1"))
        self.assertFalse(validate_ip("192.168.001.1"))
        self.assertFalse(validate_ip("1.2.3"))
        self.assertFalse(validate_ip("localhost"))
        self.assertFalse(validate_ip("::1"))
        self.assertFalse(validate_ip(""))


class EncryptedFileDetectionTest(unittest.TestCase):
    def test_plain_enc_file_is_not_encrypted(self):
        tmp = Path(tempfile.mkdtemp())
        fake = tmp / "fake.enc"
        fake.write_bytes(b"definitely not encrypted")
        self.assertFalse(is_encrypted_file(fake))

    def test_magic_bytes_detected_regardless_of_extension(self):
        tmp = Path(tempfile.mkdtemp())
        masqueraded = tmp / "photo.jpg"
        masqueraded.write_bytes(b"BENC\x02\x00rest")
        self.assertTrue(is_encrypted_file(masqueraded))

    def test_missing_file(self):
        self.assertFalse(is_encrypted_file(Path("/nonexistent/x.enc")))


class SanitizeFilenameTest(unittest.TestCase):
    def test_dotdot_neutralised(self):
        self.assertEqual(sanitize_filename(".."), "file")
        self.assertEqual(sanitize_filename("."), "file")
        self.assertEqual(sanitize_filename(""), "file")

    def test_invalid_chars_replaced(self):
        self.assertEqual(sanitize_filename('a/b\\c:d'), "a_b_c_d")
        self.assertEqual(sanitize_filename("normal name.txt"), "normal name.txt")

    def test_unique_path(self):
        tmp = Path(tempfile.mkdtemp())
        target = tmp / "file.txt"
        self.assertEqual(get_unique_path(target), target)
        target.write_bytes(b"x")
        self.assertEqual(get_unique_path(target).name, "file_1.txt")
        (tmp / "file_1.txt").write_bytes(b"x")
        self.assertEqual(get_unique_path(target).name, "file_2.txt")


class MiscHelpersTest(unittest.TestCase):
    def test_truncate_string_small_limit(self):
        self.assertEqual(truncate_string("hello", 2), "he")
        self.assertEqual(truncate_string("hello", 5), "hello")
        self.assertTrue(truncate_string("hello world", 8).endswith("..."))

    def test_check_magic_bytes_versions(self):
        ok, rest = check_magic_bytes(b"BENC\x01\x00payload")
        self.assertTrue(ok)
        self.assertEqual(rest, b"payload")

        ok, rest = check_magic_bytes(b"BENC\x02\x00\x00\x00\x03\xe8payload")
        self.assertTrue(ok)
        self.assertEqual(rest, b"payload")

        ok, _ = check_magic_bytes(b"BENC\x09\x00payload")
        self.assertFalse(ok)
        ok, _ = check_magic_bytes(b"NOPE")
        self.assertFalse(ok)


class FileHandlerPathTest(unittest.TestCase):
    def test_prepare_output_path_no_collision_suffix_accumulation(self):
        tmp = Path(tempfile.mkdtemp())
        handler = FileHandler(default_directory=tmp)
        src = tmp / "file.txt"
        src.write_bytes(b"x")
        (tmp / "file.txt.enc").write_bytes(b"x")
        out = handler.prepare_output_path(src, tmp)
        self.assertEqual(out.name, "file.txt_1.enc")
        out.write_bytes(b"x")
        out2 = handler.prepare_output_path(src, tmp)
        self.assertEqual(out2.name, "file.txt_2.enc")


if __name__ == "__main__":
    unittest.main()
