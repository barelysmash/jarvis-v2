"""Tests for the routine audit.

Everything runs against a ``tmp_path`` tree shaped like
``$JARVIS_DATA_DIR/routines/``, so the suite never needs guildenstern and
never touches real state.
"""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from scripts.routines import routine_audit


def write_run(
    routine_dir: Path,
    stamp: str,
    outcome: str,
    *,
    input_tokens: int = 0,
    output_tokens: int = 0,
) -> None:
    run = routine_dir / "runs" / stamp
    run.mkdir(parents=True, exist_ok=True)
    (run / "result.json").write_text(
        json.dumps(
            {
                "routine": routine_dir.name,
                "outcome": outcome,
                "input_tokens": input_tokens,
                "output_tokens": output_tokens,
                "changed_lines": 11,
            }
        ),
        encoding="utf-8",
    )


def write_patch(routine_dir: Path, name: str) -> None:
    patches = routine_dir / "propagation"
    patches.mkdir(parents=True, exist_ok=True)
    (patches / name).write_text("patch\n", encoding="utf-8")


@pytest.fixture
def root(tmp_path: Path) -> Path:
    return tmp_path / "routines"


@pytest.fixture(autouse=True)
def no_repo_config(monkeypatch: pytest.MonkeyPatch) -> None:
    """Default every test to the "cannot tell" path.

    The audit cross-references real state against config/routines.yaml and
    config/backlog.yaml. Left alone, a test's made-up routine name would be
    judged retired, and a test that borrowed a real name would pass only for
    as long as that name stays in the registry. Both are accidents waiting to
    happen, so the loaders are unreadable unless a test calls declare().
    """

    def unreadable() -> object:
        raise routine_audit.RoutineConfigError("not available in tests")

    monkeypatch.setattr(routine_audit, "load_routines", unreadable)
    monkeypatch.setattr(routine_audit, "load_backlog", unreadable)


# ─── Discovery ───────────────────────────────────────────────


def test_discover_ignores_routines_without_results(root: Path) -> None:
    """Every routine has runs/; only goal routines write result.json."""

    goal = root / "jarvis-brain-mypy"
    write_run(goal, "20261205T130103Z", "green")
    sweep = root / "conformance-sweep"
    (sweep / "runs" / "20261205T113001Z").mkdir(parents=True)
    (sweep / "history" / "atlas").mkdir(parents=True)

    assert [p.name for p in routine_audit.discover(root)] == ["jarvis-brain-mypy"]


def test_discover_without_a_root_is_an_error(tmp_path: Path) -> None:
    with pytest.raises(routine_audit.AuditError):
        routine_audit.discover(tmp_path / "missing")


# ─── Reading runs ────────────────────────────────────────────


def test_runs_are_ordered_by_stamp(root: Path) -> None:
    routine = root / "r"
    write_run(routine, "20261128T130103Z", "green")
    write_run(routine, "20261031T120103Z", "probe")
    write_run(routine, "20261205T130103Z", "green")

    assert [r.outcome for r in routine_audit.load_runs(routine)] == [
        "probe",
        "green",
        "green",
    ]


def test_unreadable_run_is_skipped_not_fatal(root: Path) -> None:
    routine = root / "r"
    write_run(routine, "20261128T130103Z", "green")
    broken = routine / "runs" / "20261205T130103Z"
    broken.mkdir(parents=True)
    (broken / "result.json").write_text("{not json", encoding="utf-8")

    assert [r.stamp for r in routine_audit.load_runs(routine)] == ["20261128T130103Z"]


# ─── The finding ─────────────────────────────────────────────


def test_a_single_green_is_not_rework(root: Path) -> None:
    """One hand-off waiting to be landed is the normal state."""

    routine = root / "r"
    write_run(routine, "20261128T130103Z", "green")

    audit = routine_audit.audit_all(root)[0]
    assert audit.handoffs_since_landing == 1
    assert not audit.has_rework


def test_repeated_greens_are_rework(root: Path) -> None:
    routine = root / "jarvis-brain-mypy"
    for stamp in (
        "20261031T120103Z",
        "20261107T130103Z",
        "20261114T130103Z",
        "20261128T130103Z",
        "20261205T130103Z",
    ):
        write_run(routine, stamp, "green", input_tokens=300_000, output_tokens=3_000)

    audit = routine_audit.audit_all(root)[0]
    assert audit.handoffs_since_landing == 5
    # The newest hand-off is still worth landing; the four before it are not.
    assert audit.rework_runs == 4
    assert audit.rework_tokens == 4 * 303_000


