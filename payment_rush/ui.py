"""Text-only artwork and responsive game screen."""
from .engine import Route, DIFFICULTIES

RESET = "\033[0m"
COLORS = {"green": 92, "cyan": 96, "yellow": 93, "red": 91, "muted": 90, "white": 97}
MIN_COLS, MIN_ROWS = 78, 25


def paint(text, color, enabled=True):
    return f"\033[{COLORS[color]}m{text}{RESET}" if enabled else text


def bar(value, total, width):
    filled = max(0, min(width, int(value / total * width))) if total else 0
    return "[" + "#" * filled + "." * (width - filled) + "]"


def menu(difficulty, scores, color=True):
    p = lambda t, c: paint(t, c, color)
    return [
        "",
        p("  +--------------------------------------------------------------------+", "green"),
        p("  |  P A Y M E N T   R U S H                     OPERATIONS / v0.1.0   |", "green"),
        p("  +--------------------------------------------------------------------+", "green"),
        "",
        "  Route payments. Beat the clock. Keep the system alive.",
        "  " + "-" * 70,
        "  SELECT DIFFICULTY",
        *[p(f"  {i}.  {name.upper():<8}  Best score: {scores.get(name, 0):>6}", "green" if name == difficulty else "muted")
          for i, name in enumerate(DIFFICULTIES, 1)],
        "",
        "  ROUTING POLICY (apply top to bottom)",
        "  REPEAT reference -> 4 REJECT    Risk alert -> 3 REVIEW",
        "  Urgent payment   -> 1 INSTANT   Regular    -> 2 STANDARD",
        "",
        "  Arrow keys / W,S: select a payment | 1-4: route it",
        "  P: pause  |  Q: quit  |  90-second shift",
        "",
        p("  ENTER / SPACE  Start shift", "green"),
        "  Q  Exit",
    ]


def game_screen(g, best, paused=False, color=True):
    p = lambda t, c: paint(t, c, color)
    remaining = max(0, g.SHIFT_SECONDS - g.time)
    score = f"SCORE {g.score:06d}  BEST {max(best, g.score):06d}  LEVEL {g.level}/4"
    time = f"{int(remaining + .999):02d}s"
    lives = bar(g.health, g.rules.health, g.rules.health)
    lines = [
        p(" PAYMENT RUSH  /  OPERATIONS DESK", "green") + " " * 13 + p(f"{g.difficulty.upper():>8}   {time} LEFT", "white"),
        "-" * 76,
        p(score, "cyan") + "    " + p(f"INTEGRITY {lives}", "green" if g.health > 2 else "red"),
        f" SHIFT {bar(remaining, g.SHIFT_SECONDS, 21)}  "
        f"ACCURACY {g.accuracy:5.1f}%  COMBO x{g.combo:<2}  QUEUE {len(g.queue)}/{g.rules.queue_limit}",
        "-" * 76,
        " ROUTING CHANNELS",
    ]
    lane_parts = []
    for i, route in enumerate((Route.INSTANT, Route.STANDARD, Route.REVIEW, Route.REJECT), 1):
        offline = g.outage_route == route and g.time < g.outage_until
        status = "DOWN" if offline else ("BUSY" if not g.available(route) else "OPEN")
        lane_parts.append(p(f"{i} {route.value:<8} {status:<4}", "red" if offline else ("yellow" if status == "BUSY" else "green")))
    lines.append(" " + " | ".join(lane_parts))
    lines.extend(["-" * 76, " INCOMING PAYMENTS  /  select with arrows or W/S",
                  "    REFERENCE     AMOUNT (CR)     PRIORITY    RISK   REPEAT      SLA"])
    for i in range(8):
        if i >= len(g.queue):
            lines.append("    " + "-" * 9 if i == 0 else "")
            continue
        tx = g.queue[i]
        ttl = max(0, tx.deadline - g.time)
        selection = i == g.selection
        prefix = " >  " if selection else "    "
        row = (f"{prefix}{tx.reference:<12}  {tx.cents/100:>10,.2f}       "
               f"{'URGENT' if tx.priority else 'REGULAR':<8}    "
               f"{'YES' if tx.alert else '-':<3}    {'YES' if tx.duplicate else '-':<3}   "
               f"{bar(ttl, tx.deadline-tx.created, 5)} {int(ttl + .999):2d}s")
        lines.append(p(row, "red" if ttl < 3 else ("cyan" if selection else "white")))
    msgcolor = {"info": "cyan", "bad": "red", "good": "green", "warn": "yellow"}[g.message_type]
    if paused:
        lines.append(p(" PAUSED - press P to resume (simulation stopped)", "yellow"))
    else:
        lines.append(p(" " + g.message[:74], msgcolor))
    lines += ["-" * 76, " POLICY: REPEAT > RISK ALERT > URGENT > REGULAR",
              " 4 REJECT     3 REVIEW       1 INSTANT    2 STANDARD",
              " [Up/Down] Select    [1-4] Route    [P] Pause    [Q] Quit to menu"]
    return lines


def results(g, score_saved, color=True):
    p = lambda t, c: paint(t, c, color)
    won = g.health > 0 and g.time >= g.SHIFT_SECONDS
    return [
        "",
        p(" SHIFT COMPLETE" if won else " SYSTEM OFFLINE", "green" if won else "red"),
        " " + "-" * 58,
        "",
        p(f" FINAL SCORE       {g.score:>8}", "cyan"),
        f" Correct routes    {g.correct:>8}",
        f" Incorrect routes  {g.wrong:>8}",
        f" Missed payments   {g.missed:>8}",
        f" Accuracy          {g.accuracy:>7.1f}%",
        f" Best combo        {g.best_combo:>8}",
        f" Integrity left    {g.health:>8}",
        "",
        " Local best score saved." if score_saved else " Could not save local score.",
        "",
        p(" R  Retry shift    ENTER  Main menu    Q  Exit", "green"),
    ]
