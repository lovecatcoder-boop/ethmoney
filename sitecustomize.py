from __future__ import annotations

import pathlib
import sys

repo_root = pathlib.Path(__file__).resolve().parent
src_path = repo_root / "src"

if src_path.exists():
    sys.path.insert(0, str(src_path))

