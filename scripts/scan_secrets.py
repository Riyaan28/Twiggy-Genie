"""Check repository files for common credential formats without printing values."""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

PATTERNS = (
    re.compile(rb"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----"),
    re.compile(rb"AIza[0-9A-Za-z_-]{35}"),
    re.compile(rb"gsk_[0-9A-Za-z]{30,}"),
    re.compile(rb"sk-(?:or-v1-)?[0-9A-Za-z_-]{32,}"),
)


def main() -> int:
    root = Path(__file__).resolve().parents[1]
    files = subprocess.check_output(  # noqa: S603
        ["git", "ls-files", "--cached", "--others", "--exclude-standard", "-z"],  # noqa: S607
        cwd=root,
    ).split(b"\0")
    found = False
    for name in files:
        if not name:
            continue
        path = root / name.decode("utf-8")
        if not path.is_file():
            continue
        content = path.read_bytes()
        if b"\0" in content:
            continue
        if any(pattern.search(content) for pattern in PATTERNS):
            print(f"Potential credential in {path.relative_to(root)}")
            found = True
    return int(found)


if __name__ == "__main__":
    raise SystemExit(main())
