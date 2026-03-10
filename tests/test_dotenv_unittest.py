from __future__ import annotations

import os
import pathlib
import sys
import tempfile
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "src"))

from ethmoney_okx_bot.cli import _load_dotenv  # noqa: E402


class TestDotenv(unittest.TestCase):
    def test_inline_comment_stripped(self) -> None:
        old = os.environ.get("OKX_TD_MODE")
        try:
            with tempfile.NamedTemporaryFile("w", encoding="utf-8", delete=False) as f:
                f.write("OKX_TD_MODE=cross  # comment\n")
                tmp = f.name

            os.environ.pop("OKX_TD_MODE", None)
            _load_dotenv(tmp)
            self.assertEqual(os.environ.get("OKX_TD_MODE"), "cross")
        finally:
            if old is None:
                os.environ.pop("OKX_TD_MODE", None)
            else:
                os.environ["OKX_TD_MODE"] = old

if __name__ == "__main__":
    unittest.main()
