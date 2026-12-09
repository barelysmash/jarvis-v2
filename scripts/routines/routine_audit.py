"""Routine audit — accounting over goal-routine hand-offs.

    py scripts/routines/routine_audit.py
    py scripts/routines/routine_audit.py --json

A goal routine (ADR-0002) stops before pushing: it leaves a branch, a patch
under ``propagation/`` and a ``result.json`` per run, then waits for a person
to land the work. Nothing noticed when that landing never happened.

The tell is in the outcomes. ``already_green`` means the condition passed on a
fresh clone, which can only happen once the patch is on the base branch — so it
*proves* a landing. A plain ``green`` means the routine did the work again. A
second ``green`` with no ``already_green`` between them is therefore a routine
that solved the same problem twice, and every ``green`` after the first is
rework: a full budget spent regenerating a patch that already exists on disk.

That went unseen for six weeks and roughly a dozen runs between 2026-10-31 and
2026-12-05. This reports it.

What comes out:

* one line per goal routine — recent outcomes, rework count, and the tokens
  those repeats cost;
* one ``agent`` event per routine carrying rework (``kind: unlanded``), so the
  cockpit's Agents & changes pane and the HUD see it;
* a one-line summary as the last line of stdout, which ``run_routine.py``
  lifts into the job summary.

Findings are not failures: the audit exits 0 with rework in its report. It
exits 1 only when it could not do its job — no routine state to read.

A state directory outlives the entry that created it. Deleting a backlog
entry once it is landed (ADR-0003) leaves its runs and its last ``green``
behind, which reads as an unlanded hand-off forever. So the audit also asks
the repo which routines it still declares, and reports the rest as retired
rather than pending.

Read-only. It opens ``runs/*/result.json`` and lists ``propagation/*.patch``
under each routine's state directory, and writes nothing. Patch files are
never pruned, so their count is reported as context and is not itself a
finding; the outcome history is the evidence.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Final

sys.path.insert(
    0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
)

from orchestrator import event_log
from orchestrator.routines import (
    RoutineConfigError,
    load_backlog,
    load_routines,
    routines_root,
)

ROUTINE: Final[str] = "routine-audit"

#: ``already_green`` is the only outcome that proves a patch reached the base
#: branch: the runner re-clones every time, so the condition passing before any
#: work means the work is upstream.
LANDED: Final[str] = "already_green"

#: Outcomes that produce a hand-off a person is expected to land.
HANDOFF: Final[frozenset[str]] = frozenset({"green"})

#: How many recent outcomes to show per routine.
TAIL: Final[int] = 8


class AuditError(RuntimeError):
    """The audit could not do its job (as opposed to: found something)."""


@dataclass(frozen=True, slots=True)
class RunRecord:
    """One ``runs/<stamp>/result.json``, reduced to what the audit needs."""

    stamp: str
    outcome: str
    input_tokens: int = 0
    output_tokens: int = 0
    changed_lines: int = 0

    @property
    def tokens(self) -> int:
        return self.input_tokens + self.output_tokens


@dataclass(slots=True)
class RoutineAudit:
    """What the audit concluded about one goal routine."""

    name: str
    runs: int = 0
    tail: list[str] = field(default_factory=list)
    last_outcome: str = ""
    landed_at: str = ""  # stamp of the most recent already_green, if any
    handoffs_since_landing: int = 0
    rework_runs: int = 0
    rework_tokens: int = 0
    patches: int = 0
    newest_patch: str = ""
    retired: bool = False
    error: str = ""

    @property
    def has_rework(self) -> bool:
        """Retired routines never count: nothing will re-run them, so their
        last hand-off is history rather than work waiting to be landed."""
        return self.rework_runs > 0 and not self.retired

    @property
    def score(self) -> str:
        if self.error:
            return "ERR"
        if self.retired:
            return "retired"
        if self.has_rework:
            return f"{self.rework_runs} rework"
        if self.handoffs_since_landing:
            return "1 pending"
        return "ok"


# ─── Reading state ───────────────────────────────────────────


def discover(root: Path) -> list[Path]:
    """Goal-routine state directories, by name.

    Every routine gets a ``runs/`` directory, but only the goal runner writes
    ``result.json`` into it — which is what separates a goal routine from the
    sweep or the drain without hard-coding either name.
    """

    if not root.is_dir():
        raise AuditError(f"no routine state directory at {root}")
    found = [
        child
        for child in sorted(root.iterdir())
        if child.is_dir() and any(child.glob("runs/*/result.json"))
    ]
    return found


def load_runs(routine_dir: Path) -> list[RunRecord]:
    """Every readable run for a routine, oldest first.

    Run directories are UTC stamps (``20261205T130103Z``), so they sort
    lexically into chronological order. A malformed ``result.json`` is skipped
    rather than fatal: one bad run should not hide the history around it.
    """

    records: list[RunRecord] = []
    for path in sorted(routine_dir.glob("runs/*/result.json")):
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if not isinstance(raw, dict):
            continue
        outcome = raw.get("outcome")
        if not isinstance(outcome, str) or not outcome:
            continue
        records.append(
            RunRecord(
                stamp=path.parent.name,
                outcome=outcome,
                input_tokens=_int(raw.get("input_tokens")),
                output_tokens=_int(raw.get("output_tokens")),
                changed_lines=_int(raw.get("changed_lines")),
            )
        )
    return records


def _int(value: object) -> int:
    return value if isinstance(value, int) and not isinstance(value, bool) else 0


def declared_routines() -> frozenset[str] | None:
    """Every routine name the repo still declares, or None if it cannot tell.

    None is not the empty set. Run from the wrong directory, or against a
    malformed config, the audit must not conclude that every routine was
    retired — so a failure to read either file disables the check rather than
    inverting it. Both files are needed: with only the registry, every
    ``backlog-*`` directory would look orphaned.
    """

    try:
        names = set(load_routines())
        names |= {entry.routine_name for entry in load_backlog()}
    except (RoutineConfigError, OSError):
        return None
    return frozenset(names)


def count_patches(routine_dir: Path) -> tuple[int, str]:
    """``(count, newest stamp)`` of prepared patches. Context, not evidence —
    nothing prunes ``propagation/`` after a patch lands."""

    patches = sorted(p.name for p in routine_dir.glob("propagation/*.patch"))
    return len(patches), patches[-1] if patches else ""


# ─── Analysis ────────────────────────────────────────────────


def analyse(
    name: str,
    runs: list[RunRecord],
    patches: tuple[int, str],
    declared: frozenset[str] | None = None,
) -> RoutineAudit:
    """Count hand-offs produced since the last proven landing.

    The first ``green`` after a landing is work being done. Every one after
    that is the same work being done again, because nothing changed upstream to
    make the condition pass.
    """

    audit = RoutineAudit(name=name, runs=len(runs))
    audit.patches, audit.newest_patch = patches
    audit.retired = declared is not None and name not in declared
    if not runs:
        audit.error = "no readable runs"
        return audit

    audit.tail = [f"{r.outcome}" for r in runs[-TAIL:]]
    audit.last_outcome = runs[-1].outcome

    landed_index = -1
    for index, record in enumerate(runs):
        if record.outcome == LANDED:
            landed_index = index
            audit.landed_at = record.stamp

    since = [r for r in runs[landed_index + 1 :] if r.outcome in HANDOFF]
    audit.handoffs_since_landing = len(since)
    if len(since) > 1:
        repeats = since[:-1]  # the newest hand-off is the one still worth landing
        audit.rework_runs = len(repeats)
        audit.rework_tokens = sum(r.tokens for r in repeats)
    return audit


# ─── Reporting ───────────────────────────────────────────────


def emit_finding(audit: RoutineAudit) -> None:
    """One cockpit event per routine that has redone its own work."""

    if audit.error:
        event_log.emit(
            ROUTINE,
            "agent",
            {
                "agent": ROUTINE,
                "kind": "error",
                "severity": "warning",
                "summary": f"{audit.name}: could not audit — {audit.error[:300]}",
                "data": {"routine": audit.name},
            },
        )
        return
    if not audit.has_rework:
        return
    event_log.emit(
        ROUTINE,
        "agent",
        {
            "agent": ROUTINE,
            "kind": "unlanded",
            "severity": "warning",
            "summary": (
                f"{audit.name}: {audit.handoffs_since_landing} hand-offs since "
                f"{audit.landed_at or 'ever'}, {audit.rework_runs} of them rework "
                f"({audit.rework_tokens:,} tokens). Land the newest patch."
            ),
            "data": {
                "routine": audit.name,
                "handoffs_since_landing": audit.handoffs_since_landing,
                "rework_runs": audit.rework_runs,
                "rework_tokens": audit.rework_tokens,
                "landed_at": audit.landed_at,
                "newest_patch": audit.newest_patch,
                "recent_outcomes": audit.tail,
            },
        },
    )


def print_audit(audit: RoutineAudit) -> None:
    head = f"{audit.name:<28} {audit.score:>9}"
    if audit.error:
        print(f"{head}  ERROR {audit.error}")
        return
    print(f"{head}  {' '.join(audit.tail)}")
    if audit.retired:
        print("    no routine or backlog entry declares this; state can be moved")
        print(f"    to routines-retired/{audit.name}")
        return
    if audit.has_rework:
        landed = audit.landed_at or "never landed"
        print(
            f"    {audit.handoffs_since_landing} hand-offs since {landed}; "
            f"{audit.rework_runs} redundant, {audit.rework_tokens:,} tokens"
        )
    elif audit.handoffs_since_landing:
        print("    1 hand-off waiting to be landed")
    if audit.handoffs_since_landing and audit.newest_patch:
        print(f"    newest patch: {audit.newest_patch}")
    if audit.patches:
        print(f"    {audit.patches} patch file(s) kept on disk")


def one_liner(audits: list[RoutineAudit]) -> str:
    if not audits:
        return "no goal routines found"
    live = [a for a in audits if not a.retired]
    retired = len(audits) - len(live)
    tail = f" · {retired} retired" if retired else ""
    flagged = [a for a in live if a.has_rework]
    pending = [a for a in live if not a.has_rework and a.handoffs_since_landing]
    if pending:
        tail = f" · {len(pending)} pending{tail}"
    if not flagged:
        return f"{len(live)} goal routine(s) · no rework{tail}"
    parts = [f"{a.name} {a.rework_runs}x" for a in flagged]
    tokens = sum(a.rework_tokens for a in flagged)
    return (
        f"{len(flagged)}/{len(live)} routine(s) reworking: "
        + ", ".join(parts)
        + f" · {tokens:,} tokens{tail}"
    )


# ─── Main ────────────────────────────────────────────────────


def audit_all(root: Path, *, cross_reference: bool = True) -> list[RoutineAudit]:
    declared = declared_routines() if cross_reference else None
    audits: list[RoutineAudit] = []
    for routine_dir in discover(root):
        runs = load_runs(routine_dir)
        audits.append(
            analyse(routine_dir.name, runs, count_patches(routine_dir), declared)
        )
    return audits


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--root",
        type=Path,
        default=None,
        help="Routine state directory (default: $JARVIS_DATA_DIR/routines).",
    )
    parser.add_argument(
        "--json", action="store_true", help="Emit the report as JSON on stdout."
    )
    parser.add_argument(
        "--quiet", action="store_true", help="Do not emit cockpit events."
    )
    parser.add_argument(
        "--no-cross-reference",
        action="store_true",
        help="Do not read the registry or backlog; judge every state dir as live.",
    )
    args = parser.parse_args(argv)

    root = args.root or routines_root()
    try:
        audits = audit_all(root, cross_reference=not args.no_cross_reference)
    except AuditError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        print(f"audit aborted: {exc}"[:400])
        return 1

    if args.json:
        payload: dict[str, Any] = {
            "routine": ROUTINE,
            "root": str(root),
            "routines": [asdict(a) for a in audits],
        }
        print(json.dumps(payload, indent=2, sort_keys=True))
    else:
        for audit in audits:
            print_audit(audit)

    if not args.quiet:
        for audit in audits:
            emit_finding(audit)

    print(one_liner(audits))
    return 0


if __name__ == "__main__":
    sys.exit(main())