def test_already_green_proves_a_landing_and_resets_the_count(root: Path) -> None:
    """The memory-mypy shape: one green, landed, then weekly no-ops."""

    routine = root / "jarvis-memory-mypy"
    write_run(routine, "20261024T110203Z", "green", input_tokens=100_000)
    for stamp in ("20261031T110203Z", "20261107T120103Z", "20261128T120103Z"):
        write_run(routine, stamp, "already_green")

    audit = routine_audit.audit_all(root)[0]
    assert audit.landed_at == "20261128T120103Z"
    assert audit.handoffs_since_landing == 0
    assert not audit.has_rework


def test_only_greens_after_the_last_landing_count(root: Path) -> None:
    routine = root / "r"
    write_run(routine, "20261001T000000Z", "green")
    write_run(routine, "20261002T000000Z", "already_green")
    write_run(routine, "20261003T000000Z", "green", input_tokens=10)
    write_run(routine, "20261004T000000Z", "green", input_tokens=20)

    audit = routine_audit.audit_all(root)[0]
    assert audit.landed_at == "20261002T000000Z"
    assert audit.handoffs_since_landing == 2
    assert audit.rework_runs == 1
    assert audit.rework_tokens == 10


def test_non_handoff_outcomes_do_not_count(root: Path) -> None:
    """budget, stalled and probe produce nothing a person would land."""

    routine = root / "r"
    write_run(routine, "20261001T000000Z", "probe")
    write_run(routine, "20261002T000000Z", "stalled")
    write_run(routine, "20261003T000000Z", "budget")
    write_run(routine, "20261004T000000Z", "green")

    audit = routine_audit.audit_all(root)[0]
    assert audit.handoffs_since_landing == 1
    assert not audit.has_rework


def test_patches_are_context_not_evidence(root: Path) -> None:
    """Nothing prunes propagation/, so a pile of patches proves nothing."""

    routine = root / "r"
    write_run(routine, "20261001T000000Z", "green")
    write_run(routine, "20261002T000000Z", "already_green")
    write_patch(routine, "r-20261001T000000Z.patch")

    audit = routine_audit.audit_all(root)[0]
    assert audit.patches == 1
    assert not audit.has_rework


# ─── Output ──────────────────────────────────────────────────


