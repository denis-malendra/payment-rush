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
from .demo import DemoSession
from .engine import Game, Route, DIFFICULTIES, MENU_ENTRIES, MODES, MISSIONS, EVENTS, PLAYABLE_MODES
from .payment_details import (
    RULESETS,
    build_audit_payments,
    build_payment_detail,
    disabled_action_reason,
    permitted_actions_for,
)
from .storage import load_profile, save_profile, record_run
from .terminal import Terminal
from .tutorial import OperationsPracticeSession, TutorialSession
from . import ui

ROUTES=dict(zip("1234",(Route.INSTANT,Route.STANDARD,Route.REVIEW,Route.REJECT)))
_MENU_BY_KEY={entry["key"]:entry for entry in MENU_ENTRIES}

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

def make_game(mode,difficulty,stage,seed,sandbox,day=None,ruleset="standard"):
    return Game(mode, difficulty, seed, stage, sandbox, ruleset=ruleset)

def headless(args,sandbox):
    """Short terminal-independent smoke/autoplay simulation; no profile writes."""
    mode=args.mode
    ruleset=getattr(args,"ruleset","standard")
    day=datetime.now(timezone.utc).date().isoformat()
    g=make_game(mode,args.difficulty,args.stage,args.seed if args.seed is not None else 42,sandbox,day,ruleset=ruleset)
    for i in range(900 if mode=="sandbox" else 1250):
        if g.over: break
        g.auto_action()
        g.advance(.1)
    out={"version":__version__,"mode":g.mode,"seed":g.seed,"seconds":g.time,
         "score":g.score,"accuracy":g.accuracy,"correct":g.correct,
         "health":g.health,"completed":g.won,"incidents":g.incidents}
    if ruleset!="standard":
        out["ruleset"]=g.ruleset
    print(json.dumps(out))
    return 0 if g.correct>0 else 1

