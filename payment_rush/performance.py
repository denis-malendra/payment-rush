"""Personal performance from the existing validated, newest-first run history."""

from collections import defaultdict

from .engine import DIFFICULTIES
from .payment_details import RULESETS, RULESET_LABELS
from .storage import HISTORY_LIMIT, VALID_GRADES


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
        summaries.append({
            "label": f"{mode_label} / {RULESET_LABELS[ruleset]} / {difficulty.title()}",
            "samples": count,
            "accuracy": f"{sum(run['accuracy'] for run in runs) / count:.1f}%",
            "availability": f"{sum(run['availability'] for run in runs) / count:.1f}%",
            "best_combo": max(run["best_combo"] for run in runs),
            "best_grade": min((run["grade"] for run in runs), key=VALID_GRADES.index),
            "score_change": f"{runs[0]['score'] - runs[-1]['score']:+,}" if count > 1 else None,
        })

    return {
        "history_note": f"{included} summarized / {len(history)} retained shifts (limit {HISTORY_LIMIT}).",
        "groups": summaries,
    }
