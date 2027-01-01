#!/usr/bin/env python3
"""Build the self-contained curl | bash installer without fetching executable helpers."""
import argparse
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def render():
    template = (ROOT / "packaging/install.sh.in").read_text()
    shared = (ROOT / "packaging/linux_release.py").read_text()
    marker = "# @LINUX_RELEASE@"
    if template.count(marker) != 1 or "PYTHON" in shared.splitlines():
        raise ValueError("invalid installer template")
    return template.replace(marker, shared)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true")
    path = ROOT / "install.sh"
    if parser.parse_args().check:
        if path.read_text() != render():
            raise SystemExit("Rebuild install.sh with python3 tools/render_installer.py")
    else:
        path.write_text(render())
        path.chmod(0o755)
