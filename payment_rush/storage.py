"""Validated, local-only player profile and run history; migrates best scores from v0.1."""
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import tempfile
from .engine import ALL_RECORD_MODES, DIFFICULTIES, HISTORICAL_MODES, PLAYABLE_MODES
from .payment_details import RULESETS

ACHIEVEMENTS = {
    "first_shift": ("First Shift", "Complete a timed shift."),
    "perfect": ("Zero Defects", "Complete a shift without a routing or SLA error."),
    "combo": ("Flow State", "Route 20 payments correctly in a row."),
    "fraud": ("Fraud Hunter", "Review or reject 25 payments across finished runs."),
    "firefighter": ("Firefighter", "Activate failover 5 times."),
    "safe_retry": ("Exactly Once", "Safely retry 5 confirmed unsettled payments."),
    "architect": ("Architect", "Purchase 4 upgrades in one finished run."),
    "cto": ("CTO", "Complete all eight career missions."),
    "crisis_manager": ("Crisis Manager", "Win a shift in which at least three incidents end."),
    "reliable_operator": ("Reliable Operator", "Win five Standard Arcade shifts."),
}
LEGACY_ACHIEVEMENTS = {
    "survivor": ("Survivor", "Survive at least 3 minutes in survival mode."),
    "daily": ("Daily Operator", "Complete a daily challenge."),
}
COUNTERS = (
    "runs",
    "correct",
    "risk",
    "failovers",
    "retries",
    "incidents",
    "best_incidents_won",
    "arcade_wins",
)
HISTORY_LIMIT = 50
VALID_GRADES = ("S", "A", "B", "C", "D")
VALID_THEMES = ("classic", "matrix", "amber", "ice", "navy")
VALID_DISPLAY_MODES = ("auto", "classic", "enhanced")


def data_dir():
    override = os.environ.get("PAYMENT_RUSH_DATA_DIR")
    if override:
        return Path(override)
    if os.name == "nt":
        return Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "payment-rush"
    return Path(os.environ.get("XDG_DATA_HOME") or (Path.home() / ".local/share")) / "payment-rush"


def is_legacy_record_key(key):
    """Return True if a personal-best key belongs to a retired historical mode."""
    return isinstance(key, str) and key.split(":")[0] in HISTORICAL_MODES


def is_legacy_mode(mode):
    """Return True if a mode ID belongs to a retired historical mode."""
    return mode in HISTORICAL_MODES


def fresh():
    return {
        "best": {},
        "career_unlocked": 1,
        "career_completed": [],
        "daily": {},
        "achievements": [],
        "legacy_achievements": [],
        "stats": {key: 0 for key in COUNTERS},
        "theme": "classic",
        "history": [],
    }


def _parse_integer(token):
    try:
        return int(token)
    except ValueError:
        # A number beyond Python's digit limit should invalidate only that field.
        return None


def decode_profile(text):
    return json.loads(text, parse_int=_parse_integer)


