from __future__ import annotations

import os
import pathlib
import sys
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "src"))

from ethmoney_okx_bot.config import load_config  # noqa: E402


class TestConfig(unittest.TestCase):
    def test_direction_normalize(self) -> None:
        old = os.environ.get("OKX_DIRECTION")
        try:
            os.environ["OKX_DIRECTION"] = "BOTH"
            cfg = load_config()
            self.assertEqual(cfg.direction, "both")
        finally:
            if old is None:
                os.environ.pop("OKX_DIRECTION", None)
            else:
                os.environ["OKX_DIRECTION"] = old

    def test_direction_invalid(self) -> None:
        old = os.environ.get("OKX_DIRECTION")
        try:
            os.environ["OKX_DIRECTION"] = "neither"
            with self.assertRaises(ValueError):
                load_config()
        finally:
            if old is None:
                os.environ.pop("OKX_DIRECTION", None)
            else:
                os.environ["OKX_DIRECTION"] = old

if __name__ == "__main__":
    unittest.main()
