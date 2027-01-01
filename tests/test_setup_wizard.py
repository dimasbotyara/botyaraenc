import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from ui.setup import SetupWizard


class StubPrompts:
    language = "en"

    def __init__(self, inputs):
        self._inputs = list(inputs)
        self.errors = []

    def t(self, section, key, default=""):
        return key

    def print_label(self, text):
        pass

    def print_error(self, text):
        self.errors.append(text)

    def select(self, message, choices=None, default=None):
        # В списке шагов последним идёт "Custom size"
        return choices[-1]

    def text_input(self, message, **kwargs):
        return self._inputs.pop(0)


class MaxFileSizeStepTest(unittest.TestCase):
    def make_wizard(self, inputs):
        wizard = SetupWizard.__new__(SetupWizard)
        wizard.prompts = StubPrompts(inputs)
        return wizard

    def test_negative_and_zero_rejected_then_valid(self):
        wizard = self.make_wizard(["-2", "0", "2"])
        result = wizard._step_max_file_size()
        self.assertEqual(result, 2 * 1024 ** 3)
        self.assertEqual(len(wizard.prompts.errors), 2)

    def test_cancel_returns_none(self):
        wizard = self.make_wizard([None])
        self.assertIsNone(wizard._step_max_file_size())


if __name__ == "__main__":
    unittest.main()