def _read(path):
    try:
        data = decode_profile(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _num(v, default=0):
    return v if type(v) is int and v >= 0 else default


def _float(v, default=0.0, hi=100000.0):
    if type(v) in (int, float) and 0 <= v <= hi:
        return round(float(v), 1)
    return default


def best_record_key(mode, difficulty, stage=1, ruleset="standard"):
    """Return canonical best-score key, separating Operations records by difficulty."""
    if ruleset == "operations":
        return f"{mode}:operations:{difficulty}"
    return f"{mode}:{difficulty}" + (f":{stage}" if mode == "career" else "")


def _validate_history_entry(entry):
    if not isinstance(entry, dict):
        return None
    mode = entry.get("mode")
    diff = entry.get("difficulty")
    if mode not in ALL_RECORD_MODES or not isinstance(diff, str) or diff not in DIFFICULTIES:
        return None
    ts = entry.get("timestamp")
    if not isinstance(ts, str) or not (10 <= len(ts) <= 32):
        ts = ""
    stage = _num(entry.get("stage"), 1)
    stage = max(1, min(8, stage))
    grade = entry.get("grade") if entry.get("grade") in VALID_GRADES else "C"
    ruleset = entry.get("ruleset") if entry.get("ruleset") in RULESETS else "standard"
    return {
        "timestamp": ts,
        "mode": mode,
        "ruleset": ruleset,
        "difficulty": diff,
        "stage": stage,
        "score": _num(entry.get("score"), 0),
        "accuracy": _float(entry.get("accuracy"), 0.0, 100.0),
        "availability": _float(entry.get("availability"), 100.0, 100.0),
        "best_combo": _num(entry.get("best_combo"), 0),
        "duration_seconds": _float(entry.get("duration_seconds"), 0.0, 86400.0),
        "grade": grade,
        "won": bool(entry.get("won", False)),
        "seed": _num(entry.get("seed"), 0),
    }


def validate_profile(raw, legacy_scores=None):
    """Sanitize and migrate untrusted profile JSON (disk or browser localStorage)."""
    p = fresh()
    if isinstance(legacy_scores, dict):
        for k, v in legacy_scores.items():
            if k in DIFFICULTIES:
                p["best"]["arcade:" + k] = _num(v)
    if not isinstance(raw, dict):
        return p
    best = raw.get("best")
    if isinstance(best, dict):
        for k, v in best.items():
            if isinstance(k, str) and k.split(":")[0] in ALL_RECORD_MODES and len(k) < 80:
                p["best"][k] = max(p["best"].get(k, 0), _num(v))
    career = raw.get("career_completed", [])
    if isinstance(career, list):
        p["career_completed"] = sorted({i for i in career if type(i) is int and 1 <= i <= 8})
    p["career_unlocked"] = max(
        1,
        min(8, _num(raw.get("career_unlocked"), 1), max(p["career_completed"], default=0) + 1),
    )
    daily = raw.get("daily")
    if isinstance(daily, dict):
        p["daily"] = {k: _num(v) for k, v in sorted(daily.items())[-90:] if isinstance(k, str) and len(k) == 10}
    raw_achievements = raw.get("achievements", [])
    raw_legacy = raw.get("legacy_achievements", [])
    legacy_found = set()
    if isinstance(raw_achievements, list):
        for item in raw_achievements:
            if isinstance(item, str) and item in LEGACY_ACHIEVEMENTS:
                legacy_found.add(item)
    if isinstance(raw_legacy, list):
        for item in raw_legacy:
            if isinstance(item, str) and item in LEGACY_ACHIEVEMENTS:
                legacy_found.add(item)
    p["legacy_achievements"] = [k for k in LEGACY_ACHIEVEMENTS if k in legacy_found]
    if isinstance(raw_achievements, list):
        active_found = {item for item in raw_achievements if isinstance(item, str) and item in ACHIEVEMENTS}
        p["achievements"] = [k for k in ACHIEVEMENTS if k in active_found]
    stats = raw.get("stats")
    if isinstance(stats, dict):
        p["stats"] = {k: _num(stats.get(k)) for k in COUNTERS}
    if raw.get("theme") in VALID_THEMES:
        p["theme"] = raw["theme"]
    if raw.get("display_mode") in VALID_DISPLAY_MODES:
        p["display_mode"] = raw["display_mode"]
    if raw.get("tutorial_v1_seen") is True:
        p["tutorial_v1_seen"] = True
    if raw.get("operations_practice_seen") is True:
        p["operations_practice_seen"] = True
    history = raw.get("history", [])
    if isinstance(history, list):
        cleaned = []
        for item in history:
            valid = _validate_history_entry(item)
            if valid is not None:
                cleaned.append(valid)
                if len(cleaned) == HISTORY_LIMIT:
                    break
        p["history"] = cleaned
    return p


def load_profile(directory=None):
    directory = Path(directory) if directory is not None else data_dir()
    return validate_profile(_read(directory / "profile.json"), _read(directory / "scores.json"))


def save_profile(profile, directory=None):
    directory = Path(directory) if directory is not None else data_dir()
    temp = None
    try:
        directory.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=directory, delete=False) as out:
            temp = Path(out.name)
            json.dump(profile, out, indent=2)
        os.replace(temp, directory / "profile.json")
        return True
    except OSError:
        return False
    finally:
        if temp:
            try:
                temp.unlink(missing_ok=True)
            except OSError:
                pass