def play(args,sandbox):
    profile=load_profile()
    theme=args.theme or profile["theme"]
    display_mode=args.display or profile.get("display_mode","auto")
    color=not args.no_color and "NO_COLOR" not in os.environ
    mode,diff,stage=args.mode,args.difficulty,max(1,min(min(8,profile["career_unlocked"]),args.stage))
    menu_entry="demo" if getattr(args,"showcase",False) else mode
    ruleset=getattr(args,"ruleset","standard")
    day=datetime.now(timezone.utc).date().isoformat()
    state="menu"
    g=None
    demo_session=None
    tutorial=None
    ops_practice=None
    paused=False
    new=[]
    save_status=""
    demo=args.demo
    session_day=day
    run_counter=0
    opened_id=None
    detail_scroll=ui.DetailScrollState()
    audit_tab="log"
    audit_selection=0
    audit_opened_id=None
    audit_detail_scroll=ui.DetailScrollState()
    if getattr(args,"showcase",False):
        demo_session=DemoSession()
        state="demo"
    elif demo:
        run_counter+=1
        g=make_game(mode,diff,args.stage,args.seed,sandbox,day,ruleset=ruleset)
        state="game"
    def start_new_game(replay=False):
        nonlocal g,demo_session,paused,state,run_counter,opened_id,audit_tab,audit_selection,audit_opened_id,session_day,stage
        if demo_session is not None:
            demo_session.dispose()
            demo_session=None
        run_counter+=1
        opened_id=None
        detail_scroll.reset()
        audit_tab="log"
        audit_selection=0
        audit_opened_id=None
        audit_detail_scroll.reset()
        if replay:
            g=make_game(g.mode,g.difficulty,g.stage,g.seed,sandbox,session_day,ruleset=g.ruleset)
        else:
            session_day=datetime.now(timezone.utc).date().isoformat()
            stage=max(1,min(min(8,profile["career_unlocked"]),stage))
            eff_ruleset=ruleset if mode=="arcade" else "standard"
            g=make_game(mode,diff,stage,args.seed,sandbox,session_day,ruleset=eff_ruleset)
        paused,state=False,"game"
    def open_live_payment(pid):
        nonlocal opened_id
        if g is None or g.get_record(pid) is None: return False
        opened_id=pid
        detail_scroll.reset()
        g.record_store.set_pinned(pid,g._live_record_ids())
        for idx,tx in enumerate(g.queue):
            if tx.id==pid:
                g.selection=idx
                break
        return True
    def close_live_payment():
        nonlocal opened_id
        opened_id=None
        detail_scroll.reset()
        if g is not None: g.record_store.set_pinned(None,g._live_record_ids())
    def finalize(abandoned=False):
        nonlocal state,new,save_status,opened_id,audit_opened_id
        new=[]
        close_live_payment()
        audit_opened_id=None
        audit_detail_scroll.reset()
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
                if state=="demo" and demo_session is not None and demo_session.state=="playing":
                    demo_session.pause(reason="resize")
                if "q" in keys: return 0
                terminal.draw([f"Resize to {ui.MIN_COLS}x{ui.MIN_ROWS}. Game paused.",
                               f"Current: {size.columns}x{size.lines}. Q: quit"])
                was_small=True
                time.sleep(.1)
                continue
            if state=="demo" and demo_session is not None and not was_small:
                demo_session.advance(min(dt,.25))
            elif state=="game" and not paused and not was_small:
                # A laptop suspend or large rendering stall must not destroy a shift.
                g.advance(min(dt,.25))
                if demo and not g.over: g.auto_action()
                if g.over:
                    finalize()
                    keys=[]
            was_small=False
            # Treat one terminal input batch as targeting the record visible before that batch,
            # discarding additional payment commands after a target or state change.
            batch_payment_locked=False
            for key in keys:
                if key=="\x03": raise KeyboardInterrupt
                if state=="demo":
                    intent=demo_session.handle_key(key) if demo_session is not None else "menu"
                    if intent=="restart":
                        if demo_session is not None: demo_session.dispose()
                        demo_session=DemoSession()
                        break
                    elif intent=="play_arcade":
                        if demo_session is not None: demo_session.dispose()
                        demo_session=None
                        menu_entry="arcade"
                        mode="arcade"
                        start_new_game(replay=False)
                        break
                    elif intent=="start_career":
                        if demo_session is not None: demo_session.dispose()
                        demo_session=None
                        menu_entry="career"
                        mode="career"
                        start_new_game(replay=False)
                        break
                    elif intent=="menu":
                        if demo_session is not None: demo_session.dispose()
                        demo_session=None
                        menu_entry="demo"
                        state="menu"
                        break
                    continue
                if state=="menu":
                    day=datetime.now(timezone.utc).date().isoformat()
                    if key=="q": return 0
                    if key in _MENU_BY_KEY:
                        entry=_MENU_BY_KEY[key]
                        menu_entry=entry["id"]
                        if entry["kind"]=="play":
                            mode=entry["id"]
                    elif key in ("5","6"):
                        continue
                    elif key=="o":
                        if menu_entry=="demo": continue
                        if mode=="arcade": ruleset="operations" if ruleset=="standard" else "standard"
                        else:
                            menu_entry="arcade"
                            mode="arcade"
                            ruleset="operations"
                    elif key=="d":
                        if menu_entry=="demo": continue
                        opts=list(DIFFICULTIES)
                        diff=opts[(opts.index(diff)+1)%len(opts)]
                    elif key=="j": stage=min(min(8,profile["career_unlocked"]),stage+1)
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
                    elif key=="i":
                        ops_practice=OperationsPracticeSession()
                        state="ops_practice"
                        break
                    elif key=="h": state="help"
                    elif key=="a": state="achievements"
                    elif key=="l": state="records"
                    elif key in ("\r","\n"," "):
                        if menu_entry=="demo":
                            demo_session=DemoSession()
                            state="demo"
                        else:
                            start_new_game(replay=False)
                        break
                elif state=="tutorial":
                    action=tutorial.handle_key(key)
                    if action in ("skip","menu","start_arcade"):
                        profile["tutorial_v1_seen"]=True
                        save_profile(profile)
                        tutorial=None
                        if action=="start_arcade":
                            menu_entry="arcade"
                            mode="arcade"
                            ruleset="standard"
                            start_new_game(replay=False)
                        else:
                            state="menu"
                        break
                elif state=="ops_practice":
                    action=ops_practice.handle_key(key)
                    if action in ("skip","menu","start_operations"):
                        profile["operations_practice_seen"]=True
                        save_profile(profile)
                        ops_practice=None
                        if action=="start_operations":
                            menu_entry="arcade"
                            mode="arcade"
                            ruleset="operations"
                            start_new_game(replay=False)
                        else:
                            state="menu"
                        break
                elif state=="help":
                    if key=="g":
                        tutorial=TutorialSession()
                        state="tutorial"
                        break
                    elif key=="i":
                        ops_practice=OperationsPracticeSession()
                        state="ops_practice"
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
                    elif key=="u" and not demo:
                        state="shop"
                        break
                    elif key=="a":
                        audit_tab="log"
                        audit_selection=0
                        audit_opened_id=None
                        audit_detail_scroll.reset()
                        state="audit"
                        break
                    elif key=="?":
                        state="gamehelp"
                        break
                    elif key=="\x1b" and opened_id is not None:
                        close_live_payment()
                        batch_payment_locked=True
                    elif opened_id is not None and key=="left":
                        detail_scroll.move(-1)
                    elif opened_id is not None and key=="right":
                        detail_scroll.move(1)
                    elif opened_id is not None and key==".":
                        detail_scroll.toggle_overflow()
                    elif not paused and not demo:
                        is_pay_cmd=key in ("1","2","3","4","c","r")
                        if is_pay_cmd and batch_payment_locked:
                            continue
                        if opened_id is not None:
                            if key in ("up","w","down","s"):
                                q_ids=[tx.id for tx in g.queue]
                                if opened_id in q_ids:
                                    idx=q_ids.index(opened_id)
                                    delta=-1 if key in ("up","w") else 1
                                    new_idx=max(0,min(len(q_ids)-1,idx+delta))
                                    if new_idx!=idx:
                                        open_live_payment(q_ids[new_idx])
                                        batch_payment_locked=True
                            elif is_pay_cmd:
                                rec=g.get_record(opened_id)
                                if rec is None:
                                    g.notify("Record unavailable. Press Esc to return to queue.","warn")
                                    batch_payment_locked=True
                                else:
                                    q_idx=next((i for i,tx in enumerate(g.queue) if tx.id==opened_id),None)
                                    if q_idx is None:
                                        st="FLIGHT" if any(f.payment.id==opened_id for f in g.flights) else ("DLQ" if any(d.payment.id==opened_id for d in g.dlq) else (rec.closed_kind if rec.closed_kind else "expired"))
                                        g.notify(disabled_action_reason(key,st,in_queue=False,read_only=True),"warn")
                                        batch_payment_locked=True
                                    else:
                                        tx=g.queue[q_idx]
                                        legal=permitted_actions_for(tx.state,in_queue=True,read_only=False,game_over=g.over)
                                        if key not in legal:
                                            g.notify(disabled_action_reason(key,tx.state,in_queue=True,read_only=False),"warn")
                                            batch_payment_locked=True
                                        else:
                                            g.selection=q_idx
                                            if key in ROUTES: g.route(ROUTES[key])
                                            elif key=="c": g.check()
                                            elif key=="r": g.retry()
                                            batch_payment_locked=True
                            elif key=="f": g.failover()
                            elif key=="b": g.trip_breaker()
                            elif key=="e": g.recover_dlq()
                            elif key=="v": g.rebalance_liquidity()
                        else:
                            if key in ("\r","\n"):
                                if g.selected is not None:
                                    open_live_payment(g.selected.id)
                                    batch_payment_locked=True
                            elif key in ("up","w"):
                                g.move(-1)
                                batch_payment_locked=True
                            elif key in ("down","s"):
                                g.move(1)
                                batch_payment_locked=True
                            elif is_pay_cmd:
                                if g.ruleset=="operations":
                                    g.notify("Open a payment with Enter first","warn")
                                elif key in ROUTES: g.route(ROUTES[key])
                                elif key=="c": g.check()
                                elif key=="r": g.retry()
                                batch_payment_locked=True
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
                    if audit_opened_id is not None:
                        if key in ("\x1b","backspace"):
                            audit_opened_id=None
                            audit_detail_scroll.reset()
                        elif key=="left":
                            audit_detail_scroll.move(-1)
                        elif key=="right":
                            audit_detail_scroll.move(1)
                        elif key==".":
                            audit_detail_scroll.toggle_overflow()
                        elif key in ("a","q"):
                            audit_opened_id=None
                            audit_detail_scroll.reset()
                            state="game"
                    else:
                        if key in ("tab","left","right"):
                            audit_tab="payments" if audit_tab=="log" else "log"
                            audit_selection=0
                        elif audit_tab=="payments":
                            items=build_audit_payments(g)
                            if key in ("up","w"):
                                audit_selection=max(0,audit_selection-1)
                            elif key in ("down","s"):
                                audit_selection=min(max(0,len(items)-1),audit_selection+1)
                            elif key in ("\r","\n"):
                                if items and 0<=audit_selection<len(items):
                                    audit_opened_id=items[audit_selection]["id"]
                                    audit_detail_scroll.reset()
                            elif key in ("a","q","\x1b"): state="game"
                        elif key in ("\r","\n","a","q","\x1b"): state="game"
                else:
                    if key=="q": return 0
                    if key=="r":
                        start_new_game(replay=True)
                        break
                    if key in ("\r","\n"):
                        if g.mode=="career" and g.won and not demo: stage=min(profile["career_unlocked"],g.stage+1)
                        state="menu"
            if state=="menu": lines=ui.menu(menu_entry,diff,stage,profile,day,theme,color,display_mode,ruleset=ruleset,rows=size.lines,cols=size.columns)
            elif state=="demo" and demo_session is not None:
                lines=ui.demo_screen(demo_session,theme,color,rows=size.lines,cols=size.columns,display_mode=display_mode,unicode_ok=unicode_ok)
            elif state=="tutorial": lines=ui.tutorial_screen(tutorial.snapshot(),theme,color,cols=size.columns,rows=size.lines)
            elif state=="ops_practice": lines=ui.operations_practice_screen(ops_practice.snapshot(),theme,color,cols=size.columns,rows=size.lines)
            elif state=="help": lines=ui.help_screen(theme,color,in_shift=False)
            elif state=="achievements": lines=ui.achievements(profile,theme,color)
            elif state=="records": lines=ui.records(profile,theme,color)
            elif state=="gamehelp": lines=ui.help_screen(theme,color,in_shift=True)
            elif state=="game":
                if opened_id is not None:
                    det=build_payment_detail(g,opened_id,f"run-{run_counter}",read_only=False)
                    lines,det_state=ui.payment_detail_screen(
                        g,det,paused,theme,color,scroll=detail_scroll,
                        rows=size.lines,cols=size.columns,display_mode=display_mode,
                        unicode_ok=unicode_ok,read_only=False,
                    )
                    detail_scroll.sync_from_render(det_state)
                else:
                    lines=ui.game_screen(g,paused,theme,color,demo,rows=size.lines,cols=size.columns,display_mode=display_mode,unicode_ok=unicode_ok)
            elif state=="shop": lines=ui.upgrades(g,theme,color)
            elif state=="audit":
                if audit_opened_id is not None:
                    det=build_payment_detail(g,audit_opened_id,f"run-{run_counter}",read_only=True)
                    lines,det_state=ui.payment_detail_screen(
                        g,det,True,theme,color,scroll=audit_detail_scroll,
                        rows=size.lines,cols=size.columns,display_mode=display_mode,
                        unicode_ok=unicode_ok,read_only=True,
                    )
                    audit_detail_scroll.sync_from_render(det_state)
                else:
                    lines=ui.audit(g,theme,color,tab=audit_tab,payments=build_audit_payments(g),selection=audit_selection,rows=size.lines,cols=size.columns)
            else: lines=ui.results(g,new,save_status,theme,color,demo,rows_avail=size.lines)
            terminal.draw(lines)
            time.sleep(.075)

