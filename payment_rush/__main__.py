"""Cross-platform application loop, menus, replay and release smoke command."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import sys
import time
from . import __version__
from .engine import Game, Route, DIFFICULTIES, MODES, MISSIONS, EVENTS
from .storage import load_profile, save_profile, record_run
from .terminal import Terminal
from .tutorial import TutorialSession
from . import ui

ROUTES=dict(zip("1234",(Route.INSTANT,Route.STANDARD,Route.REVIEW,Route.REJECT)))

def daily_seed(day):
    return int.from_bytes(hashlib.sha256(("payment-rush-v1:"+day).encode()).digest()[:4],"big")

def read_scenario(path):
    if path is None: return {}
    raw=json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(raw,dict) or set(raw)-{"interval_ticks","incidents","events"}:
        raise ValueError("Scenario accepts interval_ticks, incidents and events only.")
    rate=raw.get("interval_ticks",24)
    enabled=raw.get("incidents",True)
    events=raw.get("events",list(EVENTS))
    if type(rate) is not int or not 8<=rate<=100 or type(enabled) is not bool:
        raise ValueError("interval_ticks must be 8-100; incidents must be true or false.")
    if not isinstance(events,list) or not events or any(x not in EVENTS for x in events):
        raise ValueError("events must be a non-empty list of known incident names.")
    return {"interval_ticks":rate,"incidents":enabled,"events":events}

def make_game(mode,difficulty,stage,seed,sandbox,day):
    return Game(mode, "normal" if mode=="daily" else difficulty,
                daily_seed(day) if mode=="daily" else seed, stage, sandbox)

def headless(args,sandbox):
    """Short terminal-independent smoke/autoplay simulation; no profile writes."""
    mode=args.mode
    day=datetime.now(timezone.utc).date().isoformat()
    g=make_game(mode,args.difficulty,args.stage,args.seed if args.seed is not None else 42,sandbox,day)
    for i in range(900 if mode in ("survival","sandbox") else 1250):
        if g.over: break
        g.auto_action()
        g.advance(.1)
    print(json.dumps({"version":__version__,"mode":g.mode,"seed":g.seed,"seconds":g.time,
                      "score":g.score,"accuracy":g.accuracy,"correct":g.correct,
                      "health":g.health,"completed":g.won,"incidents":g.incidents}))
    return 0 if g.correct>0 else 1

def play(args,sandbox):
    profile=load_profile()
    theme=args.theme or profile["theme"]
    display_mode=args.display or profile.get("display_mode","auto")
    color=not args.no_color and "NO_COLOR" not in os.environ
    mode,diff,stage=args.mode,args.difficulty,min(args.stage,profile["career_unlocked"])
    day=datetime.now(timezone.utc).date().isoformat()
    state="menu"
    g=None
    tutorial=None
    paused=False
    new=[]
    save_status=""
    demo=args.demo
    session_day=day
    if demo:
        g=make_game(mode,diff,args.stage,args.seed,sandbox,day)
        state="game"
    def finalize(abandoned=False):
        nonlocal state,new,save_status
        new=[]
        if demo or g.mode=="sandbox":
            save_status="Practice/demo: scores not recorded."
        elif abandoned:
            save_status="Shift ended early. Score not recorded."
        else:
            new=record_run(profile,g,session_day)
            save_status="Local profile saved." if save_profile(profile) else "Profile could not be saved."
        state="results"
    with Terminal() as terminal:
        unicode_ok=terminal.supports_unicode() if hasattr(terminal,"supports_unicode") else False
        last=time.monotonic()
        was_small=False
        while True:
            now=time.monotonic()
            dt,last=now-last,now
            size=terminal.size()
            keys=terminal.keys()
            if size.columns<ui.MIN_COLS or size.lines<ui.MIN_ROWS:
                if "q" in keys: return 0
                terminal.draw([f"Resize to {ui.MIN_COLS}x{ui.MIN_ROWS}. Game paused.",
                               f"Current: {size.columns}x{size.lines}. Q: quit"])
                was_small=True
                time.sleep(.1)
                continue
            if state=="game" and not paused and not was_small:
                # A laptop suspend or large rendering stall must not destroy a shift.
                g.advance(min(dt,.25))
                if demo and not g.over: g.auto_action()
                if g.over:
                    finalize()
                    keys=[]
            was_small=False
            for key in keys:
                if key=="\x03": raise KeyboardInterrupt
                if state=="menu":
                    day=datetime.now(timezone.utc).date().isoformat()
                    if key=="q": return 0
                    if key in "123456" and key: mode=MODES[int(key)-1]
                    elif key=="d":
                        opts=list(DIFFICULTIES)
                        diff=opts[(opts.index(diff)+1)%len(opts)]
                    elif key=="j": stage=min(profile["career_unlocked"],stage+1)
                    elif key=="k": stage=max(1,stage-1)
                    elif key=="t":
                        theme=ui.THEMES[(ui.THEMES.index(theme)+1)%len(ui.THEMES)]
                        profile["theme"]=theme
                        save_profile(profile)
                    elif key=="v":
                        display_mode=ui.DISPLAY_MODES[(ui.DISPLAY_MODES.index(display_mode)+1)%len(ui.DISPLAY_MODES)]
                        profile["display_mode"]=display_mode
                        save_profile(profile)
                    elif key=="g":
                        tutorial=TutorialSession()
                        state="tutorial"
                        break
                    elif key=="h": state="help"
                    elif key=="a": state="achievements"
                    elif key=="l": state="records"
                    elif key in ("\r","\n"," "):
                        session_day=day
                        g=make_game(mode,diff,stage,args.seed,sandbox,session_day)
                        paused,state=False,"game"
                        break
                elif state=="tutorial":
                    action=tutorial.handle_key(key)
                    if action in ("skip","menu","start_arcade"):
                        profile["tutorial_v1_seen"]=True
                        save_profile(profile)
                        tutorial=None
                        if action=="start_arcade":
                            mode="arcade"
                            session_day=datetime.now(timezone.utc).date().isoformat()
                            g=make_game("arcade",diff,stage,args.seed,sandbox,session_day)
                            paused,state=False,"game"
                        else:
                            state="menu"
                        break
                elif state=="help":
                    if key=="g":
                        tutorial=TutorialSession()
                        state="tutorial"
                        break
                    elif key in ("\r","\n","q","\x1b"): state="menu"
                elif state in ("achievements","records"):
                    if key in ("\r","\n","q","\x1b"): state="menu"
                elif state=="game":
                    if key=="q":
                        g.ended=True
                        finalize(abandoned=True)
                        break
                    elif key=="p": paused=not paused
                    elif key=="u" and not demo: state="shop"
                    elif key=="a": state="audit"
                    elif key=="?": state="gamehelp"
                    elif key=="x" and g.mode=="survival":
                        if g.end_survival(): finalize()
                        break
                    elif not paused and not demo:
                        if key in ROUTES: g.route(ROUTES[key])
                        elif key in ("up","w"): g.move(-1)
                        elif key in ("down","s"): g.move(1)
                        elif key=="c": g.check()
                        elif key=="r": g.retry()
                        elif key=="f": g.failover()
                        elif key=="b": g.trip_breaker()
                        elif key=="e": g.recover_dlq()
                        elif key=="v": g.rebalance_liquidity()
                        if g.over:
                            finalize()
                            break
                elif state=="shop":
                    if key in "1234" and key: g.upgrade(int(key)-1)
                    elif key in ("\r","\n","u","q","\x1b"): state="game"
                elif state=="gamehelp":
                    if key in ("\r","\n","q","?","\x1b"): state="game"
                elif state=="audit":
                    if key in ("\r","\n","a","q","\x1b"): state="game"
                else:
                    if key=="q": return 0
                    if key=="r":
                        g=make_game(g.mode,g.difficulty,g.stage,g.seed,sandbox,session_day)
                        paused,state=False,"game"
                        break
                    if key in ("\r","\n"):
                        if g.mode=="career" and g.won and not demo: stage=min(profile["career_unlocked"],g.stage+1)
                        state="menu"
            if state=="menu": lines=ui.menu(mode,diff,stage,profile,day,theme,color,display_mode)
            elif state=="tutorial": lines=ui.tutorial_screen(tutorial.snapshot(),theme,color,cols=size.columns,rows=size.lines)
            elif state=="help": lines=ui.help_screen(theme,color,in_shift=False)
            elif state=="achievements": lines=ui.achievements(profile,theme,color)
            elif state=="records": lines=ui.records(profile,theme,color)
            elif state=="gamehelp": lines=ui.help_screen(theme,color,in_shift=True)
            elif state=="game": lines=ui.game_screen(g,paused,theme,color,demo,rows=size.lines,cols=size.columns,display_mode=display_mode,unicode_ok=unicode_ok)
            elif state=="shop": lines=ui.upgrades(g,theme,color)
            elif state=="audit": lines=ui.audit(g,theme,color)
            else: lines=ui.results(g,new,save_status,theme,color,demo,rows_avail=size.lines)
            terminal.draw(lines)
            time.sleep(.075)

def main(argv=None):
    parser=argparse.ArgumentParser(description="Payment Rush - fictional payment operations arcade.")
    parser.add_argument("--version",action="version",version=__version__)
    parser.add_argument("--mode",choices=MODES,default="arcade")
    parser.add_argument("--difficulty",choices=DIFFICULTIES,default="normal")
    parser.add_argument("--stage",type=int,choices=range(1,len(MISSIONS)+1),default=1)
    parser.add_argument("--seed",type=int,help="Repeat a deterministic payment sequence.")
    parser.add_argument("--theme",choices=ui.THEMES)
    parser.add_argument("--display",choices=ui.DISPLAY_MODES,help="Terminal layout: auto, classic, or enhanced.")
    parser.add_argument("--no-color",action="store_true")
    parser.add_argument("--scenario",help="Local JSON scenario; only affects Sandbox.")
    parser.add_argument("--demo",action="store_true",help="Watch automatic routing (no scores saved).")
    parser.add_argument("--headless-demo",action="store_true",help="Run a fast simulation and print JSON.")
    args=parser.parse_args(argv)
    try:
        sandbox=read_scenario(args.scenario)
        return headless(args,sandbox) if args.headless_demo else play(args,sandbox)
    except (KeyboardInterrupt,EOFError): return 0
    except (RuntimeError,OSError,ValueError) as exc:
        print(f"Payment Rush: {exc}",file=sys.stderr)
        return 1

if __name__=="__main__": raise SystemExit(main())
