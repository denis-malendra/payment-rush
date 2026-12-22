"""Compact, ASCII-safe terminal command centre, 78x25 minimum."""
from .engine import Route, LANES, MODES, MISSIONS, UPGRADES, TICKS
from .storage import ACHIEVEMENTS
import re
from textwrap import wrap

MIN_COLS, MIN_ROWS = 78, 25
RESET = "\033[0m"
PALETTES = {
 "classic": {"accent":92,"info":96,"good":92,"warn":93,"bad":91,"muted":90,"text":97},
 "matrix": {"accent":92,"info":32,"good":92,"warn":93,"bad":91,"muted":32,"text":97},
 "amber": {"accent":93,"info":33,"good":92,"warn":93,"bad":91,"muted":90,"text":97},
 "ice": {"accent":96,"info":94,"good":92,"warn":93,"bad":91,"muted":90,"text":97},
}
THEMES = tuple(PALETTES)
NAMES={"arcade":"Arcade","career":"Career","survival":"Survival","incident":"Incident Commander",
       "daily":"Daily Challenge","sandbox":"Sandbox"}
DESCS={"arcade":"90-second shift with increasing pressure",
       "career":"Eight missions, from operator to CTO",
       "survival":"How long can you keep the bank alive?",
       "incident":"Frequent API and infrastructure failures",
       "daily":"Same UTC daily seed, normal difficulty, local score",
       "sandbox":"Practice freely; no integrity losses or records"}

def plain(line): return re.sub(r"\x1b\[[0-9;]*m","",line)
def paint(text,kind,theme="classic",color=True):
    return f"\033[{PALETTES[theme][kind]}m{text}{RESET}" if color else str(text)
def bar(n,total,width=8):
    k=max(0,min(width,int(n/max(1,total)*width)))
    return "#"*k+"."*(width-k)

def menu(mode,diff,stage,profile,day,theme,color):
    p=lambda t,c:paint(t,c,theme,color)
    return [
      p("  PAYMENT RUSH    /    OPERATIONS ARCADE", "accent"),
      "  Keep payments moving. Stay calm when production fails.",
      "-"*76,
      p("  SELECT MODE", "info"),
      *[p(f"  {i+1} {NAMES[m]:<20} {DESCS[m]}","accent" if m==mode else "text") for i,m in enumerate(MODES)],
      "-"*76,
      f"  Difficulty: {('normal (fixed)' if mode=='daily' else diff.upper())}   [D] change difficulty",
      f"  Career: {stage}/8  {MISSIONS[stage-1][0]}   [J/K] select unlocked mission",
      f"  {MISSIONS[stage-1][1]}",
      f"  Best today ({day} UTC): {profile['daily'].get(day,0):,}",
      f"  Achievements: {len(profile['achievements'])}/{len(ACHIEVEMENTS)}    Theme: {theme}",
      "",
      "  [H] Guide   [A] Achievements   [L] Records   [T] Theme",
      p("  [ENTER] Start shift      [Q] Quit","accent"),
      "  All payments are fictional. No connection to banking systems.",
    ]

def help_screen(theme,color):
    p=lambda t,c:paint(t,c,theme,color)
    return [p("  HOW TO PLAY / QUICK GUIDE","accent"),"-"*76,
      "  Every row is a fictional payment. Move with arrows or W/S.",
      "  Route by the FIRST matching condition:",
      p("  4 REJECT    Repeated reference (even if it is also risky/urgent)","warn"),
      "  3 REVIEW    Risk alert (even if urgent)",
      "  1 INSTANT   Urgent with no risk/repeat",
      "  2 STANDARD  All other new payments",
      "",
      "  SLA is the time left before a payment expires. Watch the queue.",
      "  Bright moving dots in lanes show payments being processed.",
      "  A wrong choice or missed deadline costs integrity and breaks your combo.",
      "",
      p("  UNKNOWN/MISMATCH: C checks/reconciles. RETRY: R reuses original ref.","info"),
      "  Never blindly retry an unknown payment. A successful outcome is final.",
      "  DOWN: F activates backup (credits); B trips free circuit breaker.",
      "  E recovers dead-letter queue (DLQ); V rebalances settlement liquidity.",
      "  U opens shop; A opens audit/KPIs; P pauses; Q ends shift; X saves Survival.",
      "  Try Sandbox first: no integrity loss and no recorded scores.",
      "",
      p("  [ENTER] Return to menu","accent")]