def record_run(profile, g, day=None, timestamp=None):
    """Call once for a completed/failed run; do not record demos/sandbox/retired modes."""
    if g.mode not in PLAYABLE_MODES or g.mode == "sandbox" or not g.over:
        return []
    ruleset = getattr(g, "ruleset", "standard")
    if ruleset not in RULESETS:
        ruleset = "standard"
    key = best_record_key(g.mode, g.difficulty, g.stage, ruleset)
    profile["best"][key] = max(g.score, profile["best"].get(key, 0))

    report = g.shift_report()
    ts = timestamp or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    history = profile.setdefault("history", [])
    history.insert(0, {
        "timestamp": ts,
        "mode": g.mode,
        "ruleset": ruleset,
        "difficulty": g.difficulty,
        "stage": g.stage if g.mode == "career" else g.level,
        "score": g.score,
        "accuracy": round(g.accuracy, 1),
        "availability": round(g.availability, 1),
        "best_combo": g.best_combo,
        "duration_seconds": round(g.time, 1),
        "grade": report["grade"],
        "won": bool(g.won),
        "seed": g.seed,
    })
    del history[HISTORY_LIMIT:]

    # Exclude Operations from existing career unlocks, stats, and achievements for this release.
    if ruleset == "operations":
        return []

    if g.mode == "career" and g.won:
        if g.stage not in profile["career_completed"]:
            profile["career_completed"].append(g.stage)
        profile["career_unlocked"] = max(profile["career_unlocked"], min(8, g.stage + 1))
    stats = profile["stats"]
    for k, v in {
        "runs": 1,
        "correct": g.correct,
        "risk": g.reviewed + g.rejected,
        "failovers": g.failovers,
        "retries": g.retries,
        "incidents": g.recovered,
    }.items():
        stats[k] = stats.get(k, 0) + v
    if g.mode in ("arcade", "career") and g.won:
        stats["best_incidents_won"] = max(stats.get("best_incidents_won", 0), g.recovered)
    if g.mode == "arcade" and g.won:
        stats["arcade_wins"] = stats.get("arcade_wins", 0) + 1

    checks = {
        "first_shift": g.won,
        "perfect": g.won and g.wrong + g.missed == 0,
        "combo": g.best_combo >= 20,
        "fraud": stats["risk"] >= 25,
        "firefighter": stats["failovers"] >= 5,
        "safe_retry": stats["retries"] >= 5,
        "architect": sum(g.upgrades) >= 4,
        "cto": len(set(profile["career_completed"])) == 8,
        "crisis_manager": g.mode in ("arcade", "career") and g.won and g.recovered >= 3,
        "reliable_operator": stats.get("arcade_wins", 0) >= 5,
    }
    new = [k for k, yes in checks.items() if yes and k not in profile["achievements"]]
    profile["achievements"].extend(new)
    return new


def achievement_progress(profile):
    """Return dynamic progress counters for cumulative achievements."""
    stats = profile.get("stats", {})
    career_done = len(set(profile.get("career_completed", [])))
    unlocked = set(profile.get("achievements", []))
    cumulative = {
        "fraud": (stats.get("risk", 0), 25),
        "firefighter": (stats.get("failovers", 0), 5),
        "safe_retry": (stats.get("retries", 0), 5),
        "cto": (career_done, 8),
        "crisis_manager": (stats.get("best_incidents_won", 0), 3),
        "reliable_operator": (stats.get("arcade_wins", 0), 5),
    }
    out = {}
    for key in ACHIEVEMENTS:
        if key in cumulative:
            cur, target = cumulative[key]
            cur = target if key in unlocked else min(cur, target)
            out[key] = {"current": cur, "target": target}
        else:
            out[key] = None
    return out
