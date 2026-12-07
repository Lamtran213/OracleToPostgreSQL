"""Script chạy trực tiếp không cần cài đặt package: python main.py --config config/migration.yaml"""

from __future__ import annotations

import sys
from pathlib import Path

SRC_DIR = Path(__file__).resolve().parent / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from db_migrator.cli import main  # noqa: E402

if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:
        print(f"\n[LỖI] {exc}", file=sys.stderr)
        sys.exit(1)