def _flow(g,lane,p):
    cells=["."]*15
    for f in g.flights:
        if f.lane==lane:
            pos=min(14,max(0,int(14*(g.tick-f.start)/max(1,f.due-f.start))))
            cells[pos]="*" if cells[pos]=="." else "+"
    status=g.lane_state(lane)
    c="bad" if status=="DOWN" else "warn" if status in ("BUSY","SLOW","ISOLATED") else "good"
    return " ".join((p(" [HUB]","muted"), p("".join(cells),"info"),
                    p(f"> {lane.value:<8} [{status:<8}]",c)))

def _clock(seconds):
    minutes, seconds = divmod(seconds, 60)
    return f"{minutes:02d}:{seconds:02d}"

def _game_controls(g, paused, demo, p):
    """Two side-by-side vertical lists, with all actions visible at 78x25."""
    gameplay = [
        "[1] Instant", "[2] Standard", "[3] Review", "[4] Reject",
        "Policy: repeat > risk > urgent", "[UP/DOWN] or [W/S] Select",
        ("[X] Finish demo" if demo else "[X] Finish and save") if g.mode == "survival" else "[B] Breaker  [E] DLQ  [V] Liquidity",
        "[B] Breaker  [E] DLQ  [V] Liquidity" if g.mode == "survival" else "",
    ]
    menu = [
        "[C] Check status", "[R] Retry payment", "[F] Gateway backup",
        "[U] Infrastructure shop", "[A] Audit log",
        "[P] Resume" if paused else "[P] Pause", "[?] Help", "[Q] End shift / results",
    ]
    width = 37
    lines = [p(f" {'GAMEPLAY (AUTO)' if demo else 'GAMEPLAY':<{width}} MENU", "info")]
    for i, (action, tool) in enumerate(zip(gameplay, menu)):
        # Pad before coloring so the columns are aligned in every theme.
        lines.append(p(f" {action:<{width}}", "muted" if demo and i < 6 else "text")
                     + p(" " + tool, "muted" if demo and i < 4 else "text"))
    return lines

