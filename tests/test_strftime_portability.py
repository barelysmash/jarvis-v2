"""No glibc-only strftime extensions outside the known allow-list.

``%-d`` and ``%-I`` strip a leading zero on glibc. Windows' strftime rejects
them with ValueError, so a line carrying one works in CI and on the briefing
target and fails on the machine this repo is developed from — the same split
environment that let a red patch pass a goal condition five weeks running.

The portable form is a format spec plus the attribute, as in
``orchestrator/brain.py``::

    f"{now:%A, %B} {now.day}, {now.year}"

and for the hour, as in ``orchestrator/reminders.py``::

    now.strftime("%I:%M %p").lstrip("0")

ALLOWED names the sites that still carry the extension. It is a to-do list,
not a permanent exemption: clearing an entry is a one-line change here.
"""

from __future__ import annotations

import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

SKIP_DIRS = frozenset({".venv", ".venv-ci", ".git", "node_modules", "hud"})

EXTENSIONS = ("%-d", "%-I", "%-m", "%-H", "%-j", "%-M", "%-S", "%-y")

ALLOWED = frozenset({"tools/integrations/calendar.py"})

SELF = Path(__file__).resolve()


def offenders() -> list[str]:
    """Every source line using an extension, ignoring comments.

    This file is skipped: it necessarily spells the extensions out, in
    EXTENSIONS and in the docstring above, and would otherwise flag itself.
    """
    found: list[str] = []
    for path in sorted(ROOT.rglob("*.py")):
        if path.resolve() == SELF:
            continue
        if SKIP_DIRS & set(path.relative_to(ROOT).parts):
            continue
        rel = path.relative_to(ROOT).as_posix()
        if rel in ALLOWED:
            continue
        text = path.read_text(encoding="utf-8", errors="replace")
        for number, line in enumerate(text.splitlines(), 1):
            code = line.split("#", 1)[0]
            if any(token in code for token in EXTENSIONS):
                found.append(f"{rel}:{number}: {line.strip()}")
    return found


class StrftimePortabilityTests(unittest.TestCase):
    def test_no_glibc_only_extensions(self) -> None:
        found = offenders()
        self.assertEqual(
            found,
            [],
            "glibc-only strftime extensions raise on Windows; use the "
            "portable form or add the path to ALLOWED:\n  "
            + "\n  ".join(found),
        )

    def test_allowlist_entries_still_exist(self) -> None:
        """A stale allow-list hides a path that was renamed, not fixed."""
        for rel in sorted(ALLOWED):
            self.assertTrue((ROOT / rel).is_file(), f"ALLOWED names {rel}")


if __name__ == "__main__":
    unittest.main()
