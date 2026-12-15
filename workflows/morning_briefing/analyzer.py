"""Briefing analyzer: finds anomalies, conflicts, and callbacks."""

import os
from datetime import date

# The restaurant closes one night a week, so a Monday briefing normally sees
# a two-day-old ledger. Past this many days, the feed has stopped.
DEFAULT_ATLAS_STALE_DAYS = 3


def atlas_stale_days() -> int:
    try:
        return max(1, int(os.environ.get("ATLAS_STALE_DAYS", "")))
    except ValueError:
        return DEFAULT_ATLAS_STALE_DAYS


def atlas_alerts(atlas: object, stale_days: int | None = None) -> list[str]:
    """Alarm lines for a stale or silent Atlas. Empty when all is well.

    Deterministic on purpose: these are appended to the briefing verbatim,
    not handed to the model to mention or skip. A feed that stopped for two
    weeks in October 2026 went unnoticed because nothing said so.
    """
    if not isinstance(atlas, dict):
        return []  # Atlas is not registered: nothing to watch.
    if atlas.get("status") != "ok":
        return [
            "Atlas alert: the restaurant service did not answer this morning, "
            "so I cannot tell whether its ledger is current."
        ]

    limit = stale_days if stale_days is not None else atlas_stale_days()
    last = atlas.get("last_service_date")
    days = atlas.get("days_since_last_service")
    if last is None or not isinstance(days, int):
        return ["Atlas alert: the restaurant ledger has no service nights on record."]
    if days <= limit:
        return []
    try:
        day = date.fromisoformat(str(last))
    except ValueError:
        spoken = str(last)
    else:
        # No %-d: a glibc extension that raises on Windows' strftime.
        spoken = f"{day:%A, %B} {day.day}"
    return [
        f"Atlas alert: no nightly report has reached the ledger since {spoken}. "
        f"That is {days} days. The report feed may have stopped."
    ]


# A Decision counts as new for this many days after Atlas first emitted it.
# Two, so one that appears after a Saturday is still mentioned on Monday.
DECISION_NEW_DAYS = 2
MAX_DECISION_LINES = 3

_URGENT = ("critical", "high")


def _week_named(value: object) -> str:
    """'the week of November 2' from an ISO date, or '' when unusable."""
    try:
        day = date.fromisoformat(str(value))
    except ValueError:
        return ""
    return f"the week of {day.strftime('%B')} {day.day}"


def _moved(evidence: object) -> str:
    """One sentence from the week-over-week citation, or '' when unusable.

    'In the latest full week, net sales fell 7.8% against the week before.'
    When Atlas skipped a week (one with a missing night) the comparison is
    with an earlier week, and the sentence names that week instead.
    """
    if not isinstance(evidence, list):
        return ""
    first = next(
        (
            item
            for item in evidence
            if isinstance(item, dict)
            and str(item.get("basis", "")).startswith("latest full week")
        ),
        None,
    )
    if first is None:
        return ""
    change = first.get("change_pct")
    metric = first.get("metric")
    if isinstance(change, bool) or not isinstance(change, int | float) or not metric:
        return ""
    if change == 0:
        what = f"{metric} was flat"
    else:
        what = f"{metric} {'rose' if change > 0 else 'fell'} {abs(change):g}%"

    against = "the week before"
    if first.get("weeks_skipped_between"):
        against = _week_named(first.get("compared_with_week_of"))
        if not against:
            return ""
    return f" In the latest full week, {what} against {against}."


def atlas_decision_lines(decisions: object) -> list[str]:
    """Briefing lines for new, high-priority Atlas Decisions. Often empty.

    Deterministic, like the alarm: appended verbatim so the model can neither
    drop one nor dress it up. Only what Atlas sent is used, and Atlas sends
    relative figures only. A Decision is mentioned while it is new and then
    left to be asked about, so the briefing does not repeat itself all week.
    """
    if not isinstance(decisions, dict) or decisions.get("status") != "ok":
        return []
    items = decisions.get("decisions")
    if not isinstance(items, list):
        return []

    fresh = [
        item
        for item in items
        if isinstance(item, dict)
        and item.get("priority") in _URGENT
        and isinstance(item.get("days_since_first_emitted"), int)
        and 0 <= item["days_since_first_emitted"] <= DECISION_NEW_DAYS
        and item.get("summary")
    ]
    lines: list[str] = []
    for item in fresh[:MAX_DECISION_LINES]:
        line = f"Atlas decision, {item['priority']} priority: {item['summary']}"
        line += _moved(item.get("evidence"))
        lines.append(line)
    extra = len(fresh) - len(lines)
    if extra > 0:
        noun = "Decision" if extra == 1 else "Decisions"
        lines.append(
            f"Atlas has {extra} more new high-priority {noun}; ask me for them."
        )
    return lines


