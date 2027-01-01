import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import io
from unittest.mock import patch

from rich.console import Console

from ui.prompts import Prompts, ProgressDisplay, TableDisplay


class ThemeFallbackTest(unittest.TestCase):
    def test_unknown_theme_falls_back(self):
        prompts = Prompts("en", "no_such_theme")
        self.assertEqual(prompts.theme_name, "arch_blue")
        self.assertEqual(ProgressDisplay("bogus").theme_name, "arch_blue")
        self.assertEqual(TableDisplay("bogus").theme_name, "arch_blue")

    def test_known_theme_kept(self):
        self.assertEqual(Prompts("en", "dracula").theme_name, "dracula")


class MarkupEscapeTest(unittest.TestCase):
    def make_prompts(self):
        prompts = Prompts("en", "arch_blue")
        out = io.StringIO()
        prompts.console = Console(file=out, theme=prompts.theme["theme"], width=200)
        return prompts, out

    def test_bracket_text_does_not_raise(self):
        prompts, out = self.make_prompts()
        prompts.print_success("[not-a-style]hello [/nope]")
        self.assertIn("[not-a-style]", out.getvalue())

    def test_kv_escapes_value(self):
        prompts, out = self.make_prompts()
        prompts.print_kv("File", "[bold]evil.txt")
        self.assertIn("[bold]evil.txt", out.getvalue())


class NonTtyConfirmTest(unittest.TestCase):
    def setUp(self):
        self.prompts = Prompts("en", "arch_blue")
        self.prompts.console = Console(file=io.StringIO(), theme=self.prompts.theme["theme"])

    def test_piped_no(self):
        with patch("sys.stdin", io.StringIO("n\n")):
            self.assertFalse(self.prompts._confirm_auto("Sure?", True))

    def test_piped_yes(self):
        with patch("sys.stdin", io.StringIO("yes\n")):
            self.assertTrue(self.prompts._confirm_auto("Sure?", False))

    def test_piped_empty_line_uses_default(self):
        with patch("sys.stdin", io.StringIO("\n")):
            self.assertTrue(self.prompts._confirm_auto("Sure?", True))

    def test_eof_uses_default_instead_of_looping(self):
        with patch("sys.stdin", io.StringIO("")):
            self.assertTrue(self.prompts._confirm_auto("Sure?", True))
            self.assertFalse(self.prompts._confirm_auto("Sure?", False))

    def test_wait_for_key_on_pipe_returns(self):
        with patch("sys.stdin", io.StringIO("")):
            self.assertIsNone(self.prompts.wait_for_key())


if __name__ == "__main__":
    unittest.main()