def main(argv=None):
    parser=argparse.ArgumentParser(description="Payment Rush - fictional payment operations arcade.")
    parser.add_argument("--version",action="version",version=__version__)
    parser.add_argument("--mode",choices=PLAYABLE_MODES,default=None,help="Game mode: arcade, career, or sandbox.")
    parser.add_argument("--ruleset",choices=RULESETS,default=None,help="Ruleset: standard or operations (Arcade only).")
    parser.add_argument("--difficulty",choices=DIFFICULTIES,default=None)
    parser.add_argument("--stage",type=int,choices=range(1,len(MISSIONS)+1),default=None)
    parser.add_argument("--seed",type=int,help="Repeat a deterministic payment sequence.")
    parser.add_argument("--theme",choices=ui.THEMES)
    parser.add_argument("--display",choices=ui.DISPLAY_MODES,help="Terminal layout: auto, classic, or enhanced.")
    parser.add_argument("--no-color",action="store_true")
    parser.add_argument("--scenario",help="Local JSON scenario; only affects Sandbox.")
    parser.add_argument("--demo",action="store_true",help="Watch automatic routing for a playable mode (no scores saved).")
    parser.add_argument("--headless-demo",action="store_true",help="Run a fast simulation and print JSON.")
    parser.add_argument("--showcase",action="store_true",help="Launch the curated 90-second Watch Demo showcase (no scores saved).")
    args=parser.parse_args(argv)
    if args.showcase:
        conflicts=[
            flag for flag,present in (
                ("--mode",args.mode is not None),
                ("--ruleset",args.ruleset is not None),
                ("--difficulty",args.difficulty is not None),
                ("--stage",args.stage is not None),
                ("--seed",args.seed is not None),
                ("--scenario",args.scenario is not None),
                ("--demo",args.demo),
                ("--headless-demo",args.headless_demo),
            ) if present
        ]
        if conflicts:
            parser.error(f"--showcase cannot be combined with {', '.join(conflicts)}.")
    args.mode=args.mode or "arcade"
    args.ruleset=args.ruleset or "standard"
    args.difficulty=args.difficulty or "normal"
    args.stage=args.stage if args.stage is not None else 1
    try:
        if args.ruleset=="operations" and args.mode!="arcade":
            raise ValueError("Operations ruleset is only available in Arcade mode.")
        sandbox=read_scenario(args.scenario)
        return headless(args,sandbox) if args.headless_demo else play(args,sandbox)
    except (KeyboardInterrupt,EOFError): return 0
    except (RuntimeError,OSError,ValueError) as exc:
        print(f"Payment Rush: {exc}",file=sys.stderr)
        return 1

if __name__=="__main__": raise SystemExit(main())
