"""Creates the local .env files from the .env.example files, with random passwords.

It never changes a .env file that exists. Needs only Python.
"""

import re
import secrets
import sys
from pathlib import Path

ROOT = Path(__file__).parent.parent


def main() -> int:
    examples = [ROOT / ".env.example", *sorted(ROOT.glob("services/*/.env.example"))]
    existing = [path.with_name(".env") for path in examples if path.with_name(".env").exists()]
    if len(existing) == len(examples):
        print("All .env files exist already. Nothing was changed.")
        return 0
    if existing:
        # New random passwords would not match the ones in the files that are already there.
        print("Some .env files exist and others don't:")
        print("\n".join(f"  exists: {path.relative_to(ROOT)}" for path in existing))
        print("Create the missing ones by hand, or delete all of them and run this again.")
        return 1

    values: dict[str, str] = {}
    for example in examples:
        text = re.sub(
            r"\{\{(\w+)\}\}",
            lambda match: values.setdefault(match.group(1), secrets.token_urlsafe(24)),
            example.read_text(encoding="utf-8"),
        )
        target = example.with_name(".env")
        target.write_text(text, encoding="utf-8", newline="\n")
        print(f"created {target.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
