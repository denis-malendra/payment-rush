"""Personal performance from the existing validated, newest-first run history."""

from collections import defaultdict
from pathlib import Path

from .engine import DIFFICULTIES
from .payment_details import RULESETS, RULESET_LABELS
from .storage import (
    HISTORY_LIMIT, VALID_GRADES, _float, _num, _read, _validate_history_entry,
    data_dir, validate_profile,
)


METRIC_NOTES = (
    "N = shifts. Accuracy and availability are averages per shift.",
    "Partial rows list known metric counts. A dash means unavailable.",
    "Score change needs 2+ shifts and both endpoint scores.",
)


def validate_performance_profile(raw, legacy_scores=None):
    """Validate a profile while keeping unknown performance metrics absent."""
    if not isinstance(raw, dict) or not isinstance(raw.get("history"), list):
        return validate_profile(raw, legacy_scores)
    profile = validate_profile({**raw, "history": []}, legacy_scores)
    for entry in raw["history"]:
        run = _validate_history_entry(entry)
        if run is None:
            continue
        for metric in ("score", "best_combo"):
            if _num(entry.get(metric), None) is None:
                del run[metric]
        for metric in ("accuracy", "availability"):
            if _float(entry.get(metric), None, 100.0) is None:
                del run[metric]
        if entry.get("grade") not in VALID_GRADES:
            del run["grade"]
        profile["history"].append(run)
        if len(profile["history"]) == HISTORY_LIMIT:
            break
    return profile


def load_performance_history(directory=None):
    directory = Path(directory) if directory is not None else data_dir()
    raw = _read(directory / "profile.json")
    return validate_performance_profile({"history": raw.get("history")})["history"]


def retained_performance_history(history, saved):
    """Recover sparse startup rows still present after prepending new shifts."""
    normalized = [_validate_history_entry(run) for run in saved]
    for start in range(max(0, len(history) - len(saved)), len(history)):
        retained = len(history) - start
        if history[start:] == normalized[:retained]:
            return history[:start] + saved[:retained]
    return history


def _average_percent(values):
    return f"{sum(values) / len(values):.1f}%" if values else None


def summarize_performance(history):
    groups = defaultdict(list)
    for run in history:
        mode = run["mode"]
        if mode in ("arcade", "career"):
            mission = run["stage"] if mode == "career" else 0
            groups[mode, run["ruleset"], run["difficulty"], mission].append(run)

    def order(key):
        mode, ruleset, difficulty, mission = key
        return mode, RULESETS.index(ruleset), list(DIFFICULTIES).index(difficulty), mission

    summaries = []
    included = 0
    for mode, ruleset, difficulty, mission in sorted(groups, key=order):
        runs = groups[mode, ruleset, difficulty, mission]
        count = len(runs)
        included += count
        mode_label = f"Career {mission}" if mission else "Arcade"
        newest_score, oldest_score = runs[0].get("score"), runs[-1].get("score")
        values = {
            metric: [run[metric] for run in runs if metric in run]
            for metric in ("accuracy", "availability", "best_combo", "grade", "score")
        }
        group = {
            "label": f"{mode_label} / {RULESET_LABELS[ruleset]} / {difficulty.title()}",
            "samples": count,
            "accuracy": _average_percent(values["accuracy"]),
            "availability": _average_percent(values["availability"]),
            "best_combo": max(values["best_combo"], default=None),
            "best_grade": min(values["grade"], key=VALID_GRADES.index, default=None),
            "score_change": (
                f"{newest_score - oldest_score:+,}"
                if count > 1 and newest_score is not None and oldest_score is not None else None
            ),
        }
        counts = {metric: len(observed) for metric, observed in values.items()}
        if any(known < count for known in counts.values()):
            group["metric_samples"] = counts
        summaries.append(group)

    return {
        "history_note": f"{included} summarized / {len(history)} retained shifts (limit {HISTORY_LIMIT}).",
        "groups": summaries,
    }
