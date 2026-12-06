"""Routine registry — the time-based loop.

Routines are the scheduled, unattended jobs JARVIS runs. They are declared
in ``config/routines.yaml`` (one entry per routine, mirroring the shape of
``agents.yaml``) and realised as systemd user timers on guildenstern.

This module owns three things:

* loading and validating the registry (:func:`load_routines`),
* rendering each routine into a ``jarvis-routine-<name>.service`` /
  ``.timer`` pair (:func:`render_service`, :func:`render_timer`), and
* the on-disk layout a run writes to (:func:`routine_state_dir`).

Executing a routine is ``scripts/run_routine.py``'s job; generating the
units into ``deploy/systemd`` is ``scripts/gen_routine_units.py``'s. Both
are thin wrappers over this module so the tests can pin the behaviour
without touching systemd or spawning anything.

``kind: shell`` is a script run as a subprocess with a hard timeout, no
brain, no shared session. ``kind: goal`` is run-to-green (ADR-0002,
``orchestrator/goal_runner.py``). The backlog (ADR-0003,
``config/backlog.yaml``) is a second, ordered list of goal specs with no
schedule of their own; :func:`load_backlog` validates it with the same
rules and the ``backlog-drain`` routine runs one entry per fire.
"""

from __future__ import annotations

import fnmatch
import os
import re
import shlex
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath, PureWindowsPath
from typing import Any, Final

import yaml

DEFAULT_CONFIG_PATH: Final[str] = "config/routines.yaml"
DEFAULT_BACKLOG_PATH: Final[str] = "config/backlog.yaml"
UNIT_PREFIX: Final[str] = "jarvis-routine-"
KINDS: Final[frozenset[str]] = frozenset({"shell", "goal"})
RESERVED_KINDS: Final[frozenset[str]] = frozenset()

# kind: goal defaults (ADR-0002 §5, §4).
GOAL_BUDGET_DEFAULTS: Final[dict[str, int]] = {
    "iterations": 10,
    "minutes": 20,
    "tokens": 400_000,
}
GOAL_MAX_CHANGED_LINES: Final[int] = 400

# A routine name is a unit-file stem, a directory name and a cockpit label,
# so keep it to the characters all three agree on.
NAME_PATTERN: Final[re.Pattern[str]] = re.compile(r"^[a-z0-9][a-z0-9-]{0,47}$")


class RoutineConfigError(ValueError):
    """The routine registry is malformed."""


@dataclass(frozen=True, slots=True)
class GoalSpec:
    """The ``kind: goal`` half of a routine (ADR-0002 §7)."""

    repo: str
    base: str
    condition: str
    commands: dict[str, str]  # name -> command; always includes "condition"
    paths: tuple[str, ...]  # globs the proposer may write within
    setup: tuple[str, ...] = ()  # once per fresh checkout
    unprotect: tuple[str, ...] = ()  # globs removed from the protected set
    budget: dict[str, int] = field(default_factory=lambda: dict(GOAL_BUDGET_DEFAULTS))
    max_changed_lines: int = GOAL_MAX_CHANGED_LINES
    model: str | None = None  # proposer model; None = runner default


@dataclass(frozen=True, slots=True)
class Routine:
    """One validated entry from ``routines.yaml``."""

    name: str
    description: str
    schedule: str
    kind: str
    script: str
    args: tuple[str, ...] = ()
    timeout_minutes: int = 30
    jitter_seconds: int = 0
    enabled: bool = True
    extra: dict[str, Any] = field(default_factory=dict)
    goal: GoalSpec | None = None  # populated when kind == "goal"

    @property
    def service_name(self) -> str:
        return f"{UNIT_PREFIX}{self.name}.service"

    @property
    def timer_name(self) -> str:
        return f"{UNIT_PREFIX}{self.name}.timer"