class BriefingAnalyzer:
    """Identifies anomalies, conflicts, and callbacks worth surfacing."""

    def __init__(self, memory, brain_client):
        self.memory = memory
        self.client = brain_client

    def analyze(self, collected: dict) -> dict:
        return {
            "conflicts": self._find_conflicts(collected.get("calendar")),
            "callbacks": self._find_callbacks(collected),
            "anomalies": self._find_anomalies(collected),
            "priorities": self._rank_priorities(collected),
            "alerts": atlas_alerts(collected.get("atlas")),
            "decision_lines": atlas_decision_lines(collected.get("atlas_decisions")),
        }

    def _find_conflicts(self, calendar) -> list:
        """Cross-reference calendar with past mentions in conversation."""
        if not calendar or not isinstance(calendar, list):
            return []

        conflicts = []
        for event in calendar:
            if not isinstance(event, dict):
                continue
            related = self.memory.episodic.search(
                event.get("title", ""), k=3
            )
            for r in related:
                if any(
                    word in r["summary"].lower()
                    for word in [
                        "moved",
                        "rescheduled",
                        "canceled",
                        "conflict",
                    ]
                ):
                    conflicts.append(
                        {
                            "event": event["title"],
                            "context": r["summary"],
                            "date_mentioned": r["date"],
                        }
                    )
                    break
        return conflicts

    def _find_callbacks(self, collected: dict) -> list:
        """Things the user previously asked JARVIS to follow up on."""
        callbacks = []
        tracking_facts = self.memory.semantic.search(
            "user wants to be informed about", k=10, category="tracking"
        )

        for fact in tracking_facts:
            for category, data in collected.items():
                if data and self._is_relevant(fact, str(data)):
                    callbacks.append(
                        {"tracked": fact, "update_in": category}
                    )
        return callbacks

    def _is_relevant(self, fact: str, data_str: str) -> bool:
        """Quick keyword overlap heuristic."""
        fact_keywords = set(fact.lower().split()) - {
            "the",
            "a",
            "an",
            "user",
            "wants",
            "to",
            "be",
            "informed",
            "about",
        }
        data_lower = data_str.lower()
        return sum(1 for kw in fact_keywords if kw in data_lower) >= 2

    def _find_anomalies(self, collected: dict) -> list:
        """Things outside the user's normal patterns."""
        anomalies = []

        weather = collected.get("weather")
        if isinstance(weather, dict) and weather.get("temp_f"):
            temp = weather["temp_f"]
            if temp < 35 or temp > 90:
                anomalies.append(f"Unusual temperature: {temp}F")

        traffic = collected.get("traffic")
        if isinstance(traffic, dict) and traffic.get("delay_minutes", 0) > 15:
            anomalies.append(
                f"Commute is {traffic['delay_minutes']} min slower than typical"
            )

        messages = collected.get("messages")
        if isinstance(messages, dict) and messages.get("count", 0) > 10:
            anomalies.append(
                f"{messages['count']} unread messages - heavier than usual"
            )

        return anomalies

    def _rank_priorities(self, collected: dict) -> list:
        """What deserves the user's attention first today."""
        priorities = []

        cal = collected.get("calendar")
        if isinstance(cal, list) and cal:
            priorities.append(
                {"type": "first_meeting", "what": cal[0], "rank": 1}
            )

        msgs = collected.get("messages")
        if isinstance(msgs, dict) and msgs.get("urgent"):
            priorities.append(
                {
                    "type": "urgent_message",
                    "what": msgs["urgent"][0],
                    "rank": 1,
                }
            )

        return sorted(priorities, key=lambda p: p["rank"])
