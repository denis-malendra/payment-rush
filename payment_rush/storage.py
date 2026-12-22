"""Validated, local-only player profile; migrates best scores from v0.1."""
import json
import os
from pathlib import Path
import tempfile
from .engine import MODES, DIFFICULTIES

ACHIEVEMENTS = {
    "first_shift": ("First Shift", "Complete a timed shift."),
    "perfect": ("Zero Defects", "Complete a shift without a routing or SLA error."),
    "combo": ("Flow State", "Route 20 payments correctly in a row."),
    "fraud": ("Fraud Hunter", "Review or reject 25 payments across finished runs."),
    "firefighter": ("Firefighter", "Activate failover 5 times."),
    "safe_retry": ("Exactly Once", "Safely retry 5 confirmed unsettled payments."),
    "architect": ("Architect", "Purchase 4 upgrades in one finished run."),
    "cto": ("CTO", "Complete all eight career missions."),
    "survivor": ("Survivor", "Survive at least 3 minutes in survival mode."),
    "daily": ("Daily Operator", "Complete a daily challenge."),
}
COUNTERS = ("runs","correct","risk","failovers","retries","incidents")

def data_dir():
    override = os.environ.get("PAYMENT_RUSH_DATA_DIR")
    if override: return Path(override)
    if os.name == "nt":
        return Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "payment-rush"
    return Path(os.environ.get("XDG_DATA_HOME") or (Path.home()/".local/share")) / "payment-rush"

def fresh():
    return {"best": {}, "career_unlocked": 1, "career_completed": [], "daily": {},
            "achievements": [], "stats": {key:0 for key in COUNTERS}, "theme": "classic"}

def _read(path):
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError): return {}

def _num(v,default=0): return v if type(v) is int and v >= 0 else default

def load_profile(directory=None):
    directory = Path(directory) if directory is not None else data_dir()
    raw = _read(directory/"profile.json")
    p = fresh()
    for k,v in _read(directory/"scores.json").items():
        if k in DIFFICULTIES: p["best"]["arcade:"+k] = _num(v)
    best = raw.get("best")
    if isinstance(best,dict):
        for k,v in best.items():
            if isinstance(k,str) and k.split(":")[0] in MODES and len(k)<80:
                p["best"][k] = max(p["best"].get(k,0),_num(v))
    career = raw.get("career_completed",[])
    if isinstance(career,list):
        p["career_completed"] = sorted({i for i in career if type(i) is int and 1<=i<=8})
    p["career_unlocked"] = max(1,min(8,_num(raw.get("career_unlocked"),1), max(p["career_completed"],default=0)+1))
    daily = raw.get("daily")
    if isinstance(daily,dict):
        p["daily"] = {k:_num(v) for k,v in sorted(daily.items())[-90:] if isinstance(k,str) and len(k)==10}
    achievements = raw.get("achievements",[])
    if isinstance(achievements,list):
        p["achievements"] = [k for k in ACHIEVEMENTS if k in achievements]
    stats = raw.get("stats")
    if isinstance(stats,dict):
        p["stats"] = {k:_num(stats.get(k)) for k in COUNTERS}
    if raw.get("theme") in ("classic","matrix","amber","ice"): p["theme"] = raw["theme"]
    return p

def save_profile(profile,directory=None):
    directory = Path(directory) if directory is not None else data_dir()
    temp = None
    try:
        directory.mkdir(parents=True,exist_ok=True)
        with tempfile.NamedTemporaryFile(mode="w",encoding="utf-8",dir=directory,delete=False) as out:
            temp = Path(out.name)
            json.dump(profile,out,indent=2)
        os.replace(temp,directory/"profile.json")
        return True
    except OSError: return False
    finally:
        if temp:
            try: temp.unlink(missing_ok=True)
            except OSError: pass

def record_run(profile,g,day=None):
    """Call once for a completed/failed run; do not record demos/sandbox."""
    if g.mode=="sandbox" or not g.over: return []
    key = f"{g.mode}:{g.difficulty}" + (f":{g.stage}" if g.mode=="career" else "")
    if g.mode=="daily" and day:
        profile["daily"][day] = max(g.score,profile["daily"].get(day,0))
    profile["best"][key] = max(g.score,profile["best"].get(key,0))
    if g.mode=="career" and g.won:
        if g.stage not in profile["career_completed"]: profile["career_completed"].append(g.stage)
        profile["career_unlocked"] = max(profile["career_unlocked"],min(8,g.stage+1))
    stats = profile["stats"]
    for k,v in {"runs":1,"correct":g.correct,"risk":g.reviewed+g.rejected,
                "failovers":g.failovers,"retries":g.retries,"incidents":g.recovered}.items():
        stats[k]+=v
    checks = {"first_shift":g.won,"perfect":g.won and g.wrong+g.missed==0,"combo":g.best_combo>=20,
              "fraud":stats["risk"]>=25,"firefighter":stats["failovers"]>=5,"safe_retry":stats["retries"]>=5,
              "architect":sum(g.upgrades)>=4,"cto":len(set(profile["career_completed"]))==8,
              "survivor":g.mode=="survival" and g.tick>=1800,"daily":g.mode=="daily" and g.won}
    new = [key for key,yes in checks.items() if yes and key not in profile["achievements"]]
    profile["achievements"].extend(new)
    return new
