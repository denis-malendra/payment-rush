"""Local score storage; failures never prevent playing."""
import json
import os
from pathlib import Path
import tempfile


def score_path():
    root = os.environ.get("PAYMENT_RUSH_DATA_DIR")
    if not root:
        if os.name == "nt":
            root = os.environ.get("LOCALAPPDATA") or str(Path.home())
        else:
            root = os.environ.get("XDG_DATA_HOME") or str(Path.home() / ".local" / "share")
        root = str(Path(root) / "payment-rush")
    return Path(root) / "scores.json"


def load_scores(path=None):
    try:
        data = json.loads((path or score_path()).read_text(encoding="utf-8"))
        return {k: v for k, v in data.items() if k in ("easy", "normal", "hard") and type(v) is int and v >= 0}
    except (OSError, ValueError, AttributeError):
        return {}


def save_score(difficulty, score, path=None):
    path = path or score_path()
    scores = load_scores(path)
    scores[difficulty] = max(score, scores.get(difficulty, 0))
    temp_path = None
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as out:
            temp_path = Path(out.name)
            json.dump(scores, out)
        os.replace(temp_path, path)
        return True
    except OSError:
        return False
    finally:
        if temp_path:
            try:
                temp_path.unlink(missing_ok=True)
            except OSError:
                pass
