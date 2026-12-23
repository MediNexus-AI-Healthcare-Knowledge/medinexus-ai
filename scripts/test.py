"""Runs the unit tests of the shared package and every service.

Each service has its own "app" package, so each one needs its own Python process. They run at the same time.
Usage: python scripts/test.py [name ...]
"""

import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).parent.parent


def run(folder: Path) -> tuple[str, int, str]:
    command = [sys.executable, "-m", "pytest", "-c", str(ROOT / "pyproject.toml"), "--rootdir", ".", "tests"]
    result = subprocess.run(
        command, cwd=folder, env={**os.environ, "PYTHONPATH": "."}, capture_output=True, text=True, check=False
    )
    return folder.name, result.returncode, result.stdout + result.stderr


def main() -> int:
    folders = [ROOT / "scripts", ROOT / "shared", *sorted((ROOT / "services").iterdir())]
    wanted = set(sys.argv[1:])
    folders = [f for f in folders if not wanted or f.name in wanted]
    failed = False
    with ThreadPoolExecutor(max_workers=4) as pool:
        for name, code, output in pool.map(run, folders):
            print(f"{'FAILED' if code else 'ok':8}{name}: {output.strip().splitlines()[-1]}")
            if code:
                failed = True
                print(output)
    return int(failed)


if __name__ == "__main__":
    sys.exit(main())
