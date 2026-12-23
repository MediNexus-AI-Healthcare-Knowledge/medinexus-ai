"""Creates the local .env files from the .env.example files, with random passwords.

After an update of the code, run it again: it adds new settings to the .env files and never changes a setting that is
already there. Needs only Python.
"""

import re
import secrets
import sys
from pathlib import Path

ROOT = Path(__file__).parent.parent
SETTING = re.compile(r"^(\w+)=(.*)$", re.MULTILINE)
PLACEHOLDER = re.compile(r"\{\{(\w+)\}\}")


def known_values(template: str, text: str) -> dict[str, str]:
    """Reads the passwords chosen earlier, because some are used in two files."""
    current = dict(SETTING.findall(text))
    values = {}
    for name, pattern in SETTING.findall(template):
        placeholder = PLACEHOLDER.search(pattern)
        if placeholder is None or name not in current:
            continue
        before, after = pattern[: placeholder.start()], pattern[placeholder.end() :]
        found = re.fullmatch(f"{re.escape(before)}(.+){re.escape(after)}", current[name].strip())
        if found:
            values[placeholder.group(1)] = found.group(1)
    return values


def main(root: Path = ROOT) -> int:
    examples = [root / ".env.example", *sorted(root.glob("services/*/.env.example"))]
    templates = {path.with_name(".env"): path.read_text(encoding="utf-8") for path in examples}
    values: dict[str, str] = {}
    for target, template in templates.items():
        if target.exists():
            values |= known_values(template, target.read_text(encoding="utf-8"))

    def fill(text: str) -> str:
        return PLACEHOLDER.sub(lambda match: values.setdefault(match.group(1), secrets.token_urlsafe(24)), text)

    changed = False
    for target, template in templates.items():
        name = target.relative_to(root)
        if not target.exists():
            target.write_text(fill(template), encoding="utf-8", newline="\n")
            print(f"created {name}")
            changed = True
            continue
        text = target.read_text(encoding="utf-8")
        present = {setting for setting, _ in SETTING.findall(text)}
        missing = [(setting, value) for setting, value in SETTING.findall(template) if setting not in present]
        if missing:
            added = "".join(f"{setting}={fill(value)}\n" for setting, value in missing)
            target.write_text(f"{text.rstrip()}\n\n# Added by an update\n{added}", encoding="utf-8", newline="\n")
            print(f"added to {name}: {', '.join(setting for setting, _ in missing)}")
            changed = True
    if not changed:
        print("All settings exist already. Nothing was changed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
