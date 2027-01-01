import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import os
import tempfile
from datetime import datetime, timedelta

import toml

from config.settings import Settings
from ui.setup import find_existing_config


class IterationCountTest(unittest.TestCase):
    def test_default(self):
        self.assertEqual(Settings().get_iteration_count(), 100000)

    def test_strength_mapping(self):
        s = Settings()
        s.config = {"encryption": {"strength": "strong"}}
        self.assertEqual(s.get_iteration_count(), 500000)
        s.config = {"encryption": {"strength": "maximum"}}
        self.assertEqual(s.get_iteration_count(), 1000000)
        s.config = {"encryption": {"strength": "standard"}}
        self.assertEqual(s.get_iteration_count(), 100000)

    def test_explicit_iterations_win(self):
        s = Settings()
        s.config = {"encryption": {"iterations": 424242, "strength": "strong"}}
        self.assertEqual(s.get_iteration_count(), 424242)

    def test_invalid_iterations_fall_back(self):
        s = Settings()
        s.config = {"encryption": {"iterations": -1, "strength": "strong"}}
        self.assertEqual(s.get_iteration_count(), 500000)
        s.config = {"encryption": {"iterations": "many"}}
        self.assertEqual(s.get_iteration_count(), 100000)


class SettingsLoadSaveTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.config_path = self.tmp / "config.toml"

    def test_load_merges_defaults(self):
        self.config_path.write_text('language = "ru"\nfirst_run = false\n', encoding="utf-8")
        s = Settings()
        self.assertTrue(s.load(self.config_path))
        self.assertEqual(s.get("language"), "ru")
        self.assertEqual(s.get("theme"), "arch_blue")
        self.assertEqual(s.get("network.nickname"), "Anonymous")
        self.assertEqual(s.get("network.max_file_size"), 5368709120)

    def test_save_load_roundtrip_and_no_none(self):
        s = Settings()
        s.config_path = self.config_path
        s.config = s.get_default_config()
        s.set("language", "ru")
        self.assertTrue(s.save())

        loaded = toml.loads(self.config_path.read_text(encoding="utf-8"))
        # None-значения не должны попадать в TOML и ломать сохранение
        self.assertEqual(loaded.get("language"), "ru")

        s2 = Settings()
        self.assertTrue(s2.load(self.config_path))
        self.assertEqual(s2.get("language"), "ru")

    def test_set_replaces_non_dict_intermediate(self):
        s = Settings()
        s.config = {"a": 1}
        s.set("a.b.c", 2)
        self.assertEqual(s.config, {"a": {"b": {"c": 2}}})

    def test_missing_file_load_returns_false_with_defaults(self):
        s = Settings()
        self.assertFalse(s.load(self.tmp / "absent.toml"))
        self.assertEqual(s.get("language"), "en")


class BlacklistTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.settings = Settings()
        self.settings.config_path = self.tmp / "config.toml"
        self.settings.config = self.settings.get_default_config()
        self.settings.set("first_run", False)

    def test_add_and_check_temporary(self):
        self.assertTrue(self.settings.add_to_blacklist("1.2.3.4", "5m"))
        self.assertTrue(self.settings.check_blacklist("1.2.3.4"))

    def test_add_and_check_permanent(self):
        self.assertTrue(self.settings.add_to_blacklist("1.2.3.4", "permanent"))
        self.assertEqual(self.settings.check_blacklist("1.2.3.4"), "permanent")

    def test_russian_units(self):
        self.assertTrue(self.settings.add_to_blacklist("1.2.3.4", "5м"))
        self.assertTrue(self.settings.check_blacklist("1.2.3.4"))

    def test_invalid_duration_rejected(self):
        self.assertFalse(self.settings.add_to_blacklist("1.2.3.4", "5m junk"))
        self.assertFalse(self.settings.add_to_blacklist("1.2.3.4", "5x"))
        self.assertFalse(self.settings.add_to_blacklist("1.2.3.4", "0s"))
        self.assertFalse(self.settings.add_to_blacklist("1.2.3.4", "-5m"))
        self.assertFalse(self.settings.add_to_blacklist("1.2.3.4", None))
        self.assertIsNone(self.settings.check_blacklist("1.2.3.4"))

    def test_expired_entry_removed(self):
        until = (datetime.now() - timedelta(seconds=10)).isoformat()
        self.settings.set("network.blacklist", {
            "1.2.3.4": {"until": until, "added_at": until}
        })
        self.assertIsNone(self.settings.check_blacklist("1.2.3.4"))
        self.assertNotIn("1.2.3.4", self.settings.get("network.blacklist", {}))

    def test_malformed_entry_does_not_crash(self):
        self.settings.set("network.blacklist", {"1.2.3.4": "oops"})
        self.assertIsNone(self.settings.check_blacklist("1.2.3.4"))


class FindExistingConfigTest(unittest.TestCase):
    def test_env_var_override(self):
        tmp = Path(tempfile.mkdtemp())
        cfg = tmp / "custom.toml"
        cfg.write_text("first_run = false\n", encoding="utf-8")
        old = os.environ.get("BOTYARAENC_CONFIG")
        os.environ["BOTYARAENC_CONFIG"] = str(cfg)
        try:
            self.assertEqual(find_existing_config(), cfg)
        finally:
            if old is None:
                del os.environ["BOTYARAENC_CONFIG"]
            else:
                os.environ["BOTYARAENC_CONFIG"] = old


if __name__ == "__main__":
    unittest.main()