@dataclass(frozen=True, slots=True)
class BacklogEntry:
    """One drainable item of ``config/backlog.yaml`` (ADR-0003 §1)."""

    name: str
    description: str
    goal: GoalSpec
    task: str = ""  # the TASKS.md checkbox line to tick on green, verbatim
    after: tuple[str, ...] = ()  # entries that must be landed first
    raw: dict[str, Any] = field(default_factory=dict)  # as written; hashed

    @property
    def routine_name(self) -> str:
        return f"backlog-{self.name}"


BACKLOG_KEYS: Final[frozenset[str]] = frozenset({"description", "task", "after"})


def load_backlog(path: str | Path = DEFAULT_BACKLOG_PATH) -> list[BacklogEntry]:
    """Load and validate the backlog, in declaration order.

    Same contract as :func:`load_routines`: the first problem raises
    :class:`RoutineConfigError`, so a malformed entry fails CI rather than a
    Sunday. Names are unique, ``after`` names must exist and precede the
    entry (the drain picks in file order, so a later dependency could
    never be landed first).
    """

    config_path = Path(path)
    try:
        raw = yaml.safe_load(config_path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise RoutineConfigError(f"backlog not found: {config_path}") from exc
    except yaml.YAMLError as exc:
        raise RoutineConfigError(f"{config_path}: invalid YAML: {exc}") from exc

    if not isinstance(raw, dict) or "backlog" not in raw:
        raise RoutineConfigError(f"{config_path}: top-level 'backlog:' list required")
    items = raw["backlog"]
    if items is None:
        return []
    if not isinstance(items, list):
        raise RoutineConfigError(f"{config_path}: 'backlog:' must be a list")

    entries: list[BacklogEntry] = []
    seen: set[str] = set()
    for index, item in enumerate(items, 1):
        if not isinstance(item, dict) or not isinstance(item.get("name"), str):
            raise RoutineConfigError(
                f"{config_path}: backlog item {index} must be a mapping with 'name'"
            )
        name = str(item["name"]).strip()
        where = f"{config_path}: backlog '{name}'"
        if not NAME_PATTERN.match(name) or len(name) > 40:
            raise RoutineConfigError(
                f"{where}: name must match {NAME_PATTERN.pattern} and be <= 40 chars"
            )
        if name in seen:
            raise RoutineConfigError(f"{where}: duplicate name")
        unknown = set(item) - BACKLOG_KEYS - GOAL_KEYS - {"name"}
        if unknown:
            raise RoutineConfigError(f"{where}: unknown key(s) {sorted(unknown)}")
        description = str(item.get("description") or "").strip()
        task_raw = item.get("task")
        task = str(task_raw).strip() if task_raw else ""
        after = _str_list(item, "after", where)
        for dep in after:
            if dep == name:
                raise RoutineConfigError(f"{where}: 'after' names itself")
            if dep not in seen:
                raise RoutineConfigError(
                    f"{where}: 'after' names '{dep}', which must be an earlier entry"
                )
        goal = _parse_goal({k: v for k, v in item.items() if k in GOAL_KEYS}, where)
        entries.append(
            BacklogEntry(
                name=name,
                description=description,
                goal=goal,
                task=task,
                after=after,
                raw=dict(item),
            )
        )
        seen.add(name)
    return entries


def load_routines(path: str | Path = DEFAULT_CONFIG_PATH) -> dict[str, Routine]:
    """Load and validate every routine, in declaration order.

    Raises :class:`RoutineConfigError` on the first problem found. A
    registry that fails to load schedules nothing — that is the point: a
    broken file should break ``gen_routine_units.py --check`` in CI, not
    quietly drop a timer on the next deploy.
    """

    config_path = Path(path)
    try:
        raw = yaml.safe_load(config_path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise RoutineConfigError(f"routine registry not found: {config_path}") from exc
    except yaml.YAMLError as exc:
        raise RoutineConfigError(f"{config_path}: invalid YAML: {exc}") from exc

    if not isinstance(raw, dict) or "routines" not in raw:
        raise RoutineConfigError(
            f"{config_path}: top-level 'routines:' mapping required"
        )

    entries = raw["routines"]
    if entries is None:
        return {}
    if not isinstance(entries, dict):
        raise RoutineConfigError(f"{config_path}: 'routines:' must be a mapping")

    routines: dict[str, Routine] = {}
    for name, spec in entries.items():
        routines[str(name)] = _parse_routine(str(name), spec, config_path)
    return routines


def _parse_routine(name: str, spec: object, config_path: Path) -> Routine:
    where = f"{config_path}: routine '{name}'"

    if not NAME_PATTERN.match(name):
        raise RoutineConfigError(
            f"{where}: name must match {NAME_PATTERN.pattern} "
            "(lowercase, digits, hyphens; unit-file safe)"
        )
    if not isinstance(spec, dict):
        raise RoutineConfigError(f"{where}: must be a mapping")

    kind = _required_str(spec, "kind", where)
    if kind in RESERVED_KINDS:
        raise RoutineConfigError(
            f"{where}: kind '{kind}' is reserved and not implemented yet"
        )
    if kind not in KINDS:
        raise RoutineConfigError(
            f"{where}: kind must be one of {sorted(KINDS)}, got '{kind}'"
        )

    goal: GoalSpec | None = None
    if kind == "goal":
        goal = _parse_goal(spec, where)
        # A goal routine is driven by the runner, not a script of its own;
        # run_routine.py dispatches on kind. `script` names the runner so the
        # unit and --dry-run output stay truthful.
        script = str(spec.get("script") or "orchestrator/goal_runner.py")
    else:
        script = _required_str(spec, "script", where)
    if (
        PurePosixPath(script).is_absolute()
        or PureWindowsPath(script).is_absolute()
        or ".." in PurePosixPath(script).parts
        or ".." in PureWindowsPath(script).parts
    ):
        raise RoutineConfigError(
            f"{where}: script must be a repository-relative path, got '{script}'"
        )

    args_raw = spec.get("args", [])
    if args_raw is None:
        args_raw = []
    if kind == "goal" and not args_raw:
        args_raw = [name]  # the runner takes the routine name
    if not isinstance(args_raw, list) or not all(
        isinstance(a, str | int | float) for a in args_raw
    ):
        raise RoutineConfigError(f"{where}: args must be a list of scalars")

    description = " ".join(_required_str(spec, "description", where).split())
    schedule = _required_str(spec, "schedule", where)
    if "\n" in schedule or ";" in schedule:
        raise RoutineConfigError(f"{where}: schedule must be a single OnCalendar value")

    timeout = _int_field(spec, "timeout_minutes", 30, where, minimum=1)
    jitter = _int_field(spec, "jitter_seconds", 0, where, minimum=0)

    enabled = spec.get("enabled", True)
    if not isinstance(enabled, bool):
        raise RoutineConfigError(f"{where}: enabled must be true or false")

    known = {
        "description",
        "schedule",
        "kind",
        "script",
        "args",
        "timeout_minutes",
        "jitter_seconds",
        "enabled",
        *GOAL_KEYS,
    }
    extra = {k: v for k, v in spec.items() if k not in known}

    if goal is not None and timeout <= goal.budget["minutes"]:
        raise RoutineConfigError(
            f"{where}: timeout_minutes ({timeout}) must exceed budget.minutes "
            f"({goal.budget['minutes']}) so systemd never wins the race"
        )

    return Routine(
        name=name,
        description=description,
        schedule=schedule,
        kind=kind,
        script=script,
        args=tuple(str(a) for a in args_raw),
        timeout_minutes=timeout,
        jitter_seconds=jitter,
        enabled=enabled,
        extra=extra,
        goal=goal,
    )


GOAL_KEYS: Final[frozenset[str]] = frozenset(
    {
        "repo",
        "base",
        "condition",
        "commands",
        "paths",
        "setup",
        "unprotect",
        "budget",
        "max_changed_lines",
        "model",
    }
)


def _str_list(spec: dict[str, Any], key: str, where: str) -> tuple[str, ...]:
    raw = spec.get(key, [])
    if raw is None:
        return ()
    if not isinstance(raw, list) or not all(
        isinstance(x, str) and x.strip() for x in raw
    ):
        raise RoutineConfigError(
            f"{where}: '{key}' must be a list of non-empty strings"
        )
    return tuple(x.strip() for x in raw)


def _parse_goal(spec: dict[str, Any], where: str) -> GoalSpec:
    repo = _required_str(spec, "repo", where)
    base = str(spec.get("base") or "main").strip()
    condition = _required_str(spec, "condition", where)

    commands_raw = spec.get("commands") or {}
    if not isinstance(commands_raw, dict) or not all(
        isinstance(k, str) and isinstance(v, str) and v.strip()
        for k, v in commands_raw.items()
    ):
        raise RoutineConfigError(f"{where}: 'commands' must map names to commands")
    commands = {str(k): str(v).strip() for k, v in commands_raw.items()}
    if "condition" in commands and commands["condition"] != condition:
        raise RoutineConfigError(
            f"{where}: commands.condition must equal 'condition' (or be omitted)"
        )
    commands["condition"] = condition
    for cmd_name in commands:
        if not re.fullmatch(r"[a-z][a-z0-9_-]{0,31}", cmd_name):
            raise RoutineConfigError(
                f"{where}: command name '{cmd_name}' must be lowercase/digits/-/_"
            )

    paths = _str_list(spec, "paths", where)
    if not paths:
        raise RoutineConfigError(
            f"{where}: 'paths' (globs the proposer may write) is required"
        )
    for pattern in (*paths, *_str_list(spec, "unprotect", where)):
        if pattern.startswith("/") or ".." in PurePosixPath(pattern).parts:
            raise RoutineConfigError(
                f"{where}: path glob must be repo-relative: {pattern}"
            )

    unprotect = _str_list(spec, "unprotect", where)
    # A file the condition names is protected at run time (ADR-0002 §4). If it
    # is also the thing `paths:` says to edit, every write is refused and the
    # run stalls — the first backlog run did exactly that. Catch it in CI.
    for token in shlex.split(condition):
        posix = PurePosixPath(token.replace("\\", "/"))
        if posix.is_absolute() or not posix.suffix or token.startswith("-"):
            continue  # an interpreter, a flag, a directory or a bare word
        rel = posix.as_posix()
        if any(fnmatch.fnmatch(rel, g.replace("**", "*")) for g in paths) and not any(
            fnmatch.fnmatch(rel, g.replace("**", "*")) for g in unprotect
        ):
            raise RoutineConfigError(
                f"{where}: the condition names '{rel}', which is also in 'paths'; "
                "a file the condition names is protected, so the proposer could "
                "never edit it. Point the condition at the package (directory) "
                f"instead, or list '{rel}' under 'unprotect'."
            )

    budget = dict(GOAL_BUDGET_DEFAULTS)
    budget_raw = spec.get("budget") or {}
    if not isinstance(budget_raw, dict):
        raise RoutineConfigError(f"{where}: 'budget' must be a mapping")
    for key, value in budget_raw.items():
        if key not in GOAL_BUDGET_DEFAULTS:
            raise RoutineConfigError(
                f"{where}: unknown budget key '{key}' "
                f"(want {sorted(GOAL_BUDGET_DEFAULTS)})"
            )
        if isinstance(value, bool) or not isinstance(value, int) or value < 1:
            raise RoutineConfigError(f"{where}: budget.{key} must be an integer >= 1")
        budget[str(key)] = value

    max_lines = _int_field(
        spec, "max_changed_lines", GOAL_MAX_CHANGED_LINES, where, minimum=1
    )
    model_raw = spec.get("model")
    model = str(model_raw).strip() if model_raw else None

    return GoalSpec(
        repo=repo,
        base=base,
        condition=condition,
        commands=commands,
        paths=paths,
        setup=_str_list(spec, "setup", where),
        unprotect=unprotect,
        budget=budget,
        max_changed_lines=max_lines,
        model=model,
    )


def _required_str(spec: dict[str, Any], key: str, where: str) -> str:
    value = spec.get(key)
    if not isinstance(value, str) or not value.strip():
        raise RoutineConfigError(f"{where}: '{key}' is required and must be a string")
    return value.strip()


def _int_field(
    spec: dict[str, Any], key: str, default: int, where: str, *, minimum: int
) -> int:
    value: object = spec.get(key, default)
    if isinstance(value, bool) or not isinstance(value, int):
        raise RoutineConfigError(f"{where}: '{key}' must be an integer >= {minimum}")
    number = int(value)
    if number < minimum:
        raise RoutineConfigError(f"{where}: '{key}' must be an integer >= {minimum}")
    return number


# ─── State on disk ───────────────────────────────────────────


def data_dir() -> Path:
    return Path(os.environ.get("JARVIS_DATA_DIR", "data"))


def routines_root() -> Path:
    """``$JARVIS_DATA_DIR/routines/`` — the parent of every routine state dir.

    Unlike :func:`routine_state_dir` this creates nothing, so a reader
    walking the tree cannot conjure a directory for a routine that has
    never run.
    """

    return data_dir() / "routines"


def routine_state_dir(name: str) -> Path:
    """Where a routine keeps its runs and any state it carries between them.

    ``$JARVIS_DATA_DIR/routines/<name>/`` — outside the release directory,
    so deploys and rollbacks never touch it.
    """

    path = routines_root() / name
    path.mkdir(parents=True, exist_ok=True)
    return path


# ─── systemd units ───────────────────────────────────────────

GENERATED_BANNER: Final[str] = (
    "# Generated from config/routines.yaml by scripts/gen_routine_units.py.\n"
    "# Do not edit by hand: change the registry and regenerate.\n"
)


def render_service(routine: Routine) -> str:
    """The oneshot service a routine's timer triggers.

    Mirrors ``jarvis-briefing.service`` deliberately: same working
    directory, same env file, same venv, logs appended under
    ``~/jarvis-data/logs``. ``JARVIS_PROC`` labels rows in the event log so
    the cockpit shows ``routine`` as the writing process.
    """

    log_stem = f"routine-{routine.name}"
    return (
        f"{GENERATED_BANNER}"
        "[Unit]\n"
        f"Description=JARVIS routine: {routine.name} — {routine.description}\n"
        "\n"
        "[Service]\n"
        "Type=oneshot\n"
        "WorkingDirectory=%h/jarvis\n"
        "EnvironmentFile=%h/jarvis-data/env/jarvis.env\n"
        "Environment=JARVIS_PROC=routine\n"
        f"ExecStart=%h/jarvis-venv/bin/python scripts/run_routine.py {routine.name}\n"
        f"TimeoutStartSec={routine.timeout_minutes + 1}min\n"
        f"StandardOutput=append:%h/jarvis-data/logs/{log_stem}.log\n"
        f"StandardError=append:%h/jarvis-data/logs/{log_stem}.err.log\n"
    )


def render_timer(routine: Routine) -> str:
    lines = [
        GENERATED_BANNER.rstrip("\n"),
        "[Unit]",
        f"Description=JARVIS routine timer: {routine.name}",
        "",
        "[Timer]",
        f"OnCalendar={routine.schedule}",
        "Persistent=true",
    ]
    if routine.jitter_seconds:
        lines.append(f"RandomizedDelaySec={routine.jitter_seconds}")
    lines += [
        f"Unit={routine.service_name}",
        "",
        "[Install]",
        "WantedBy=timers.target",
        "",
    ]
    return "\n".join(lines)


def render_units(routines: dict[str, Routine]) -> dict[str, str]:
    """``{unit file name: contents}`` for every routine, enabled or not.

    Disabled routines still get units so a flip of ``enabled`` is a one-line
    change; ``remote_install.sh`` reads ``enabled`` through the generated
    ``.timer`` file's presence of ``# jarvis-routine-enabled: false`` marker.
    """

    units: dict[str, str] = {}
    for routine in routines.values():
        units[routine.service_name] = render_service(routine)
        timer = render_timer(routine)
        if not routine.enabled:
            timer = f"# jarvis-routine-enabled: false\n{timer}"
        units[routine.timer_name] = timer
    return units