def test_events_fire_only_for_rework(
    root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    clean = root / "clean"
    write_run(clean, "20261001T000000Z", "green")
    write_run(clean, "20261002T000000Z", "already_green")
    dirty = root / "dirty"
    write_run(dirty, "20261001T000000Z", "green")
    write_run(dirty, "20261002T000000Z", "green")

    seen: list[dict[str, object]] = []
    monkeypatch.setattr(
        routine_audit.event_log,
        "emit",
        lambda source, kind, payload: seen.append(payload),
    )
    for audit in routine_audit.audit_all(root):
        routine_audit.emit_finding(audit)

    assert len(seen) == 1
    assert seen[0]["kind"] == "unlanded"
    assert "dirty" in str(seen[0]["summary"])


def test_quiet_suppresses_events(root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    routine = root / "r"
    write_run(routine, "20261001T000000Z", "green")
    write_run(routine, "20261002T000000Z", "green")

    seen: list[object] = []
    monkeypatch.setattr(
        routine_audit.event_log, "emit", lambda source, kind, payload: seen.append(1)
    )
    assert routine_audit.main(["--root", str(root), "--quiet"]) == 0
    assert seen == []


def test_summary_is_the_last_line(
    root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    routine = root / "jarvis-brain-mypy"
    write_run(routine, "20261001T000000Z", "green", input_tokens=1_000)
    write_run(routine, "20261002T000000Z", "green", input_tokens=1_000)

    assert routine_audit.main(["--root", str(root), "--quiet"]) == 0
    last = capsys.readouterr().out.strip().splitlines()[-1]
    assert last.startswith("1/1 routine(s) reworking")
    assert "jarvis-brain-mypy 1x" in last


def test_json_output_parses(root: Path, capsys: pytest.CaptureFixture[str]) -> None:
    routine = root / "r"
    write_run(routine, "20261001T000000Z", "green")

    assert routine_audit.main(["--root", str(root), "--json", "--quiet"]) == 0
    body = capsys.readouterr().out
    payload = json.loads(body[: body.rindex("}") + 1])
    assert payload["routines"][0]["name"] == "r"


def test_missing_root_exits_one(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert routine_audit.main(["--root", str(tmp_path / "nope"), "--quiet"]) == 1
    assert "audit aborted" in capsys.readouterr().out


# ─── Retired routines ────────────────────────────────────────


def declare(
    monkeypatch: pytest.MonkeyPatch,
    *,
    routines: list[str] | None = None,
    backlog: list[str] | None = None,
) -> None:
    """Make the repo declare exactly these routine and backlog names."""

    monkeypatch.setattr(
        routine_audit, "load_routines", lambda: dict.fromkeys(routines or [])
    )
    monkeypatch.setattr(
        routine_audit,
        "load_backlog",
        lambda: [SimpleNamespace(routine_name=f"backlog-{n}") for n in (backlog or [])],
    )


def test_a_state_dir_nothing_declares_is_retired(
    root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The server-api shape: landed by hand, entry deleted, state left behind."""

    routine = root / "backlog-server-api-mypy"
    write_run(routine, "20261101T120003Z", "stalled")
    write_run(routine, "20261103T194928Z", "green", input_tokens=80_000)
    declare(monkeypatch, routines=["conformance-sweep"], backlog=["dotenv-shim-mypy"])

    audit = routine_audit.audit_all(root)[0]
    assert audit.retired
    assert audit.score == "retired"
    assert not audit.has_rework


def test_a_declared_routine_is_not_retired(
    root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    routine = root / "jarvis-brain-mypy"
    write_run(routine, "20261128T130103Z", "green")
    write_run(routine, "20261205T130103Z", "green")
    declare(monkeypatch, routines=["jarvis-brain-mypy"])

    audit = routine_audit.audit_all(root)[0]
    assert not audit.retired
    assert audit.has_rework


def test_a_backlog_entry_is_matched_by_its_routine_name(
    root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """backlog.yaml says 'dotenv-shim-mypy'; the state dir is 'backlog-…'."""

    routine = root / "backlog-dotenv-shim-mypy"
    write_run(routine, "20261206T120103Z", "green")
    declare(monkeypatch, backlog=["dotenv-shim-mypy"])

    assert not routine_audit.audit_all(root)[0].retired


def test_unreadable_config_retires_nobody(
    root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Run from the wrong directory, the audit must not call everything retired."""

    routine = root / "whatever"
    write_run(routine, "20261206T120103Z", "green")

    def boom() -> dict[str, object]:
        raise routine_audit.RoutineConfigError("registry not found")

    monkeypatch.setattr(routine_audit, "load_routines", boom)
    monkeypatch.setattr(routine_audit, "load_backlog", lambda: [])

    assert routine_audit.declared_routines() is None
    assert not routine_audit.audit_all(root)[0].retired


def test_a_missing_backlog_alone_retires_nobody(
    root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Registry readable, backlog not: every backlog-* dir would look orphaned."""

    routine = root / "backlog-dotenv-shim-mypy"
    write_run(routine, "20261206T120103Z", "green")

    def boom() -> list[object]:
        raise routine_audit.RoutineConfigError("backlog not found")

    monkeypatch.setattr(routine_audit, "load_routines", lambda: {"sweep": None})
    monkeypatch.setattr(routine_audit, "load_backlog", boom)

    assert not routine_audit.audit_all(root)[0].retired


def test_retired_routines_emit_nothing(
    root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    routine = root / "gone"
    write_run(routine, "20261101T000000Z", "green")
    write_run(routine, "20261102T000000Z", "green")
    declare(monkeypatch, routines=["still-here"])

    seen: list[object] = []
    monkeypatch.setattr(
        routine_audit.event_log, "emit", lambda source, kind, payload: seen.append(1)
    )
    for audit in routine_audit.audit_all(root):
        routine_audit.emit_finding(audit)

    assert seen == []


def test_no_cross_reference_judges_everything_live(
    root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    routine = root / "gone"
    write_run(routine, "20261101T000000Z", "green")
    write_run(routine, "20261102T000000Z", "green")
    declare(monkeypatch, routines=["still-here"])

    audit = routine_audit.audit_all(root, cross_reference=False)[0]
    assert not audit.retired
    assert audit.has_rework


def test_summary_counts_retired_separately(
    root: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    live = root / "live-one"
    write_run(live, "20261101T000000Z", "green", input_tokens=5)
    write_run(live, "20261102T000000Z", "green", input_tokens=5)
    gone = root / "gone"
    write_run(gone, "20261101T000000Z", "green")
    declare(monkeypatch, routines=["live-one"])

    assert routine_audit.main(["--root", str(root), "--quiet"]) == 0
    out = capsys.readouterr().out
    last = out.strip().splitlines()[-1]
    assert "1/1 routine(s) reworking" in last
    assert "1 retired" in last
    assert "state can be moved" in out
