"""The scenario file (phase 3a) -- a small JSON sidecar to a plan that holds a
sun study: the day of the year, the time of day, and the UTC offset the sun is
computed for. It is SEPARATE from the plan and has its own unsaved flag; nothing
here touches the plan document or the v6 schema.

MINIMAL NOW, GROWS LATER. The on-disk shape is already an OGC Moving Features
skeleton (`type: "MovingFeatureCollection"`, an empty `features` list, and a
`floorplanner` foreign member) so the avatar work ruled in 0415 drops its
`MovingPoint` features and walking speed into the SAME file without a format
break. 3a fills only the foreign member's `sun` block and a light plan-match
(the full OGC treatment, the packaged schema and the warn-on-mismatch open
semantics are 0415's R2/R6/R7). See [[site-location-phase2]].

A `Scenario` is pure data; `save`/`load` are the only I/O. `plan_hash` is the
plan-match key: the sha256 of the plan's canonical `snapshot()` JSON.
"""
from __future__ import annotations

import datetime as _dt
import hashlib
import json
from dataclasses import dataclass, field
from pathlib import Path

FORMAT = "floorplanner-scenario"
VERSION = 1
DEFAULT_TIME_MIN = 12 * 60              # noon


def plan_hash(snapshot: dict) -> str:
    """The sha256 (hex) of a plan `snapshot()` document, canonicalised (sorted
    keys, no incidental whitespace) so the same plan always hashes the same."""
    blob = json.dumps(snapshot, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False)
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


def _fmt_time(minutes: int) -> str:
    minutes = int(minutes) % 1440
    return f"{minutes // 60:02d}:{minutes % 60:02d}"


def _parse_time(text: str) -> int:
    h, _, m = str(text).partition(":")
    return (int(h) * 60 + int(m or 0)) % 1440


@dataclass
class Scenario:
    """A sun study: the date, the time of day (minutes past local midnight), and
    the UTC offset (hours, east positive) the sun is computed for, plus the
    plan it was saved against."""
    date: _dt.date = field(default_factory=lambda: _dt.date.today())
    time_min: int = DEFAULT_TIME_MIN
    utc_offset_hours: float = 0.0
    plan_file: str = ""
    plan_sha256: str = ""

    # -- the datetime the sun is computed at --------------------------------
    def local_datetime(self) -> _dt.datetime:
        return _dt.datetime(self.date.year, self.date.month, self.date.day,
                            self.time_min // 60, self.time_min % 60)

    # -- (de)serialisation, OGC skeleton ------------------------------------
    def to_doc(self) -> dict:
        return {
            "type": "MovingFeatureCollection",
            "features": [],
            "floorplanner": {
                "format": FORMAT,
                "version": VERSION,
                "plan": {"file": self.plan_file, "sha256": self.plan_sha256},
                "sun": {
                    "date": self.date.isoformat(),
                    "time": _fmt_time(self.time_min),
                    "utc_offset_hours": float(self.utc_offset_hours),
                },
            },
        }

    @classmethod
    def from_doc(cls, doc: dict) -> "Scenario":
        fp = (doc or {}).get("floorplanner") or {}
        if fp.get("format") != FORMAT:
            raise ValueError("not a floorplanner-scenario file")
        sun = fp.get("sun") or {}
        plan = fp.get("plan") or {}
        try:
            date = _dt.date.fromisoformat(str(sun.get("date")))
        except (TypeError, ValueError):
            date = _dt.date.today()
        return cls(
            date=date,
            time_min=_parse_time(sun.get("time", "12:00")),
            utc_offset_hours=float(sun.get("utc_offset_hours", 0.0) or 0.0),
            plan_file=str(plan.get("file", "") or ""),
            plan_sha256=str(plan.get("sha256", "") or ""),
        )

    def matches_plan(self, snapshot: dict) -> bool:
        """True when this scenario was saved against the given plan (same hash).
        An empty stored hash (never matched to a plan) counts as a match, so a
        fresh scenario is not reported as mismatched."""
        return not self.plan_sha256 or self.plan_sha256 == plan_hash(snapshot)


def save(scenario: Scenario, path, snapshot: dict | None = None) -> None:
    """Write `scenario` to `path`. When a plan `snapshot` is given, the
    plan-match (file name + hash) is refreshed from it first."""
    path = Path(path)
    if snapshot is not None:
        scenario.plan_sha256 = plan_hash(snapshot)
    text = json.dumps(scenario.to_doc(), indent=2, ensure_ascii=False)
    path.write_text(text + "\n", encoding="utf-8")


def load(path) -> Scenario:
    """Read a scenario file. Raises ValueError on a file that is not one."""
    doc = json.loads(Path(path).read_text(encoding="utf-8"))
    return Scenario.from_doc(doc)
