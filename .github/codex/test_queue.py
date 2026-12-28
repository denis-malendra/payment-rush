"""Run with python .github/codex/test_queue.py."""
import runpy
from datetime import datetime, timezone
from pathlib import Path

controller = runpy.run_path(str(Path(__file__).with_name("pipeline.py")))
now = datetime(2026, 6, 1, tzinfo=timezone.utc)


def key(n, p, due=None, points=None):
    row = dict(priority={"name": p}, deadline=due, estimate=points)
    if "ranked" in controller:
        row["priority"] = p
        return controller["rank"](n, row, now)
    return controller["rank"]((n, row), now)


assert key(8, "P0") < key(1, "P1", "2026-05-01")
assert key(8, "P3", "2026-05-31") < key(2, "P1", "2026-06-02")
assert key(8, "P2", "2026-06-04T00:00:00Z") < key(1, "P1")
assert key(8, "P2", "2026-06-04T00:00:01Z") > key(1, "P1")
assert key(8, "P2", points=1) < key(1, "P2", points=3)
assert key(1, "P1", points=8) < key(2, "P1", points=8) < key(1, "P1")
assert key(1, "P1") < key(2, "P1") < key(1, "P2") < key(1, "P3")
assert controller["assessment"]({})
assert controller["assessment"]({"estimate": 8})
assert not controller["assessment"]({"estimate": 5})