def game_screen(g,paused,theme,color,demo=False,rows=MIN_ROWS):
    p=lambda t,c:paint(t,c,theme,color)
    if g.remaining is None:
        clock = "ELAPSED " + _clock(g.tick // TICKS)
        clock_kind = "info"
    else:
        seconds = (g.remaining + TICKS - 1) // TICKS
        clock = "TIME LEFT " + _clock(seconds)
        clock_kind = "warn" if seconds <= 10 else "info"
    health="PRACTICE" if g.mode=="sandbox" else "["+bar(g.health,g.max_health,g.max_health)+"]"
    # Small terminals retain the entire control panel and scroll the queue.
    # Larger ones recover the six visible payment rows and divider spacing.
    queue_rows = min(6, max(3, rows - 22))
    lines=[
      p(f" PAYMENT RUSH   {NAMES[g.mode].upper():<20} STAGE {g.level}/8", "accent")
       + "   " + p(clock, clock_kind) + (" DEMO" if demo else ""),
    ]
    if rows >= 29: lines.append("-"*76)
    lines += [
      p(f" SCORE {g.score:06d}  COMBO x{g.combo:<3}  ACCURACY {g.accuracy:5.1f}%","info")
       + "    "+p(f"INTEGRITY {health}","good" if g.health>2 else "bad"),
      f" CREDITS {g.budget:>5}  QUEUE {len(g.queue):>2}/{g.queue_limit:<2}  FLIGHT {g.in_transit:<2}  AVG {g.avg_latency:4.1f}s  LIQ {g.liquidity:>3}%  DLQ {len(g.dlq)}",
      p(" NETWORK","info")+"    MOBILE / WEB / ATM / API -> PAYMENT HUB",
      *[_flow(g,lane,p) for lane in LANES],
    ]
    if rows >= 30: lines.append("-"*76)
    lines += [
      p(" INCOMING PAYMENTS","info")+"  /  UP-DOWN / W-S to select; * retry or check",
      "    REF     SRC    AMOUNT(CR)    PRIORITY  RISK  REPEAT   STATE     SLA",
    ]
    start=max(0,min(g.selection-queue_rows//2,len(g.queue)-queue_rows))
    for i in range(start,start+queue_rows):
        if i>=len(g.queue):
            lines.append("    -- queue clear --" if i==0 else "")
            continue
        tx=g.queue[i]
        ttl=max(0,(tx.deadline-g.tick+TICKS-1)//TICKS)
        state=tx.state
        row=f" {'>' if i==g.selection else ' '}  {tx.reference:<6}  {tx.source:<3} {tx.cents/100:>12,.2f}    {'URGENT' if tx.urgent else 'REGULAR':<7}   {'YES' if tx.risk else '-':<3}   {'YES' if tx.duplicate else '-':<3}    {state:<7}    {ttl:>2}s"
        lines.append(p(row,"bad" if ttl<=3 else "warn" if state in ("UNKNOWN","RETRY","MISMATCH") else "accent" if i==g.selection else "text"))
    lines.append(f" Showing {start+1 if g.queue else 0}-{min(start+queue_rows,len(g.queue))} of {len(g.queue)}   Approved {g.approved} | Review {g.reviewed} | Reject {g.rejected}")
    incidents = g.active_incidents()
    if incidents:
        lead = incidents[0]
        extra = f" (+{len(incidents)-1} active)" if len(incidents) > 1 else ""
        prefix = "BOSS WAVE: " if g.boss_active else "INCIDENT: "
        event = f" {prefix}{lead['event'].upper()} {lead['remaining_seconds']}s{extra}"
    else:
        event = ""
    normal = " INFRASTRUCTURE: NORMAL"
    if g.mode=="survival":
        normal = " SURVIVAL: X ends demo (no scores recorded)." if demo else " SURVIVAL: X ends run and saves your score."
    lines.append(p(" PAUSED - press P to resume" if paused else event if incidents else normal,"warn" if paused or incidents else "good"))
    lines.append(p(" "+g.message[:74],g.message_type))
    return lines + ["-"*76] + _game_controls(g, paused, demo, p)

def upgrades(g,theme,color):
    p=lambda t,c:paint(t,c,theme,color)
    lines=[p(" INFRASTRUCTURE SHOP / SIMULATION PAUSED","accent"),"-"*76,
      f" Available credits: {g.budget:,}"," Choose a number to purchase an upgrade.", ""]
    for i,(name,base,desc) in enumerate(UPGRADES):
        max_tier = 1 if i==2 else 2
        tier=g.upgrades[i]
        price="MAX" if tier==max_tier else f"{base*(tier+1)} CR"
        lines += [p(f" {i+1} {name:<16} Tier {tier}/{max_tier}       {price}","good" if tier==max_tier else "text"),f"     {desc}",""]
    lines += [p(" "+g.message[:74],g.message_type)," [ENTER / U / Q] Return to shift"]
    return lines

def audit(g,theme,color):
    p=lambda t,c:paint(t,c,theme,color)
    rep = g.shift_report()
    summary = f" GRADE {rep['grade']} | AVAIL {g.availability:5.1f}% | BROKER {g.broker_status} | LIQ {g.liquidity}% | DLQ {len(g.dlq)}"
    return [p(" AUDIT LOG & LIVE KPIs / SIMULATION PAUSED","accent"),"-"*76,
      p(summary[:75], "info"),
      *[p(f" {t/10:6.1f}s {kind.upper():<5} {msg[:60]}",kind) for t,kind,msg in g.log[:15]],
      "", " [ENTER / A / Q] Return to shift"]

def achievements(profile,theme,color):
    p=lambda t,c:paint(t,c,theme,color)
    return [p(" ACHIEVEMENTS / LOCAL PROFILE","accent"),"-"*76,
      *[p(f" {'[X]' if k in profile['achievements'] else '[ ]'} {title:<19} {desc[:47]}","accent" if k in profile["achievements"] else "muted")
        for k,(title,desc) in ACHIEVEMENTS.items()],
      "",f" Runs: {profile['stats']['runs']}   Correct routes: {profile['stats']['correct']}"," [ENTER] Return to menu"]

def _table(headers, rows, widths, p, right=(), highlighted=()):
    """Render a compact ASCII table; align cells before applying ANSI colors."""
    border = "+" + "+".join("-" * (width + 2) for width in widths) + "+"

    def row_lines(values):
        cells = [wrap(str(value), width) or [""] for value, width in zip(values, widths)]
        for i in range(max(map(len, cells))):
            fields = []
            for j, (cell, width) in enumerate(zip(cells, widths)):
                value = cell[i] if i < len(cell) else ""
                fields.append(value.rjust(width) if j in right else value.ljust(width))
            yield "| " + " | ".join(fields) + " |"

    lines = [border, *[p(line, "info") for line in row_lines(headers)], border]
    for i, row in enumerate(rows):
        lines.extend(p(line, "accent") if i in highlighted else line for line in row_lines(row))
    return lines + [border]


def records(profile,theme,color):
    p=lambda t,c:paint(t,c,theme,color)
    keys=sorted(profile["best"], key=lambda k:profile["best"][k], reverse=True)
    rows = [(k.replace(":", " / ").upper(), f"{profile['best'][k]:,}") for k in keys[:15]]
    if not rows:
        rows = [("No records yet.", "-")]
    return [p(" PERSONAL RECORDS / LOCAL ONLY","accent"),
        *_table(("MODE / DIFFICULTY / MISSION", "BEST SCORE"), rows, (49, 18), p, right=(1,)),
        "",
        f" Career cleared: {len(profile['career_completed'])}/8   Missions unlocked: {profile['career_unlocked']}",
        " [ENTER] Return to menu"]


def results(g,new,save_status,theme,color,demo=False):
    p=lambda t,c:paint(t,c,theme,color)
    title="SHIFT COMPLETE" if g.won else "SHIFT ENDED / INTEGRITY LOST" if g.health==0 else "RUN ENDED"
    rows = [
        ("Score", f"{g.score:,}", "Accuracy", f"{g.accuracy:.1f}%"),
        ("Best combo", f"x{g.best_combo}", "Time", f"{g.time:.1f}s"),
        ("Stage", g.level, "Integrity left", g.health),
        ("Approved", g.approved, "Correct", g.correct),
        ("Review", g.reviewed, "Wrong", g.wrong),
        ("Rejected", g.rejected, "Missed", g.missed),
        ("Unresolved", len(g.queue)+g.in_transit, "Processed value", f"{g.completed_value/100:,.2f} CR"),
        ("Incidents resolved", g.recovered, "Checks", g.checked),
        ("Failovers", g.failovers, "Retries", g.retries),
        ("Upgrades", sum(g.upgrades), "Seed", g.seed),
    ]
    lines = [
        p(" "+title+" / SCOREBOARD", "good" if g.won else "warn"),
        *_table(("METRIC", "VALUE", "METRIC", "VALUE"), rows, (18, 13, 18, 14), p,
                right=(1, 3), highlighted=(0, 1)),
        " Unresolved at finish: not counted as errors. Processed value is fictional.",
        "",
        p(" ACHIEVEMENTS UNLOCKED", "info"),
    ]
    if new:
        titles = ["+ " + ACHIEVEMENTS[k][0] for k in new]
        # Two per row leave room for every achievement and the controls on 78x25.
        achievement_rows = [
            p("  " + f"{titles[i]:<34}" + (titles[i+1] if i+1 < len(titles) else ""), "good")
            for i in range(0, len(titles), 2)
        ]
        available = max(0, MIN_ROWS - len(lines) - 2)
        if len(achievement_rows) > available and available:
            shown = (available - 1) * 2
            achievement_rows = achievement_rows[:available-1] + [f"  + {len(titles)-shown} more (see Achievements)"]
        lines.extend(achievement_rows[:available])
    else:
        lines.append("  No new achievements.")
    return lines + [save_status, " [R] Replay seed   [ENTER] Main menu   [Q] Exit"]
