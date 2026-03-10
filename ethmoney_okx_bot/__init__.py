from __future__ import annotations

import pathlib
import sys
from pkgutil import extend_path

__version__ = "0.1.0"

repo_root = pathlib.Path(__file__).resolve().parent.parent
src_path = repo_root / "src"
if src_path.exists():
    sys.path.insert(0, str(src_path))

__path__ = extend_path(__path__, __name__)

