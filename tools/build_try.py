"""Write docs/i18n.js, the words of the try-it page (docs/index.html), from folksay/lang.

    python tools/build_try.py

The page in docs/ is static: GitHub Pages serves it as it is, with no server of ours. It shares
its words with the app, so run this after changing a file in folksay/lang. A test fails if
docs/i18n.js is out of date.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from folksay import i18n, worldbank  # noqa: E402

OUT = ROOT / "docs" / "i18n.js"


def text() -> str:
    return ("window.FOLKSAY_I18N = " + json.dumps(i18n.web_tables(), ensure_ascii=False, sort_keys=True) + ";\n"
            "window.FOLKSAY_CURRENCY = " + json.dumps(worldbank.CURRENCY, sort_keys=True) + ";\n")


if __name__ == "__main__":
    OUT.write_text(text(), encoding="utf-8", newline="\n")
    print(f"wrote {OUT}")
