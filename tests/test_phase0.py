import unittest
from unittest.mock import patch, Mock
from tools import gemini_probe, capture_bench

class PhaseZero(unittest.TestCase):
    @patch("sys.argv", ["probe", "--send"])
    @patch.dict("os.environ", {}, clear=True)
    @patch("urllib.request.build_opener")
    def test_missing_key(self, opener):
        self.assertEqual(gemini_probe.main(), 2)
        opener.assert_not_called()

    @patch("sys.argv", ["probe"])
    @patch.dict("os.environ", {"GEMINI_API_KEY":"fake"})
    @patch("urllib.request.build_opener")
    def test_offline_default(self, opener):
        self.assertEqual(gemini_probe.main(), 0)
        opener.assert_not_called()

    def test_capture_size(self):
        screen = Mock()
        screen.grab.return_value.size = (20, 10)
        with self.assertRaises(RuntimeError):
            capture_bench.measure(screen, dict(width=10,height=20))
