"""Terminal command centre: compact 78x25 ASCII and enhanced 100x30+ layouts."""
from dataclasses import dataclass
import re
import sys
from textwrap import wrap

from .engine import (
    LANES,
    MENU_ENTRIES,
    MISSIONS,
    MODES,
    POLICY_STRIP,
    POLICY_STRIP_ASCII,
    POLICY_STRIP_COMPACT,
    Route,
    TICKS,
    UPGRADES,
    selected_hint,
)
from .payment_details import RULESET_LABELS, format_payment_id, format_tick_time
from .performance import METRIC_NOTES
from .storage import (
    ACHIEVEMENTS,
    LEGACY_ACHIEVEMENTS,
    achievement_progress,
    best_record_key,
    is_legacy_record_key,
)

MIN_COLS, MIN_ROWS = 78, 25
ENHANCED_MIN_COLS, ENHANCED_MIN_ROWS = 100, 30
WIDE_MIN_COLS, WIDE_MIN_ROWS = 120, 35
DETAIL_COMPACT_MIN_COLS, DETAIL_COMPACT_MIN_ROWS = 78, 25
DETAIL_FULL_MIN_COLS, DETAIL_FULL_MIN_ROWS = 100, 30
DETAIL_EXTENDED_MIN_COLS, DETAIL_EXTENDED_MIN_ROWS = 120, 35
DETAIL_SPLIT_MIN_COLS, DETAIL_SPLIT_MIN_ROWS = 140, 40
DISPLAY_MODES = ("auto", "classic", "enhanced")

RESET = "\033[0m"
ANSI_RE = re.compile(r"\x1b\[[0-9;]*m")

PALETTES = {
    "classic": {
        "accent": 92, "info": 96, "good": 92, "warn": 93, "bad": 91,
        "muted": 90, "text": 97, "reward": 95, "sel_mark": 96, "sel_ref": "96;7",
    },
    "navy": {
        "accent": 96, "info": 96, "good": 92, "warn": 93, "bad": 91,
        "muted": 37, "text": 97, "reward": 95, "sel_mark": 96, "sel_ref": "96;7",
    },
    "matrix": {
        "accent": 92, "info": 32, "good": 92, "warn": 93, "bad": 91,
        "muted": 32, "text": 97, "reward": 95, "sel_mark": 96, "sel_ref": "96;7",
    },
    "amber": {
        "accent": 93, "info": 33, "good": 92, "warn": 93, "bad": 91,
        "muted": 90, "text": 97, "reward": 95, "sel_mark": 96, "sel_ref": "96;7",
    },
    "ice": {
        "accent": 96, "info": 94, "good": 92, "warn": 93, "bad": 91,
        "muted": 90, "text": 97, "reward": 95, "sel_mark": 96, "sel_ref": "96;7",
    },
}
THEMES = tuple(PALETTES)

NAMES = {
    "arcade": "Arcade",
    "career": "Career",
    "sandbox": "Sandbox",
    "demo": "Watch Demo",
    "survival": "Survival",
    "incident": "Incident Commander",
    "daily": "Daily Challenge",
}
DESCS = {
    entry["id"]: entry["description"]
    for entry in MENU_ENTRIES
}


def plain(line):
    return ANSI_RE.sub("", line)


def cell_width(line):
    """Count visible terminal cells excluding ANSI SGR escape sequences."""
    return len(plain(line))


def clip_ansi(line, max_cells):
    """Truncate a line to at most max_cells display cells without breaking ANSI escapes."""
    if max_cells <= 0:
        return ""
    if cell_width(line) <= max_cells:
        return line
    out = []
    seen = 0
    had_ansi = False
    pos = 0
    for m in ANSI_RE.finditer(line):
        chunk = line[pos:m.start()]
        if chunk:
            take = min(len(chunk), max_cells - seen)
            if take > 0:
                out.append(chunk[:take])
                seen += take
            if seen >= max_cells:
                break
        out.append(m.group(0))
        had_ansi = True
        pos = m.end()
    if seen < max_cells and pos < len(line):
        out.append(line[pos:pos + (max_cells - seen)])
    result = "".join(out)
    if had_ansi and not result.endswith(RESET):
        result += RESET
    return result


def can_use_unicode(encoding=None, is_tty=True):
    """Check whether an interactive terminal safely supports UTF-8 box-drawing glyphs."""
    if not is_tty:
        return False
    enc = (encoding if encoding is not None else getattr(sys.stdout, "encoding", "") or "").lower()
    if "utf" not in enc:
        return False
    try:
        "┌┐└┘─│├┤→·".encode(enc)
    except (LookupError, UnicodeEncodeError):
        return False
    return True


def resolve_layout(cols=MIN_COLS, rows=MIN_ROWS, display_mode="auto", unicode_ok=False):
    """Return (enhanced, unicode_borders) for the given terminal dimensions and preference."""
    if display_mode == "classic":
        return False, False
    if cols >= ENHANCED_MIN_COLS and rows >= ENHANCED_MIN_ROWS:
        return True, bool(unicode_ok)
    return False, False


def paint(text, kind, theme="classic", color=True):
    if not color:
        return str(text)
    code = PALETTES.get(theme, PALETTES["classic"]).get(kind, 97)
    return f"\033[{code}m{text}{RESET}"


def bar(n, total, width=8):
    k = max(0, min(width, int(n / max(1, total) * width)))
    return "#" * k + "." * (width - k)


def _deadline_bar(filled, total=6):
    filled = max(0, min(total, int(filled)))
    return "[" + ("#" * filled) + ("-" * (total - filled)) + "]"


def _format_flags(tx):
    parts = []
    if tx.duplicate:
        parts.append(("REPEAT", "bad"))
    if tx.risk:
        parts.append(("RISK", "warn"))
    if tx.urgent:
        parts.append(("URGENT", "info"))
    if not parts:
        parts.append(("REGULAR", "muted"))
    if tx.from_dlq:
        parts.append(("DLQ", "reward"))
    return parts


class TrainingEntry(list):
    """Terminal menu or Guide frame that can open the training overlay."""

    def __init__(self, lines, theme, color):
        super().__init__(lines)
        self.theme = theme
        self.color = color


def menu(
    mode,
    diff,
    stage,
    profile,
    day,
    theme,
    color,
    display_mode="auto",
    ruleset="standard",
    rows=MIN_ROWS,
    cols=MIN_COLS,
):
    p = lambda t, c: paint(t, c, theme, color)
    disp = (display_mode or profile.get("display_mode", "auto")).upper()
    is_demo = mode == "demo"
    eff_ruleset = ruleset if mode == "arcade" else "standard"
    ruleset_lbl = RULESET_LABELS.get(eff_ruleset, "Standard play")
    spacious = display_mode != "classic" and rows >= ENHANCED_MIN_ROWS
    sep = "-" * 76
    safe_stage = max(1, min(min(8, profile.get("career_unlocked", 1)), int(stage)))
    mission_name = MISSIONS[safe_stage - 1][0]

    def key_row(key_lbl, desc, desc_kind="text"):
        return f"  {p(f'{key_lbl:<7}', 'info')} {p(desc, desc_kind)}"

    ach_txt = f"Achievements: {len(profile['achievements'])}/{len(ACHIEVEMENTS)}"
    start_lbl = "[ENTER] Watch Demo" if is_demo else "[ENTER] Start shift"

    mode_lines = []
    for entry in MENU_ENTRIES:
        selected = entry["id"] == mode
        mark = ">" if selected else " "
        line_txt = f" {mark} {entry['key']} {entry['label']:<11} {entry['description']}"
        mode_lines.append(p(clip_ansi(line_txt, MIN_COLS - 2), "accent" if selected else "text"))

    lines = [
        p("  PAYMENT RUSH 2.4   /   OPERATIONS ARCADE", "accent"),
        "  Keep payments moving. Stay calm when production fails.",
        sep,
        p("  GAME MODES", "info"),
        *mode_lines,
    ]
    if spacious:
        lines.append("")
    lines += [
        sep,
        sep,
        p("  GAME SETTINGS", "info"),
    ]
    if is_demo:
        lines += [
            f"  {p('DEMO', 'info')}    90s automated shift. No input required, no progress saved.",
            f"  Career: {safe_stage}/8 {mission_name}  {p('[J/K]', 'info')} Select unlocked mission",
        ]
    else:
        diff_desc = f"Difficulty: {diff.upper()} (change difficulty)"
        if mode == "arcade":
            best_key = best_record_key("arcade", diff, 1, eff_ruleset)
            best_val = profile.get("best", {}).get(best_key, 0)
            rules_row = (
                f"  {p('[O]    ', 'info')} "
                + p(f"Ruleset: {ruleset_lbl}", "info" if eff_ruleset == "operations" else "text")
                + f"  Best: {best_val:,}  {p('[I]', 'info')} Ops practice"
            )
        elif mode == "sandbox":
            rules_row = key_row("[O]", "Sandbox: Scores are not saved (Operations in Arcade)")
        else:
            rules_row = key_row("[O]", f"Ruleset: {ruleset_lbl} (Operations in Arcade mode)")
        lines += [
            key_row("[D]", diff_desc),
            rules_row,
            f"  Career: {safe_stage}/8 {mission_name}  {p('[J/K]', 'info')} Select unlocked mission",
        ]

    if spacious:
        if not is_demo:
            lines.append(f"          {MISSIONS[safe_stage - 1][1]}")
        lines += [
            key_row("[A]", ach_txt),
            key_row("[T]", f"Theme: {theme}"),
            key_row("[V]", f"Display: {disp}"),
            f"  {p('[H]    ', 'info')} Guide   {p('[L]', 'info')} Records   {p('[N]', 'info')} Training exercises",
        ]
    else:
        lines.append(
            f"  {p('[A]    ', 'info')} {ach_txt}   "
            f"{p('[T]', 'info')} Theme: {theme}   "
            f"{p('[V]', 'info')} Display: {disp}"
        )
        lines.append(f"  {p('[H]    ', 'info')} Guide   {p('[L]', 'info')} Records   {p('[N]', 'info')} Training exercises")

    lines.append(p(f"  {start_lbl}   [G] Learn to play   [Q] Quit", "accent"))
    if spacious:
        lines.append("")
    lines += [
        sep,
        sep,
        p("  DISCLAIMER", "info"),
        "  All payments are fictional. No connection to banking systems.",
        sep,
        f"  {p('DEVELOPED BY:', 'info')} Denis Malendra",
    ]
    lines = [clip_ansi(ln, max(MIN_COLS, cols) - 1) for ln in lines[:max(MIN_ROWS, rows)]]
    return TrainingEntry(lines, theme, color)


def help_screen(theme, color, in_shift=False):
    p = lambda t, c: paint(t, c, theme, color)
    practice_line = (
        "  Guided practice is available from the main menu after this shift."
        if in_shift
        else "  [G] Learn to play   [I] Operations practice   [N] Training exercises"
    )
    footer = "  [ENTER] Return to shift" if in_shift else "  [ENTER] Return to menu    [G] Learn to play"
    lines = [
        p("  HOW TO PLAY / QUICK GUIDE", "accent"),
        "-" * 76,
        "  Modes: 1 Arcade (90s) | 2 Career (8 missions) | 3 Sandbox | 4 Watch Demo",
        "  Every row is a fictional payment. Arrows/W/S select; ENTER opens details.",
        "  Route by the FIRST matching condition:",
        p("  4 REJECT    Repeated reference (even if it is also risky/urgent)", "warn"),
        "  3 REVIEW    Risk alert (even if urgent)",
        "  1 INSTANT   Urgent with no risk/repeat",
        "  2 STANDARD  All other new payments",
        "",
        "  SLA is the time left before a payment expires. Watch the queue.",
        "  In details: LEFT/RIGHT scroll history; . full text; UP/DOWN next; ESC back.",
        "  Operations ruleset (Arcade): inspect evidence before routing with 1-4/C/R.",
        "",
        p("  UNKNOWN/MISMATCH: C checks/reconciles. RETRY: R reuses original ref.", "info"),
        "  Never blindly retry an unknown payment. A settled outcome is final.",
        "  DOWN: F activates backup (credits); B trips free circuit breaker.",
        "  E recovers dead-letter queue (DLQ); V rebalances settlement liquidity.",
        "  U shop; A audit/Payments; P pause; Q end shift; Watch Demo: P/R/Enter/Q.",
        practice_line,
        "",
        p(footer, "accent"),
    ]
    return lines if in_shift else TrainingEntry(lines, theme, color)


def tutorial_screen(snap, theme, color, cols=MIN_COLS, rows=MIN_ROWS):
    """Render the shared 5-step guided practice exercise cleanly within 78x25+."""
    p = lambda t, c: paint(t, c, theme, color)
    width = min(76, max(74, cols - 2))
    sep = "-" * width
    header = snap["header"].replace("\u00b7", "-")
    lines = [
        p(f" PAYMENT RUSH   /   {header.upper()}", "accent"),
        sep,
        f" Policy: {POLICY_STRIP_COMPACT}",
        " Unscored guided exercise. No timer, no score or career impact.",
        sep,
    ]
    if snap["finished"]:
        lines += [
            "",
            p("  PRACTICE COMPLETE", "good"),
            "  You routed regular, urgent, risk, repeat and failover payments.",
            "",
            "  Ready to run a live shift? Start Arcade or return to the menu.",
            "",
            p("  [ENTER] Start Arcade      [M / ESC] Main menu", "accent"),
        ]
        return [clip_ansi(ln, cols - 1) for ln in lines[:rows]]

    tx = snap["payment"]
    flags = []
    if tx["duplicate"]:
        flags.append("REPEAT")
    if tx["risk"]:
        flags.append("RISK")
    if tx["urgent"]:
        flags.append("URGENT")
    if not flags:
        flags.append("REGULAR")

    lane_std = snap["lanes"]["STANDARD"]
    lane_kind = "bad" if lane_std == "DOWN" else "info" if lane_std == "BACKUP" else "good"
    lines += [
        p(" PRACTICE PAYMENT", "info"),
        "    REF     SRC    AMOUNT(CR)   FLAGS            STATE",
        (
            p(" > ", "sel_mark")
            + p(f"#{tx['reference']}", "sel_ref")
            + f"  {tx['source']:<3}  {tx['cents']/100:>10,.2f}   {', '.join(flags):<15}  "
            + p(tx["state"], "good" if snap["step_complete"] else "text")
        ),
        "",
        f" LANE STATUS:  INSTANT [OPEN]   "
        + p(f"STANDARD [{lane_std}]", lane_kind)
        + "   REVIEW [OPEN]",
    ]
    if snap["budget"] is not None:
        lines.append(
            f" PRACTICE CREDITS: {snap['budget']} CR"
            + (f"   Backup cost: {snap['failover_cost']} CR (no upgrades)" if not snap["backup_active"] else "   Backup active")
        )
    else:
        lines.append("")

    lines += [
        sep,
        p(f" STEP {snap['step']}/{snap['total_steps']}: {snap['instruction']}", "info"),
        p(f" Expected action: [{snap['expected_key'].upper()}] {snap['expected_label']}", "accent"),
    ]
    if snap["feedback"]:
        fb_lines = wrap(snap["feedback"], width - 2) or [""]
        for fb in fb_lines[:2]:
            lines.append(p(" " + fb, snap["feedback_kind"]))
    else:
        lines.append(" Waiting for your key press...")

    lines.append(sep)
    if snap["step_complete"]:
        lines.append(p(" [ENTER / SPACE] Next step          [ESC / Q] Skip to menu", "good"))
    else:
        controls = [
            ("1", "Instant"), ("2", "Standard"), ("3", "Review"), ("4", "Reject"),
        ]
        if snap["requires_backup"]:
            controls.append(("f", "Backup 35 CR"))
        rendered = []
        for k, lbl in controls:
            tag = f"[{k.upper()}] {lbl}"
            rendered.append(p(tag, "sel_ref") if k == snap["expected_key"] else tag)
        lines.append(" " + "   ".join(rendered))
        lines.append(" [ESC / Q] Skip practice and return to menu")
    return [clip_ansi(ln, cols - 1) for ln in lines[:rows]]


def training_screen(snap, theme, color, cols=MIN_COLS):
    def paragraph(text, kind="text"):
        return [paint("  " + line, kind, theme, color) for line in wrap(text, min(cols - 3, 76))]

    lines = paragraph(snap["title"].upper(), "accent") + [""]
    lines += paragraph(snap["objective"])
    for status in snap["status"]:
        lines += paragraph(status, "info")
    lines += [""] + paragraph(snap["prompt"]) + paragraph(snap["feedback"], snap["feedback_kind"])
    lines.append("")
    labels = [f"[{key.upper() if key != 'escape' else 'ESC'}] {label}" for key, label in snap["actions"]]
    per_line = 4 if snap["status"] else 1
    for start in range(0, len(labels), per_line):
        lines += paragraph("   ".join(labels[start:start + per_line]), "accent")
    return lines


def operations_practice_screen(snap, theme, color, cols=MIN_COLS, rows=MIN_ROWS):
    """Render the 4-step untimed Operations investigation practice within 78x25+."""
    p = lambda t, c: paint(t, c, theme, color)
    width = min(76, max(74, cols - 2))
    sep = "-" * width
    header = snap["header"].replace("\u00b7", "-")
    lines = [
        p(f" PAYMENT RUSH   /   {header.upper()}", "accent"),
        sep,
        f" Policy: {POLICY_STRIP_COMPACT}",
        " Untimed Operations practice. No records or credits awarded.",
        sep,
    ]
    if snap["finished"]:
        lines += [
            "",
            p("  OPERATIONS PRACTICE COMPLETE", "good"),
            "  You inspected evidence, applied precedence, checked UNKNOWN with C,",
            "  saw blocked early R, and retried safely after confirming NOT SETTLED.",
            "",
            p("  [ENTER] Start Operations shift      [M / ESC] Main menu", "accent"),
        ]
        return [clip_ansi(ln, cols - 1) for ln in lines[:rows]]

    tx = snap["payment"]
    parties = tx["parties"]
    prior_txt = tx["prior_match"] or "None"
    lines += [
        p(f" {tx['display_id']}   {tx['status']}   Ref {tx['reference']}", "info"),
        f" {tx['source_name']}   {tx['amount_display']}   Purpose: {tx['purpose']}   Priority: {tx['priority']}",
        f" Sender: {parties['sender_name']} ({parties['sender_account_masked']}, {parties['sender_bank']})",
        f" Benef.: {parties['beneficiary_name']} ({parties['beneficiary_account_masked']}, {parties['beneficiary_bank']})",
        p(f" Previous submission: {prior_txt}"[:width], "bad" if tx["prior_match"] else "muted"),
        p(f" Screening: {tx['screening']}"[:width], "warn" if tx["screening"] != "Screening clear" else "good"),
        sep,
    ]
    for ev in tx["events"][-3:]:
        lines.append(f" {ev['time']}  {ev['label']}"[:width])
    lines.append(sep)
    for ln in (wrap(snap["instruction"], width - 2) or [""])[:2]:
        lines.append(p(" " + ln, "info"))
    if snap["feedback"]:
        for ln in (wrap(snap["feedback"], width - 2) or [""])[:2]:
            lines.append(p(" " + ln, snap["feedback_kind"]))
    lines.append(sep)
    if snap["step_complete"]:
        lines.append(p(" [ENTER / SPACE] Next payment          [ESC / Q] Skip to menu", "good"))
    else:
        lines.append(" [1] Instant  [2] Standard  [3] Review  [4] Reject  [C] Check  [R] Retry")
        lines.append(" [ESC / Q] Skip practice and return to menu")
    return [clip_ansi(ln, cols - 1) for ln in lines[:rows]]


def _format_ops_compact_row(g, tx, is_selected, p):
    """Operations queue row: ID, source, amount, attention, and SLA ONLY (no routing flags)."""
    dl = g.payment_deadline(tx, cells=6)
    marker = p(" >  ", "sel_mark") if is_selected else "    "
    pid_txt = format_payment_id(tx.id)
    pid_str = p(f"{pid_txt:<10}", "sel_ref") if is_selected else p(f"{pid_txt:<10}", "text")
    src_amt = f"  {tx.source:<3} {tx.cents/100:>10,.2f} CR  "
    is_exc = tx.state in ("UNKNOWN", "MISMATCH", "CHECK", "RECONCILE", "RETRY")
    is_crit = dl["remaining_ticks"] <= 30 and not dl["held"]
    if is_exc or tx.from_dlq or is_crit:
        att_lbl = "! Attention"
        att_str = p(f"{att_lbl:<15}", "warn" if is_exc or tx.from_dlq else "bad")
    else:
        att_str = p(f"{'-':<15}", "muted")
    sec = dl["remaining_seconds"]
    if dl["held"]:
        sla_str = p(f"HELD {sec:>2}s", "warn")
    elif dl["urgency"] == "bad":
        sla_str = p(f"! {sec:>2}s", "bad")
    elif dl["urgency"] == "warn":
        sla_str = p(f"  {sec:>2}s", "warn")
    else:
        sla_str = p(f"  {sec:>2}s", "text")
    return f"{marker}{pid_str}{src_amt}{att_str} {sla_str}"


def _format_ops_enhanced_row(g, tx, is_selected, p, inner_w):
    """Operations enhanced queue row: ID, source, amount, attention, and deadline bar ONLY."""
    dl = g.payment_deadline(tx, cells=6)
    marker = p(">", "sel_mark") if is_selected else " "
    pid_txt = format_payment_id(tx.id)
    pid_str = p(f"{pid_txt:<10}", "sel_ref") if is_selected else p(f"{pid_txt:<10}", "text")
    src_str = f"{tx.source:<3}"
    amt_str = f"{tx.cents/100:>10,.2f} CR"
    is_exc = tx.state in ("UNKNOWN", "MISMATCH", "CHECK", "RECONCILE", "RETRY")
    is_crit = dl["remaining_ticks"] <= 30 and not dl["held"]
    if is_exc or tx.from_dlq or is_crit:
        att_str = p(f"{'! Attention':<22}", "warn" if is_exc or tx.from_dlq else "bad")
    else:
        att_str = p(f"{'-':<22}", "muted")
    bar_txt = _deadline_bar(dl["filled_cells"], 6)
    sec = dl["remaining_seconds"]
    if dl["held"]:
        dl_str = p(f"{bar_txt} HELD {sec:>2}s", "warn")
    elif dl["urgency"] == "bad":
        dl_str = p(f"{bar_txt} ! {sec:>2}s", "bad")
    elif dl["urgency"] == "warn":
        dl_str = p(f"{bar_txt}   {sec:>2}s", "warn")
    else:
        dl_str = p(f"{bar_txt}   {sec:>2}s", "good")
    body = f" {marker} {pid_str}  {src_str}  {amt_str}  {att_str} {dl_str}"
    body = clip_ansi(body, inner_w)
    pad = max(0, inner_w - cell_width(body))
    return body + (" " * pad)


@dataclass
class DetailScrollState:
    """Independent scrolling and overflow toggle state for single-screen payment details."""
    history_offset: int = 0
    history_anchor: tuple[int, int] | None = None
    history_delta: int = 0
    history_max_offset: int = 0
    overflow_open: bool = False
    overflow_offset: int = 0
    overflow_delta: int = 0
    overflow_max_offset: int = 0
    has_overflow: bool = False

    def reset(self):
        self.history_offset = 0
        self.history_anchor = None
        self.history_delta = 0
        self.history_max_offset = 0
        self.overflow_open = False
        self.overflow_offset = 0
        self.overflow_delta = 0
        self.overflow_max_offset = 0
        self.has_overflow = False

    def move(self, delta: int):
        if self.overflow_open:
            self.overflow_delta += int(delta)
        else:
            self.history_delta += int(delta)

    def toggle_overflow(self) -> bool:
        if self.overflow_open:
            self.overflow_open = False
            self.overflow_offset = 0
            self.overflow_delta = 0
            return True
        if self.has_overflow:
            self.overflow_open = True
            self.overflow_offset = 0
            self.overflow_delta = 0
            return True
        return False

    def sync_from_render(self, state: dict):
        self.history_offset = state["history_offset"]
        self.history_max_offset = state["history_max_offset"]
        self.history_anchor = state["history_anchor"]
        self.history_delta = 0
        self.has_overflow = state["has_overflow"]
        self.overflow_open = state["overflow_open"]
        self.overflow_offset = state["overflow_offset"]
        self.overflow_max_offset = state["overflow_max_offset"]
        self.overflow_delta = 0


_SHORT_STATUS_LABELS = {
    "Pending routing": "Pending",
    "Pending routing - Recovered": "Pending (DLQ)",
    "Pending routing · Recovered": "Pending (DLQ)",
    "Settlement unconfirmed": "Unconfirmed",
    "Ledger discrepancy": "Mismatch",
    "Checking settlement": "Checking",
    "Reconciling ledger": "Reconciling",
    "Confirmed unsettled": "Unsettled",
    "Confirmed unsettled [RETRY]": "RETRY unsettled",
    "Expired or overflowed - In recovery queue": "In DLQ",
    "Expired or overflowed · In recovery queue": "In DLQ",
    "Incorrect disposition": "Wrong choice",
    "Duplicate prevented": "Dup prevented",
    "Recovery skipped": "Rec skipped",
    "Sent for review": "Reviewed",
}


def sanitize_detail_text(value, ascii_only: bool = False) -> str:
    """Strip ANSI/control characters from detail text and optionally convert to pure ASCII."""
    if value is None:
        return ""
    text = ANSI_RE.sub("", str(value)).replace("\r\n", " ")
    out = []
    for ch in text:
        code = ord(ch)
        if ch in ("\t", "\r", "\n"):
            out.append(" ")
        elif code < 32 or 127 <= code <= 159:
            continue
        elif ascii_only and code >= 128:
            if ch == "\u00b7":
                out.append("-")
            elif ch == "\u2192":
                out.append("->")
            elif ch in ("\u2013", "\u2014"):
                out.append("-")
            elif ch == "\u2026":
                out.append("...")
            else:
                out.append("?")
        else:
            out.append(ch)
    return "".join(out)


def resolve_detail_geometry(
    cols: int = MIN_COLS,
    rows: int = MIN_ROWS,
    display_mode: str = "auto",
    unicode_ok: bool = False,
    read_only: bool = False,
) -> dict:
    """Pure geometry resolver for single-screen payment details (Compact/Full/Extended/Split)."""
    c = max(MIN_COLS, int(cols))
    r = max(MIN_ROWS, int(rows))
    usable_w = c - 1  # Reserve one trailing column to avoid terminal auto-wrap.

    if display_mode == "classic":
        layout = "compact"
        unicode_borders = False
    else:
        if c >= DETAIL_SPLIT_MIN_COLS and r >= DETAIL_SPLIT_MIN_ROWS and not read_only:
            layout = "split"
        elif c >= DETAIL_EXTENDED_MIN_COLS and r >= DETAIL_EXTENDED_MIN_ROWS:
            layout = "extended"
        elif c >= DETAIL_FULL_MIN_COLS and r >= DETAIL_FULL_MIN_ROWS:
            layout = "full"
        else:
            layout = "compact"
        unicode_borders = bool(unicode_ok)

    if layout == "split":
        left_w = min(46, usable_w - 103)
        pane_sep_w = 3
        right_w = usable_w - left_w - pane_sep_w
        table_w = right_w
    else:
        left_w = 0
        pane_sep_w = 0
        right_w = usable_w
        table_w = usable_w

    pair_sep_w = 3
    pair_left_w = (table_w - pair_sep_w) // 2
    pair_right_w = (table_w - pair_sep_w) - pair_left_w

    party_label_w = 11
    party_rem = table_w - party_label_w - 6
    party_sender_w = party_rem // 2
    party_benef_w = party_rem - party_sender_w

    if layout == "compact":
        event_slots = max(3, r - 22)
    elif layout == "full":
        event_slots = max(5, r - 25)
    elif layout == "extended":
        event_slots = max(8, r - 27)
    else:
        event_slots = max(10, r - 29)

    return {
        "cols": c,
        "rows": r,
        "usable_w": usable_w,
        "layout": layout,
        "unicode_borders": unicode_borders,
        "left_w": left_w,
        "pane_sep_w": pane_sep_w,
        "right_w": right_w,
        "table_w": table_w,
        "pair_left_w": pair_left_w,
        "pair_right_w": pair_right_w,
        "party_label_w": party_label_w,
        "party_sender_w": party_sender_w,
        "party_benef_w": party_benef_w,
        "event_slots": event_slots,
    }


def _detail_status_role(state: str) -> str:
    if state == "NEW":
        return "accent"
    if state == "RETRY":
        return "accent"
    if state in ("FLIGHT", "CHECK", "RECONCILE"):
        return "info"
    if state in ("settled", "reviewed", "rejected"):
        return "good"
    if state in ("UNKNOWN", "MISMATCH", "DLQ"):
        return "warn"
    return "bad"


def _detail_status_display(detail: dict, ascii_only: bool) -> str:
    raw = sanitize_detail_text(detail.get("status", ""), ascii_only=ascii_only)
    if detail.get("state") == "RETRY" and "RETRY" not in raw:
        return f"{raw} [RETRY]"
    return raw


def _short_status(status_text: str) -> str:
    if status_text in _SHORT_STATUS_LABELS:
        return _SHORT_STATUS_LABELS[status_text]
    if status_text.startswith("Processing via "):
        return "In " + status_text[len("Processing via "):]
    return status_text


def _detail_sla_parts(detail: dict) -> tuple[str, str]:
    """Return (sla_text, color_role) preserving zero as a real value and -- only when absent."""
    rem = detail.get("remaining_seconds")
    if rem is None:
        return "SLA --", "muted"
    sec = int(rem)
    if detail.get("held"):
        return f"SLA HELD {sec}s", "warn"
    urg = detail.get("sla_urgency")
    if urg == "bad":
        return f"SLA ! {sec}s", "bad"
    if urg == "warn":
        return f"SLA {sec}s", "warn"
    return f"SLA {sec}s", "good"


def _detail_recovery_text(detail: dict, ascii_only: bool) -> tuple[str, str]:
    rec = detail.get("recovery")
    if not rec:
        return "None", "muted"
    reason = sanitize_detail_text(rec.get("reason") or "DLQ", ascii_only=ascii_only)
    cnt = int(rec.get("recovered_count") or 0)
    if rec.get("in_dlq"):
        txt = f"DLQ {reason} (x{cnt})" if cnt > 0 else f"DLQ {reason}"
    else:
        txt = f"{reason} (x{cnt})" if cnt > 0 else reason
    return txt, "warn"


def _fit_cell_plain(text: str, width: int, overflow_log: list, field_name: str, protect: bool = False) -> str:
    if width <= 0:
        return ""
    if len(text) <= width:
        return text.ljust(width)
    if protect:
        return text[:width].ljust(width)
    overflow_log.append((field_name, text))
    if width == 1:
        return "~"
    return (text[:width - 1] + "~").ljust(width)


def _fit_kv_cell(
    label: str,
    short_label: str,
    value: str,
    width: int,
    overflow_log: list,
    field_name: str,
    val_kind: str,
    p,
    label_pad: int = 10,
    alt_value: str | None = None,
    protect: bool = False,
) -> str:
    """Fit label + value into raw width before styling, following overflow order."""
    # 1. Normal padded label
    lbl_padded = label.ljust(label_pad)
    if len(lbl_padded) + len(value) <= width:
        pad = width - len(lbl_padded) - len(value)
        return p(lbl_padded, "muted") + p(value, val_kind) + (" " * pad)
    # 2. Remove decorative padding
    lbl_tight = label + " "
    if len(lbl_tight) + len(value) <= width:
        pad = width - len(lbl_tight) - len(value)
        return p(lbl_tight, "muted") + p(value, val_kind) + (" " * pad)
    # 3. Shorten label
    lbl_short = short_label + " "
    if len(lbl_short) + len(value) <= width:
        pad = width - len(lbl_short) - len(value)
        return p(lbl_short, "muted") + p(value, val_kind) + (" " * pad)
    # 4. Established short value
    if alt_value:
        if len(lbl_padded) + len(alt_value) <= width:
            pad = width - len(lbl_padded) - len(alt_value)
            return p(lbl_padded, "muted") + p(alt_value, val_kind) + (" " * pad)
        if len(lbl_tight) + len(alt_value) <= width:
            pad = width - len(lbl_tight) - len(alt_value)
            return p(lbl_tight, "muted") + p(alt_value, val_kind) + (" " * pad)
        if len(lbl_short) + len(alt_value) <= width:
            pad = width - len(lbl_short) - len(alt_value)
            return p(lbl_short, "muted") + p(alt_value, val_kind) + (" " * pad)
    # 5. Protected values keep full text (drop label if necessary)
    if protect and len(value) <= width:
        pad = width - len(value)
        return p(value, val_kind) + (" " * pad)
    # 6. Trailing ASCII ~ marker + overflow capture
    avail = max(1, width - len(lbl_short))
    if not protect:
        overflow_log.append((field_name, value))
    clipped = (value[:avail - 1] + "~") if (not protect and avail >= 2) else value[:avail]
    pad = max(0, width - len(lbl_short) - len(clipped))
    return p(lbl_short, "muted") + p(clipped, val_kind) + (" " * pad)


def _fit_line_with_label(
    label: str,
    short_label: str,
    value: str,
    width: int,
    overflow_log: list,
    field_name: str,
    val_kind: str,
    p,
    label_pad: int = 10,
    protect: bool = False,
) -> str:
    return _fit_kv_cell(
        label, short_label, value, width, overflow_log, field_name, val_kind, p,
        label_pad=label_pad, protect=protect,
    )


def _wrap_labeled_block(
    label: str,
    short_label: str,
    value: str,
    width: int,
    max_lines: int,
    overflow_log: list,
    field_name: str,
    val_kind: str,
    p,
    label_pad: int = 10,
) -> list[str]:
    """Wrap a labeled field across up to max_lines before marking ~ overflow."""
    if max_lines <= 1:
        return [_fit_line_with_label(label, short_label, value, width, overflow_log, field_name, val_kind, p, label_pad=label_pad)]
    prefix = label.ljust(label_pad)
    if len(prefix) + len(value) <= width:
        pad = width - len(prefix) - len(value)
        return [p(prefix, "muted") + p(value, val_kind) + (" " * pad)]
    cont_pad = " " * label_pad
    first_w = max(8, width - label_pad)
    chunks = wrap(value, width=first_w, break_long_words=True, break_on_hyphens=False) or [""]
    if len(chunks) <= max_lines:
        out = []
        for idx, chunk in enumerate(chunks):
            head = p(prefix, "muted") if idx == 0 else cont_pad
            pad = max(0, width - label_pad - len(chunk))
            out.append(head + p(chunk, val_kind) + (" " * pad))
        return out
    overflow_log.append((field_name, value))
    kept = chunks[:max_lines]
    last = kept[-1]
    if len(last) >= first_w:
        last = last[:max(1, first_w - 1)] + "~"
    else:
        last = last + "~"
    kept[-1] = last
    out = []
    for idx, chunk in enumerate(kept):
        head = p(prefix, "muted") if idx == 0 else cont_pad
        pad = max(0, width - label_pad - len(chunk))
        out.append(head + p(chunk, val_kind) + (" " * pad))
    return out


def _compose_header_line1(
    g,
    detail: dict,
    width: int,
    include_queue: bool,
    ascii_only: bool,
    p,
) -> str:
    """Compose Row 1 (ID, status, SLA, optional queue occupancy) without clipping ID/SLA/queue."""
    disp_id = sanitize_detail_text(detail["display_id"], ascii_only=ascii_only)
    st_full = _detail_status_display(detail, ascii_only=ascii_only)
    st_short = _short_status(st_full)
    st_role = _detail_status_role(detail["state"])
    sla_txt, sla_role = _detail_sla_parts(detail)
    if not detail["in_queue"]:
        q_short = "Outside queue"
        q_full = f"{q_short} | Queue {len(g.queue)}/{g.queue_limit}" if include_queue else q_short
    elif include_queue:
        q_full = f"Queue {len(g.queue)}/{g.queue_limit}"
        q_short = f"Q {len(g.queue)}/{g.queue_limit}"
    else:
        q_full = q_short = ""

    for st_cand in (st_full, st_short):
        for q_cand in ((q_full, q_short) if q_full else ("",)):
            parts_plain = [disp_id, st_cand, sla_txt] + ([q_cand] if q_cand else [])
            if sum(len(x) for x in parts_plain) + 2 * (len(parts_plain) - 1) <= width:
                sep = "  "
                styled = [p(disp_id, "accent"), p(st_cand, st_role), p(sla_txt, sla_role)]
                if q_cand:
                    styled.append(p(q_cand, "warn" if not detail["in_queue"] else "info"))
                line = sep.join(styled)
                pad = max(0, width - cell_width(line))
                return line + (" " * pad)
            if sum(len(x) for x in parts_plain) + (len(parts_plain) - 1) <= width:
                sep = " "
                styled = [p(disp_id, "accent"), p(st_cand, st_role), p(sla_txt, sla_role)]
                if q_cand:
                    styled.append(p(q_cand, "warn" if not detail["in_queue"] else "info"))
                line = sep.join(styled)
                pad = max(0, width - cell_width(line))
                return line + (" " * pad)

    # Last-resort compact status while keeping ID, SLA, and occupancy unclipped.
    q_use = q_short if q_full else ""
    fixed = len(disp_id) + len(sla_txt) + (len(q_use) + 1 if q_use else 0) + 2
    avail_st = max(4, width - fixed)
    st_trim = st_short[:avail_st]
    styled = [p(disp_id, "accent"), p(st_trim, st_role), p(sla_txt, sla_role)]
    if q_use:
        styled.append(p(q_use, "info"))
    line = " ".join(styled)
    pad = max(0, width - cell_width(line))
    return line + (" " * pad)


def _compose_incident_line2(
    g,
    detail: dict | None,
    paused: bool,
    width: int,
    read_only: bool,
    ascii_only: bool,
    p,
) -> str:
    """Compose Row 2 (Incident/Pause + Other earliest SLA, or READ ONLY lock for Audit)."""
    if read_only:
        sep = " | " if ascii_only else " · "
        msg = f"READ ONLY{sep}Payment actions locked in Audit view"
        clipped = msg[:width]
        return p(clipped.ljust(width), "info")

    opened_id = detail["id"] if detail is not None else None
    other_dls = [
        g.payment_deadline(tx, cells=6)
        for tx in g.queue
        if tx.id != opened_id
    ]
    if other_dls:
        earliest = min(other_dls, key=lambda d: d["remaining_ticks"])
        if earliest["held"]:
            other_txt = f"Other earliest SLA HELD {earliest['remaining_seconds']}s"
            other_short = f"Other SLA HELD {earliest['remaining_seconds']}s"
            other_role = "warn"
        elif earliest["urgency"] == "bad":
            other_txt = f"Other earliest SLA ! {earliest['remaining_seconds']}s"
            other_short = f"Other SLA ! {earliest['remaining_seconds']}s"
            other_role = "bad"
        elif earliest["urgency"] == "warn":
            other_txt = f"Other earliest SLA {earliest['remaining_seconds']}s"
            other_short = f"Other SLA {earliest['remaining_seconds']}s"
            other_role = "warn"
        else:
            other_txt = f"Other earliest SLA {earliest['remaining_seconds']}s"
            other_short = f"Other SLA {earliest['remaining_seconds']}s"
            other_role = "info"
    else:
        other_txt = "No other queued"
        other_short = "Queue clear"
        other_role = "muted"

    # Fit the incident names and the other deadline before adding any optional detail.
    avail = width - len(other_short) - 2
    inc_txt, inc_role = _incident_summary(g, paused, avail)
    other = other_txt if len(inc_txt) + len(other_txt) + 2 <= width else other_short
    gap = max(1, width - len(inc_txt) - len(other))
    return p(inc_txt[:width - gap - len(other)], inc_role) + (" " * gap) + p(other, other_role)


def _compose_controls_footer(
    g,
    detail: dict | None,
    paused: bool,
    width: int,
    read_only: bool,
    layout: str,
    ascii_only: bool,
    p,
) -> list[str]:
    """Build final 3 control rows across all layouts without highlighting the answer."""
    sep_dot = " - " if ascii_only else " · "

    # Row 1: Payment actions or explicit lock reason
    if read_only:
        row1 = p("READ ONLY | Payment routing, check and retry are disabled in Audit view"[:width].ljust(width), "info")
    elif detail is None:
        msg = f"LOCKED | Record unavailable{sep_dot}Esc to queue"
        row1 = p(msg[:width].ljust(width), "bad")
    elif paused:
        msg = f"PAUSED | Resume with [P] to act on {detail['display_id']}"
        row1 = p(msg[:width].ljust(width), "warn")
    elif g.over:
        msg = "SHIFT ENDED | Payment actions locked"
        row1 = p(msg[:width].ljust(width), "warn")
    elif not detail["in_queue"]:
        st = sanitize_detail_text(detail["status"], ascii_only=ascii_only)
        msg = f"LOCKED | {st} (outside queue{sep_dot}Esc to return)"
        row1 = p(msg[:width].ljust(width), "warn")
    elif detail["state"] in ("UNKNOWN", "MISMATCH"):
        action = "Check status" if detail["state"] == "UNKNOWN" else "Reconcile ledger"
        row1 = p(f"[C] {action} before retrying"[:width].ljust(width), "warn")
    elif detail["state"] in ("CHECK", "RECONCILE"):
        msg = f"LOCKED | Check in progress for {detail['display_id']}"
        row1 = p(msg[:width].ljust(width), "info")
    else:
        actions = set(detail["actions"])
        def act_tag(key_ch, label):
            txt = f"[{key_ch.upper()}] {label}"
            return p(txt, "text") if key_ch in actions else p(txt, "muted")

        prefix = p(f"{detail['display_id']}  ", "accent") if layout == "split" else ""
        action_tokens = [
            act_tag("1", "Instant"),
            act_tag("2", "Standard"),
            act_tag("3", "Review"),
            act_tag("4", "Reject"),
            act_tag("c", "Check"),
            act_tag("r", "Retry"),
        ]
        spacer = "  " if width >= 72 else " "
        row1 = prefix + spacer.join(action_tokens)
        row1 = clip_ansi(row1, width)
        row1 = row1 + (" " * max(0, width - cell_width(row1)))

    # Row 2: Navigation
    audit_label = "[A] Impacts" if not read_only and g.active_incidents() else "[A] Audit"
    if read_only:
        nav_plain = "[Left/Right] History  [Esc] Payments list  [A/Q] Return to shift"
    elif detail is None:
        nav_plain = f"[Esc] Queue  {audit_label}"
    else:
        nav_plain = f"[Up/Down] Payment  [Left/Right] History  [Esc] Queue  {audit_label}"
    row2 = p(nav_plain[:width].ljust(width), "info")

    # Row 3: Global controls
    if read_only:
        row3_plain = "Audit view pauses shift clock. Retained shift history is read-only."
        row3 = p(row3_plain[:width].ljust(width), "muted")
    else:
        pause_lbl = "[P] Resume" if paused else "[P] Pause"
        options = g.recovery_options()
        parts = [_recovery_control(option, compact=True) for option in options.values()]
        controls = (pause_lbl, "[Q] End")
        if len(" ".join(parts + list(controls))) > width:
            nav = f"[Up/Down] Pay [Left/Right] History [Esc] Queue {audit_label}" if detail else f"[Esc] Queue {audit_label}"
            row2 = p(" ".join((nav, *controls))[:width].ljust(width), "info")
        else:
            parts.extend(controls)
        if width >= 96:
            parts.extend(("[U] Shop", "[?] Help"))
        row3_plain = " ".join(parts)
        row3 = p(row3_plain[:width].ljust(width), "text")

    return [row1, row2, row3]


def _render_table_body(
    g,
    detail: dict,
    geom: dict,
    scroll: DetailScrollState,
    paused: bool,
    read_only: bool,
    p,
) -> tuple[list[str], dict]:
    """Build the shared detail table body for Compact, Full, Extended, and Split right pane."""
    layout = geom["layout"]
    table_w = geom["table_w"]
    ascii_only = not geom["unicode_borders"]
    h = "─" if geom["unicode_borders"] else "-"
    v = "│" if geom["unicode_borders"] else "|"
    div = f" {v} "
    rule = p(h * table_w, "muted")

    overflow_log: list[tuple[str, str]] = []

    # --- Paired fields (TRANSACTION | PROCESSING) ---
    pl_w = geom["pair_left_w"]
    pr_w = geom["pair_right_w"]

    ref_val = sanitize_detail_text(detail["reference"], ascii_only=ascii_only)
    amt_val = sanitize_detail_text(detail["amount_display"], ascii_only=ascii_only)
    chan_val = sanitize_detail_text(detail.get("source_name") or detail.get("source") or "", ascii_only=ascii_only)
    chan_short = sanitize_detail_text(detail.get("source") or "", ascii_only=ascii_only)
    pri_raw = sanitize_detail_text(detail.get("priority") or "Regular", ascii_only=ascii_only)
    pri_val = "URGENT" if pri_raw.lower() == "urgent" else pri_raw
    pri_kind = "info" if pri_val == "URGENT" else "text"
    purp_val = sanitize_detail_text(detail.get("purpose") or "", ascii_only=ascii_only)

    lane_val = sanitize_detail_text(detail.get("lane") or "Unassigned", ascii_only=ascii_only)
    lane_kind = "info" if detail.get("lane") else "muted"
    att_val = str(int(detail.get("attempts", 0)))
    last_raw = detail.get("last_result")
    last_val = sanitize_detail_text(last_raw, ascii_only=ascii_only) if last_raw else "No result"
    last_kind = "text" if last_raw else "muted"
    rec_val, rec_kind = _detail_recovery_text(detail, ascii_only=ascii_only)
    recv_val = sanitize_detail_text(detail.get("created_time") or "+00:00.0", ascii_only=ascii_only)

    pair_head = (
        p("TRANSACTION".ljust(pl_w), "info")
        + p(div, "muted")
        + p("PROCESSING".ljust(pr_w), "info")
    )
    pair_rows = [
        pair_head,
        _fit_kv_cell("Reference", "Ref", ref_val, pl_w, overflow_log, "Reference", "text", p, protect=True)
        + p(div, "muted")
        + _fit_kv_cell("Lane", "Lane", lane_val, pr_w, overflow_log, "Lane", lane_kind, p),
        _fit_kv_cell("Amount", "Amt", amt_val, pl_w, overflow_log, "Amount", "accent", p, protect=True)
        + p(div, "muted")
        + _fit_kv_cell("Attempts", "Att", att_val, pr_w, overflow_log, "Attempts", "text", p, protect=True),
        _fit_kv_cell("Channel", "Src", chan_val, pl_w, overflow_log, "Channel", "text", p, alt_value=chan_short)
        + p(div, "muted")
        + _fit_kv_cell("Last", "Last", last_val, pr_w, overflow_log, "Last result", last_kind, p),
        _fit_kv_cell("Priority", "Pri", pri_val, pl_w, overflow_log, "Priority", pri_kind, p, protect=True)
        + p(div, "muted")
        + _fit_kv_cell("Recovery", "Rec", rec_val, pr_w, overflow_log, "Recovery", rec_kind, p),
        _fit_kv_cell("Purpose", "Purp", purp_val, pl_w, overflow_log, "Purpose", "text", p)
        + p(div, "muted")
        + _fit_kv_cell("Received", "Rcv", recv_val, pr_w, overflow_log, "Received", "text", p, protect=True),
    ]

    # --- Parties table (PARTIES | SENDER | BENEFICIARY) ---
    lbl_w = geom["party_label_w"]
    snd_w = geom["party_sender_w"]
    ben_w = geom["party_benef_w"]
    parties = detail["parties"]

    s_name = sanitize_detail_text(parties["sender_name"], ascii_only=ascii_only)
    b_name = sanitize_detail_text(parties["beneficiary_name"], ascii_only=ascii_only)
    s_acct = sanitize_detail_text(parties["sender_account_masked"], ascii_only=ascii_only)
    b_acct = sanitize_detail_text(parties["beneficiary_account_masked"], ascii_only=ascii_only)
    s_bank = sanitize_detail_text(parties["sender_bank"], ascii_only=ascii_only)
    b_bank = sanitize_detail_text(parties["beneficiary_bank"], ascii_only=ascii_only)

    party_rows = [
        p("PARTIES".ljust(lbl_w), "info") + p(div, "muted") + p("SENDER".ljust(snd_w), "info") + p(div, "muted") + p("BENEFICIARY".ljust(ben_w), "info"),
        p("Name".ljust(lbl_w), "muted") + p(div, "muted") + p(_fit_cell_plain(s_name, snd_w, overflow_log, "Sender name"), "text") + p(div, "muted") + p(_fit_cell_plain(b_name, ben_w, overflow_log, "Beneficiary name"), "text"),
        p("Account".ljust(lbl_w), "muted") + p(div, "muted") + p(_fit_cell_plain(s_acct, snd_w, overflow_log, "Sender account", protect=True), "text") + p(div, "muted") + p(_fit_cell_plain(b_acct, ben_w, overflow_log, "Beneficiary account", protect=True), "text"),
        p("Bank".ljust(lbl_w), "muted") + p(div, "muted") + p(_fit_cell_plain(s_bank, snd_w, overflow_log, "Sender bank"), "text") + p(div, "muted") + p(_fit_cell_plain(b_bank, ben_w, overflow_log, "Beneficiary bank"), "text"),
    ]

    # --- Evidence, Outcome & Feedback ---
    prior = detail.get("prior_match")
    if prior is not None:
        orig_id = sanitize_detail_text(prior["original_display_id"], ascii_only=ascii_only)
        p_stat = sanitize_detail_text(prior["prior_status"], ascii_only=ascii_only)
        orig_amt = sanitize_detail_text(prior["original_amount"], ascii_only=ascii_only)
        req_amt = sanitize_detail_text(prior["request_amount"], ascii_only=ascii_only)
        if prior.get("exact_match"):
            prior_val = f"Exact repeat of {orig_id} ({p_stat})"
        else:
            prior_val = f"Shared ref with {orig_id} ({p_stat})"
        match_val = f"Ref {ref_val} | Earlier {orig_amt} | This {req_amt}"
        prior_kind = "bad"
        match_kind = "bad"
    else:
        prior_val = "No previous submission"
        match_val = "--"
        prior_kind = "muted"
        match_kind = "muted"

    scr_raw = sanitize_detail_text(detail.get("screening") or "Screening clear", ascii_only=ascii_only)
    if scr_raw != "Screening clear":
        scr_val = f"[!] {scr_raw}"
        scr_kind = "warn"
    else:
        scr_val = "Clear"
        scr_kind = "good"

    wc = detail.get("wrong_choice")
    wc_summary = ""
    wc_expl = ""
    if wc:
        wc_summary = sanitize_detail_text(f"Chose {wc['chosen']}, expected {wc['expected']}.", ascii_only=ascii_only)
        wc_expl = sanitize_detail_text(wc.get("explanation") or "", ascii_only=ascii_only)

    closed_val = sanitize_detail_text(detail.get("closed_reason") or "", ascii_only=ascii_only)
    rec_info = detail.get("recovery")
    rec_note = sanitize_detail_text(
        f"{rec_info.get('reason') or 'DLQ'} - {rec_info.get('note') or ''}",
        ascii_only=ascii_only,
    ) if rec_info else ""
    fb_val = sanitize_detail_text(g.message, ascii_only=ascii_only) if not read_only else ""
    fb_kind = g.message_type if not read_only else "muted"

    evidence_rows: list[str] = []
    if layout == "compact":
        # Compact rows 15-18 (4 rows): feedback/divider, prior, match/context, screening.
        # Notifications NEVER overwrite evidence rows 16-18.
        if wc:
            row15_val = wc_summary if (prior is None and wc_expl) else (f"{wc_summary} {wc_expl}".strip())
            row15 = _fit_line_with_label("Mistake", "Err", row15_val, table_w, overflow_log, "Outcome", "bad", p, label_pad=10)
        elif read_only and closed_val:
            row15 = _fit_line_with_label("Outcome", "Out", closed_val, table_w, overflow_log, "Outcome", "warn", p, label_pad=10)
        elif not read_only and fb_val:
            row15 = _fit_line_with_label("Notice", "Msg", fb_val, table_w, overflow_log, "Feedback", fb_kind, p, label_pad=10)
        else:
            row15 = rule

        row16 = _fit_line_with_label("Prior", "Prior", prior_val, table_w, overflow_log, "Prior match", prior_kind, p, protect=(prior is not None))
        if prior is not None:
            row17 = _fit_line_with_label("Match", "Match", match_val, table_w, overflow_log, "Match comparison", match_kind, p, protect=True)
        elif wc and wc_expl:
            row17 = _fit_line_with_label("Policy", "Pol", wc_expl, table_w, overflow_log, "Policy explanation", "warn", p)
        elif closed_val and not read_only:
            row17 = _fit_line_with_label("Outcome", "Out", closed_val, table_w, overflow_log, "Outcome", "warn", p)
        elif rec_note:
            row17 = _fit_line_with_label("Recovery", "Rec", rec_note, table_w, overflow_log, "Recovery note", "warn", p)
        else:
            row17 = _fit_line_with_label("Match", "Match", "--", table_w, overflow_log, "Match comparison", "muted", p)
        row18 = _fit_line_with_label("Screening", "Scr", scr_val, table_w, overflow_log, "Screening", scr_kind, p, protect=(scr_kind == "warn"))
        evidence_rows = [row15, row16, row17, row18]

    elif layout == "full":
        # Full rows 16-20 (5 rows): prior, match, screening, outcome/recovery, feedback.
        row16 = _fit_line_with_label("Prior", "Prior", prior_val, table_w, overflow_log, "Prior match", prior_kind, p, protect=(prior is not None))
        row17 = _fit_line_with_label("Match", "Match", match_val, table_w, overflow_log, "Match comparison", match_kind, p, protect=(prior is not None))
        row18 = _fit_line_with_label("Screening", "Scr", scr_val, table_w, overflow_log, "Screening", scr_kind, p, protect=(scr_kind == "warn"))
        if wc:
            row19 = _fit_line_with_label("Mistake", "Err", f"{wc_summary} {wc_expl}".strip(), table_w, overflow_log, "Outcome", "bad", p)
        elif closed_val:
            row19 = _fit_line_with_label("Outcome", "Out", closed_val, table_w, overflow_log, "Outcome", "warn", p)
        elif rec_note:
            row19 = _fit_line_with_label("Recovery", "Rec", rec_note, table_w, overflow_log, "Recovery note", "warn", p)
        else:
            row19 = _fit_line_with_label("Outcome", "Out", "--", table_w, overflow_log, "Outcome", "muted", p)
        if read_only:
            row20 = _fit_line_with_label("Audit", "Audit", "Read-only retained record (no live mutations)", table_w, overflow_log, "Audit", "muted", p)
        else:
            row20 = _fit_line_with_label("Feedback", "Msg", fb_val or "--", table_w, overflow_log, "Feedback", fb_kind if fb_val else "muted", p)
        evidence_rows = [row16, row17, row18, row19, row20]

    elif layout == "extended":
        # Extended rows 16-22 (7 fixed rows: spend up to 2 extra rows on long evidence/outcome/feedback).
        row16 = _fit_line_with_label("Prior", "Prior", prior_val, table_w, overflow_log, "Prior match", prior_kind, p, protect=(prior is not None))
        row17 = _fit_line_with_label("Match", "Match", match_val, table_w, overflow_log, "Match comparison", match_kind, p, protect=(prior is not None))
        row18 = _fit_line_with_label("Screening", "Scr", scr_val, table_w, overflow_log, "Screening", scr_kind, p, protect=(scr_kind == "warn"))
        out_rows: list[str] = []
        if wc:
            out_rows.append(_fit_line_with_label("Mistake", "Err", wc_summary, table_w, overflow_log, "Outcome", "bad", p))
            if wc_expl:
                out_rows.append(_fit_line_with_label("Policy", "Pol", wc_expl, table_w, overflow_log, "Policy explanation", "warn", p))
        elif closed_val and rec_note:
            out_rows.append(_fit_line_with_label("Outcome", "Out", closed_val, table_w, overflow_log, "Outcome", "warn", p))
            out_rows.append(_fit_line_with_label("Recovery", "Rec", rec_note, table_w, overflow_log, "Recovery note", "warn", p))
        elif closed_val:
            out_rows.extend(_wrap_labeled_block("Outcome", "Out", closed_val, table_w, 2, overflow_log, "Outcome", "warn", p))
        elif rec_note:
            out_rows.extend(_wrap_labeled_block("Recovery", "Rec", rec_note, table_w, 2, overflow_log, "Recovery note", "warn", p))
        else:
            out_rows.append(_fit_line_with_label("Outcome", "Out", "--", table_w, overflow_log, "Outcome", "muted", p))
        while len(out_rows) < 2:
            out_rows.append(" " * table_w)

        fb_rows: list[str] = []
        if read_only:
            fb_rows.append(_fit_line_with_label("Audit", "Audit", "Read-only retained record (no live mutations)", table_w, overflow_log, "Audit", "muted", p))
        elif fb_val:
            fb_rows.extend(_wrap_labeled_block("Feedback", "Msg", fb_val, table_w, 2, overflow_log, "Feedback", fb_kind, p))
        else:
            fb_rows.append(_fit_line_with_label("Feedback", "Msg", "--", table_w, overflow_log, "Feedback", "muted", p))
        while len(fb_rows) < 2:
            fb_rows.append(" " * table_w)

        evidence_rows = [row16, row17, row18] + out_rows[:2] + fb_rows[:2]

    else:
        # Split right pane (width >= 100, 6 fixed rows: prior, match, screening, outcome x2, feedback x1).
        row1 = _fit_line_with_label("Prior", "Prior", prior_val, table_w, overflow_log, "Prior match", prior_kind, p, protect=(prior is not None))
        row2 = _fit_line_with_label("Match", "Match", match_val, table_w, overflow_log, "Match comparison", match_kind, p, protect=(prior is not None))
        row3 = _fit_line_with_label("Screening", "Scr", scr_val, table_w, overflow_log, "Screening", scr_kind, p, protect=(scr_kind == "warn"))
        out_rows = []
        if wc:
            out_rows.append(_fit_line_with_label("Mistake", "Err", wc_summary, table_w, overflow_log, "Outcome", "bad", p))
            if wc_expl:
                out_rows.append(_fit_line_with_label("Policy", "Pol", wc_expl, table_w, overflow_log, "Policy explanation", "warn", p))
        elif closed_val and rec_note:
            out_rows.append(_fit_line_with_label("Outcome", "Out", closed_val, table_w, overflow_log, "Outcome", "warn", p))
            out_rows.append(_fit_line_with_label("Recovery", "Rec", rec_note, table_w, overflow_log, "Recovery note", "warn", p))
        elif closed_val:
            out_rows.extend(_wrap_labeled_block("Outcome", "Out", closed_val, table_w, 2, overflow_log, "Outcome", "warn", p))
        elif rec_note:
            out_rows.extend(_wrap_labeled_block("Recovery", "Rec", rec_note, table_w, 2, overflow_log, "Recovery note", "warn", p))
        else:
            out_rows.append(_fit_line_with_label("Outcome", "Out", "--", table_w, overflow_log, "Outcome", "muted", p))
        while len(out_rows) < 2:
            out_rows.append(" " * table_w)
        fb_row = _fit_line_with_label("Feedback", "Msg", fb_val or "--", table_w, overflow_log, "Feedback", fb_kind if fb_val else "muted", p)
        evidence_rows = [row1, row2, row3] + out_rows[:2] + [fb_row]

    # --- History (newest first, reverse recorded sequence including ties) ---
    event_slots = geom["event_slots"]
    events_rev = list(reversed(detail.get("events") or []))
    events_keys = tuple((int(ev["tick"]), int(ev["seq"])) for ev in events_rev)
    total_ev = len(events_rev)
    omitted = int(detail.get("omitted_events", 0) or 0)

    hist_max_off = max(0, total_ev - event_slots)
    if scroll.history_anchor is not None and scroll.history_anchor in events_keys:
        base_off = events_keys.index(scroll.history_anchor)
    else:
        base_off = max(0, min(hist_max_off, scroll.history_offset))
    target_off = max(0, min(hist_max_off, base_off + scroll.history_delta))

    if scroll.history_delta != 0:
        resolved_anchor = events_keys[target_off] if (target_off > 0 and target_off < total_ev) else None
    else:
        if scroll.history_anchor is not None and scroll.history_anchor in events_keys:
            resolved_anchor = scroll.history_anchor
        elif target_off > 0 and target_off < total_ev:
            resolved_anchor = events_keys[target_off]
        else:
            resolved_anchor = None

    # Format visible slice of history and detect event text overflow too.
    visible_slice = events_rev[target_off:target_off + event_slots]
    formatted_events: list[str] = []
    for ev in visible_slice:
        ev_time = sanitize_detail_text(ev.get("time", "+00:00.0"), ascii_only=ascii_only)
        ev_lbl = sanitize_detail_text(ev.get("label", ""), ascii_only=ascii_only)
        raw_ev = f"{ev_time}  {ev_lbl}"
        if len(raw_ev) <= table_w:
            pad = table_w - len(raw_ev)
            formatted_events.append(p(ev_time, "muted") + "  " + p(ev_lbl, "text") + (" " * pad))
        else:
            overflow_log.append((f"Event {ev_time}", ev_lbl))
            avail_lbl = max(1, table_w - len(ev_time) - 2)
            clipped_lbl = (ev_lbl[:avail_lbl - 1] + "~") if avail_lbl >= 2 else "~"
            pad = max(0, table_w - len(ev_time) - 2 - len(clipped_lbl))
            formatted_events.append(p(ev_time, "muted") + "  " + p(clipped_lbl, "text") + (" " * pad))

    has_overflow = len(overflow_log) > 0
    effective_overflow_open = bool(scroll.overflow_open and has_overflow)

    if effective_overflow_open:
        ov_lines_plain: list[str] = []
        for fld, full_txt in overflow_log:
            wrapped = wrap(f"{fld}: {full_txt}", width=table_w, break_long_words=True, break_on_hyphens=False) or [f"{fld}:"]
            ov_lines_plain.extend(wrapped)
        ov_total = len(ov_lines_plain)
        ov_max_off = max(0, ov_total - event_slots)
        ov_off = max(0, min(ov_max_off, scroll.overflow_offset + scroll.overflow_delta))
        ov_end = min(ov_total, ov_off + event_slots)
        range_txt = f"{ov_off + 1}-{ov_end} of {ov_total}" if ov_total else "0 of 0"
        hist_left = "[.] History (Full text)"
        gap = max(1, table_w - len(hist_left) - len(range_txt))
        hist_head = p(hist_left, "accent") + (" " * gap) + p(range_txt, "info")
        hist_rows = [p(ln.ljust(table_w), "text") for ln in ov_lines_plain[ov_off:ov_off + event_slots]]
        while len(hist_rows) < event_slots:
            hist_rows.append(" " * table_w)
        hist_footer_plain = f"Full text {range_txt} | [Left/Right] Scroll lines | [.] Back to history"
        hist_footer = p(hist_footer_plain[:table_w].ljust(table_w), "info")
    else:
        ov_off = 0
        ov_max_off = 0
        if total_ev == 0:
            range_base = "0 of 0"
        else:
            range_base = f"{target_off + 1}-{min(total_ev, target_off + event_slots)} of {total_ev}"
        range_compact = f"{range_base} (+{omitted} omitted)" if (layout == "compact" and omitted > 0) else range_base

        if has_overflow:
            hist_left = "[.] Full text"
            hist_left_kind = "accent"
        else:
            hist_left = "HISTORY Newest first"
            hist_left_kind = "info"

        gap = max(1, table_w - len(hist_left) - len(range_compact))
        if len(hist_left) + 1 + len(range_compact) > table_w:
            range_compact = range_base
            gap = max(1, table_w - len(hist_left) - len(range_compact))
        hist_head = p(hist_left, hist_left_kind) + (" " * gap) + p(range_compact, "info")

        hist_rows = list(formatted_events)
        if total_ev == 0:
            hist_rows = [p("No recorded events yet.".ljust(table_w), "muted")]
        while len(hist_rows) < event_slots:
            hist_rows.append(" " * table_w)

        footer_parts = [f"Events {range_base}"]
        if omitted > 0:
            footer_parts.append(f"{omitted} earlier events omitted")
        if hist_max_off > 0:
            footer_parts.append("[Left/Right] Scroll")
        sep_f = " | " if ascii_only else " · "
        hist_footer_plain = sep_f.join(footer_parts)
        hist_footer = p(hist_footer_plain[:table_w].ljust(table_w), "muted")

    # Assemble body rows per layout contract
    if layout == "compact":
        # Rows 3-9 (sep + 6 pair), 10-14 (sep + 4 party), 15-18 (4 evidence), 19 (hist_head), 20..height-3 (events)
        body_lines = [rule] + pair_rows + [rule] + party_rows + evidence_rows + [hist_head] + hist_rows
    elif layout in ("full", "extended"):
        # Rows 4-10 (6 pair + sep), 11-15 (4 party + sep), 16-20/22 (5/7 evidence), hist_head, events, hist_footer
        body_lines = pair_rows + [rule] + party_rows + [rule] + evidence_rows + [hist_head] + hist_rows + [hist_footer]
    else:
        # Split right pane: ID/status/SLA, sep, 6 pair, sep, 4 party, sep, 6 evidence, hist_head, events, hist_footer
        top_id_line = _compose_header_line1(g, detail, table_w, include_queue=False, ascii_only=ascii_only, p=p)
        body_lines = (
            [top_id_line, rule]
            + pair_rows
            + [rule]
            + party_rows
            + [rule]
            + evidence_rows
            + [hist_head]
            + hist_rows
            + [hist_footer]
        )

    state_out = {
        "layout": layout,
        "history_offset": target_off,
        "history_max_offset": hist_max_off,
        "history_anchor": resolved_anchor,
        "event_slots": event_slots,
        "has_overflow": has_overflow,
        "overflow_open": effective_overflow_open,
        "overflow_offset": ov_off,
        "overflow_max_offset": ov_max_off,
    }
    return body_lines, state_out


def _render_split_left_pane(g, detail: dict | None, left_w: int, pane_h: int, ascii_only: bool, p) -> list[str]:
    """Build Split view left pane: queue heading, engine-ordered rows, range/status, bottom 6 network rows."""
    h = "-" if ascii_only else "─"
    is_ops = getattr(g, "ruleset", "standard") == "operations"
    opened_id = detail["id"] if detail is not None else None
    in_queue = bool(detail and detail["in_queue"])

    queue_slots = max(1, pane_h - 8)  # 1 heading + queue_slots + 1 range + 6 bottom network rows
    # Column widths inside left_w (36..46):
    # marker(2) + ID(10) + sp(1) + amount(10) + sp(1) + extra(left_w - 32) + sla(8)
    extra_w = max(0, left_w - 32)

    if extra_w >= 5:
        mid_lbl = "ATT" if is_ops else "FLG"
        head_plain = f"  {'QUEUE':<10} {'AMOUNT':>10} {mid_lbl:<{extra_w - 1}} {'SLA':>7}"
    else:
        head_plain = f"  {'QUEUE':<10} {'AMOUNT':>10}" + (" " * extra_w) + f" {'SLA':>7}"
    head_line = p(head_plain[:left_w].ljust(left_w), "info")

    # Determine queue window keeping opened queued ID in view; never sort!
    q_len = len(g.queue)
    if in_queue and opened_id is not None:
        opened_idx = next((i for i, tx in enumerate(g.queue) if tx.id == opened_id), None)
    else:
        opened_idx = None

    if opened_idx is not None:
        start = max(0, min(opened_idx - queue_slots // 2, max(0, q_len - queue_slots)))
    else:
        start = 0

    q_lines: list[str] = []
    for i in range(start, start + queue_slots):
        if i >= q_len:
            msg = "  Queue empty" if i == 0 else ""
            q_lines.append(p(msg.ljust(left_w), "muted"))
            continue
        tx = g.queue[i]
        dl = g.payment_deadline(tx, cells=6)
        is_marked = (opened_idx is not None and i == opened_idx)
        mark_str = p("> ", "sel_mark") if is_marked else "  "
        pid_txt = format_payment_id(tx.id)
        pid_str = p(f"{pid_txt:<10}", "sel_ref") if is_marked else p(f"{pid_txt:<10}", "text")
        amt_str = f"{tx.cents / 100:>10,.2f}"

        # Extra middle column: Operations NEVER reveals hidden flags for other rows!
        mid_str = ""
        if extra_w > 0:
            if is_ops:
                is_exc = tx.state in ("UNKNOWN", "MISMATCH", "CHECK", "RECONCILE", "RETRY")
                is_crit = dl["remaining_ticks"] <= 30 and not dl["held"]
                if is_exc or tx.from_dlq or is_crit:
                    tag = "!Att" if extra_w >= 5 else "!"
                    mid_str = " " + p(tag[:extra_w - 1].ljust(extra_w - 1), "warn" if (is_exc or tx.from_dlq) else "bad") if extra_w >= 2 else " "
                else:
                    mid_str = " " * extra_w
            else:
                if extra_w >= 7:
                    if tx.state in ("UNKNOWN", "MISMATCH", "RETRY", "CHECK", "RECONCILE"):
                        fl_txt, fl_kind = tx.state[:extra_w - 1], "warn" if tx.state in ("UNKNOWN", "MISMATCH") else "accent" if tx.state == "RETRY" else "info"
                    elif tx.duplicate:
                        fl_txt, fl_kind = "REPEAT", "bad"
                    elif tx.risk:
                        fl_txt, fl_kind = "RISK", "warn"
                    elif tx.urgent:
                        fl_txt, fl_kind = "URGENT", "info"
                    else:
                        fl_txt, fl_kind = "REG", "muted"
                    mid_str = " " + p(fl_txt[:extra_w - 1].ljust(extra_w - 1), fl_kind)
                elif extra_w >= 4:
                    if tx.state in ("UNKNOWN", "MISMATCH", "RETRY"):
                        fl_txt, fl_kind = tx.state[:3], "warn" if tx.state != "RETRY" else "accent"
                    elif tx.duplicate:
                        fl_txt, fl_kind = "RPT", "bad"
                    elif tx.risk:
                        fl_txt, fl_kind = "RSK", "warn"
                    elif tx.urgent:
                        fl_txt, fl_kind = "URG", "info"
                    else:
                        fl_txt, fl_kind = "REG", "muted"
                    mid_str = " " + p(fl_txt.ljust(extra_w - 1), fl_kind)
                else:
                    mid_str = " " * extra_w

        sec = dl["remaining_seconds"]
        if dl["held"]:
            sla_txt, sla_kind = f"HELD{sec:>2}s", "warn"
        elif dl["urgency"] == "bad":
            sla_txt, sla_kind = f"!  {sec:>2}s", "bad"
        elif dl["urgency"] == "warn":
            sla_txt, sla_kind = f"   {sec:>2}s", "warn"
        else:
            sla_txt, sla_kind = f"   {sec:>2}s", "text"
        sla_str = p(f"{sla_txt:>7}", sla_kind)

        row_str = f"{mark_str}{pid_str} {amt_str}{mid_str} {sla_str}"
        row_str = clip_ansi(row_str, left_w)
        row_str = row_str + (" " * max(0, left_w - cell_width(row_str)))
        q_lines.append(row_str)

    # Visible range / Outside queue status line
    if q_len == 0:
        rng_txt = "0 of 0"
    else:
        rng_txt = f"{start + 1}-{min(start + queue_slots, q_len)} of {q_len}"
    if not in_queue:
        stat_txt = f"Outside queue | {rng_txt}"
        range_line = p(stat_txt[:left_w].ljust(left_w), "warn")
    else:
        stat_txt = f"Showing {rng_txt}"
        range_line = p(stat_txt[:left_w].ljust(left_w), "muted")

    # Bottom 6 rows: NETWORK heading, 3 lanes, LIQ/DLQ, BROKER/FLIGHT
    net_head = p(("NETWORK " + (h * max(0, left_w - 8)))[:left_w], "info")
    lane_rows = []
    for lane in LANES:
        st = g.lane_state(lane)
        st_kind = "bad" if st == "DOWN" else "warn" if st in ("BUSY", "SLOW", "ISOLATED") else "info" if st == "BACKUP" else "good"
        ln_txt = f"{lane.value:<9} [{st:<8}]"
        lane_rows.append(p(ln_txt[:left_w].ljust(left_w), st_kind))
    liq_kind = "bad" if g.liquidity_status == "CRITICAL" else "warn" if g.liquidity_status == "STRAINED" else "good"
    liq_txt = f"LIQ {g.liquidity:>3}%  DLQ {len(g.dlq)}"
    liq_row = p(liq_txt[:left_w].ljust(left_w), liq_kind if len(g.dlq) == 0 else "warn")
    brk_kind = "bad" if g.broker_status == "CONGESTED" else "warn" if g.broker_status == "BACKLOG" else "muted"
    brk_txt = f"FLIGHT {g.in_transit}  BROKER {g.broker_status}"
    brk_row = p(brk_txt[:left_w].ljust(left_w), brk_kind)

    return [head_line] + q_lines + [range_line, net_head] + lane_rows + [liq_row, brk_row]


def payment_detail_screen(
    g,
    detail,
    paused,
    theme,
    color,
    scroll: DetailScrollState | None = None,
    history_offset: int = 0,
    history_anchor: tuple[int, int] | None = None,
    overflow_open: bool = False,
    overflow_offset: int = 0,
    rows: int = MIN_ROWS,
    cols: int = MIN_COLS,
    display_mode: str = "auto",
    unicode_ok: bool = False,
    read_only: bool = False,
):
    """Single-screen payment details renderer for Compact, Full, Extended, and Split layouts.

    Pure renderer: never mutates game state or scroll state. Returns (lines, state_dict).
    """
    p = lambda t, c: paint(t, c, theme, color)
    geom = resolve_detail_geometry(
        cols=cols,
        rows=rows,
        display_mode=display_mode,
        unicode_ok=unicode_ok,
        read_only=read_only,
    )
    usable_w = geom["usable_w"]
    rows_total = geom["rows"]
    layout = geom["layout"]
    ascii_only = not geom["unicode_borders"]
    h = "─" if geom["unicode_borders"] else "-"
    v = "│" if geom["unicode_borders"] else "|"
    cross = "┼" if geom["unicode_borders"] else "+"

    eff_scroll = scroll if scroll is not None else DetailScrollState(
        history_offset=int(history_offset),
        history_anchor=history_anchor,
        overflow_open=bool(overflow_open),
        overflow_offset=int(overflow_offset),
    )

    # Handle unavailable record safely with locked commands
    if detail is None:
        sep_dot = " - " if ascii_only else " · "
        unavail_msg = f"Record unavailable{sep_dot}Esc to queue"
        footer = _compose_controls_footer(g, None, paused, usable_w, read_only, layout, ascii_only, p)
        if layout == "split":
            pane_h = rows_total - 7
            left_w, right_w = geom["left_w"], geom["right_w"]
            top1 = _compose_split_metrics_row(g, usable_w, p)
            top2 = _compose_incident_line2(g, None, paused, usable_w, False, ascii_only, p)
            rule_split = p((h * left_w) + h + cross + h + (h * right_w), "muted")
            left_lines = _render_split_left_pane(g, None, left_w, pane_h, ascii_only, p)
            right_lines = [p(unavail_msg[:right_w].ljust(right_w), "bad")] + [" " * right_w for _ in range(pane_h - 1)]
            merged = [f"{l}{p(f' {v} ', 'muted')}{r}" for l, r in zip(left_lines, right_lines)]
            all_lines = [top1, top2, rule_split] + merged + [rule_split] + footer
        else:
            line1 = p(unavail_msg[:usable_w].ljust(usable_w), "bad")
            line2 = _compose_incident_line2(g, None, paused, usable_w, read_only, ascii_only, p)
            rule_full = p(h * usable_w, "muted")
            body_h = rows_total - 6
            body = [p("The opened payment record is no longer retained in this shift."[:usable_w].ljust(usable_w), "muted")]
            while len(body) < body_h:
                body.append(" " * usable_w)
            all_lines = [line1, line2, rule_full] + body[:body_h] + footer
        state_out = {
            "layout": layout,
            "history_offset": 0,
            "history_max_offset": 0,
            "history_anchor": None,
            "event_slots": geom["event_slots"],
            "has_overflow": False,
            "overflow_open": False,
            "overflow_offset": 0,
            "overflow_max_offset": 0,
        }
        return [clip_ansi(ln, usable_w) for ln in all_lines[:rows_total]], state_out

    body_lines, state_out = _render_table_body(g, detail, geom, eff_scroll, paused, read_only, p)
    footer = _compose_controls_footer(g, detail, paused, usable_w, read_only, layout, ascii_only, p)

    if layout == "compact":
        line1 = _compose_header_line1(g, detail, usable_w, include_queue=True, ascii_only=ascii_only, p=p)
        line2 = _compose_incident_line2(g, detail, paused, usable_w, read_only, ascii_only, p)
        all_lines = [line1, line2] + body_lines + footer
    elif layout in ("full", "extended"):
        line1 = _compose_header_line1(g, detail, usable_w, include_queue=True, ascii_only=ascii_only, p=p)
        line2 = _compose_incident_line2(g, detail, paused, usable_w, read_only, ascii_only, p)
        rule_full = p(h * usable_w, "muted")
        all_lines = [line1, line2, rule_full] + body_lines + footer
    else:
        # Split layout (140x40+, live details only)
        pane_h = rows_total - 7
        left_w, right_w = geom["left_w"], geom["right_w"]
        top1 = _compose_split_metrics_row(g, usable_w, p)
        top2 = _compose_incident_line2(g, detail, paused, usable_w, False, ascii_only, p)
        rule_split = p((h * left_w) + h + cross + h + (h * right_w), "muted")
        left_lines = _render_split_left_pane(g, detail, left_w, pane_h, ascii_only, p)
        right_lines = body_lines[:pane_h]
        while len(right_lines) < pane_h:
            right_lines.append(" " * right_w)
        merged = [f"{l}{p(f' {v} ', 'muted')}{r}" for l, r in zip(left_lines, right_lines)]
        all_lines = [top1, top2, rule_split] + merged + [rule_split] + footer

    return [clip_ansi(ln, usable_w) for ln in all_lines[:rows_total]], state_out


def _compose_split_metrics_row(g, width: int, p) -> str:
    """Row 1 of Split layout: shift clock, score, combo, integrity, queue, credits."""
    if g.remaining is None:
        clock = "SHIFT " + _clock(g.tick // TICKS)
        clock_kind = "info"
    else:
        seconds = (g.remaining + TICKS - 1) // TICKS
        clock = "SHIFT " + _clock(seconds)
        clock_kind = "bad" if seconds <= 10 else "info"
    health = "PRACTICE" if g.mode == "sandbox" else f"{g.health}/{g.max_health}"
    combo_kind = "reward" if g.combo >= 10 else "info"
    row = (
        p(clock, clock_kind)
        + "   " + p(f"SCORE {g.score:06d}", "info")
        + "   " + p(f"COMBO x{g.combo}", combo_kind)
        + "   " + p(f"INTEGRITY {health}", "good" if g.health > 2 else "bad")
        + "   " + p(f"QUEUE {len(g.queue)}/{g.queue_limit}", "text")
        + "   " + p(f"CREDITS {g.budget}", "text")
        + "   " + p(f"ACC {g.accuracy:5.1f}%", "muted")
    )
    row = clip_ansi(row, width)
    return row + (" " * max(0, width - cell_width(row)))


def _flow(g, lane, p, width=15):
    cells = ["."] * width
    for f in g.flights:
        if f.lane == lane:
            pos = min(width - 1, max(0, int((width - 1) * (g.tick - f.start) / max(1, f.due - f.start))))
            cells[pos] = "*" if cells[pos] == "." else "+"
    status = g.lane_state(lane)
    c = "bad" if status == "DOWN" else "warn" if status in ("BUSY", "SLOW", "ISOLATED") else "info" if status == "BACKUP" else "good"
    return " ".join((
        p(" [HUB]", "muted"),
        p("".join(cells), "info"),
        p(f"> {lane.value:<8} [{status:<8}]", c),
    ))


def _clock(seconds):
    minutes, seconds = divmod(seconds, 60)
    return f"{minutes:02d}:{seconds:02d}"


def _incident_summary(g, paused, width):
    incidents = g.active_incidents()
    if not incidents:
        return ("PAUSED - press P to resume", "warn") if paused else ("INFRASTRUCTURE: NORMAL", "good")
    parts = [inc["short_label"] for inc in incidents]
    timed = [f"{part} {inc['remaining_seconds']}s" for part, inc in zip(parts, incidents)]
    brief = {
        "gateway": "Gateway", "database": "DB", "timeout": "API",
        "surge": "Surge", "lag": "Broker", "liquidity": "Liquidity",
        "audit": "Audit", "reconcile": "Ledger",
    }
    heading = ("PAUSED | " if paused else "") + ("BOSS WAVE: " if g.boss_active else "")
    candidates = (
        heading + " | ".join(timed),
        heading + " | ".join(parts),
        " | ".join(parts),
        "/".join(parts),
        "/".join(brief[inc["event"]] for inc in incidents),
    )
    summary = next((line for line in candidates if len(line) <= width), candidates[-1])
    unmitigated = any(inc["unmitigated_outage"] for inc in incidents)
    guidance = " | C before retry" if any(inc["event"] in ("timeout", "reconcile") for inc in incidents) else ""
    if len(summary) + len(guidance) <= width:
        summary += guidance
    return summary, "bad" if unmitigated else "warn"


def _recovery_control(option, compact=False):
    key, label, cost, status = (option[field] for field in ("key", "label", "cost", "status"))
    price = f"{cost} CR" if cost else "Free"
    if compact:
        label = "Liq" if key == "V" else label
        price = f"{cost}CR" if cost else "Free"
        status = {"queue full": "full", "SLA held": "held", "low CR": f"{price} low"}.get(status, status)
    elif status == "low CR":
        status = f"{price} (low CR)"
    if not status:
        status = price
    return f"[{key}] {label} {status}"


def _game_controls(g, paused, demo, p):
    """Two side-by-side vertical lists, with all actions visible at 78x25."""
    recovery = g.recovery_options()
    gameplay = [
        "[1] Instant",
        "[2] Standard",
        "[3] Review",
        "[4] Reject",
        POLICY_STRIP_COMPACT,
        "[UP/DOWN] or [W/S] Select",
        _recovery_control(recovery["breaker"]),
        _recovery_control(recovery["dlq"]) + "  " + _recovery_control(recovery["rebalance"], compact=True),
    ]
    menu_col = [
        "[C] Check / Reconcile first",
        "[R] Retry confirmed unsettled",
        _recovery_control(recovery["failover"]),
        "[U] Infrastructure shop",
        "[A] Audit / incidents" if g.active_incidents() else "[A] Audit log",
        "[P] Resume" if paused else "[P] Pause",
        "[?] Help",
        "[Q] End shift / results",
    ]
    width = 37
    lines = [p(f" {'GAMEPLAY (AUTO)' if demo else 'GAMEPLAY':<{width}} MENU", "info")]
    for i, (action, tool) in enumerate(zip(gameplay, menu_col)):
        lines.append(
            p(f" {action:<{width}}", "muted" if demo and i < 6 else "text")
            + p(" " + tool, "muted" if demo and i < 4 else "text")
        )
    return lines


def _format_compact_row(g, tx, is_selected, p):
    dl = g.payment_deadline(tx, cells=6)
    marker = p(" >  ", "sel_mark") if is_selected else "    "
    ref_str = p(f"{tx.reference:<6}", "sel_ref") if is_selected else p(f"{tx.reference:<6}", "text")
    src_amt = f"  {tx.source:<3} {tx.cents/100:>10,.2f}  "
    pri_text = f"{'URGENT' if tx.urgent else 'REGULAR':<7}"
    pri_str = p(pri_text, "info" if tx.urgent else "muted")
    risk_str = p(f"{'YES' if tx.risk else '-':<3}", "warn" if tx.risk else "muted")
    dup_str = p(f"{'YES' if tx.duplicate else '-':<3}", "bad" if tx.duplicate else "muted")
    st_kind = "warn" if tx.state in ("UNKNOWN", "MISMATCH") else "info" if tx.state in ("CHECK", "RECONCILE") else "good" if tx.state == "RETRY" else "text"
    st_str = p(f"{tx.state:<9}", st_kind)
    sec = dl["remaining_seconds"]
    if dl["held"]:
        sla_str = p(f"HELD {sec:>2}s", "warn")
    elif dl["urgency"] == "bad":
        sla_str = p(f"! {sec:>2}s", "bad")
    elif dl["urgency"] == "warn":
        sla_str = p(f"  {sec:>2}s", "warn")
    else:
        sla_str = p(f"  {sec:>2}s", "text")
    return f"{marker}{ref_str}{src_amt}{pri_str} {risk_str} {dup_str} {st_str} {sla_str}"


def _format_enhanced_row(g, tx, is_selected, p, inner_w):
    dl = g.payment_deadline(tx, cells=6)
    marker = p(">", "sel_mark") if is_selected else " "
    ref_str = p(f"{tx.reference:<6}", "sel_ref") if is_selected else p(f"{tx.reference:<6}", "text")
    src_str = f"{tx.source:<3}"
    amt_str = f"{tx.cents/100:>10,.2f}"

    flag_parts = _format_flags(tx)
    flag_plain = " ".join(lbl for lbl, _ in flag_parts)
    flag_colored = " ".join(p(lbl, kind) for lbl, kind in flag_parts)
    flag_pad = max(0, 19 - len(flag_plain))

    st_kind = "warn" if tx.state in ("UNKNOWN", "MISMATCH") else "info" if tx.state in ("CHECK", "RECONCILE") else "good" if tx.state == "RETRY" else "text"
    st_str = p(f"{tx.state:<9}", st_kind)

    bar_txt = _deadline_bar(dl["filled_cells"], 6)
    sec = dl["remaining_seconds"]
    if dl["held"]:
        dl_str = p(f"{bar_txt} HELD {sec:>2}s", "warn")
    elif dl["urgency"] == "bad":
        dl_str = p(f"{bar_txt} ! {sec:>2}s", "bad")
    elif dl["urgency"] == "warn":
        dl_str = p(f"{bar_txt}   {sec:>2}s", "warn")
    else:
        dl_str = p(f"{bar_txt}   {sec:>2}s", "good")

    body = f" {marker} {ref_str} {src_str} {amt_str}  {flag_colored}{' ' * flag_pad} {st_str} {dl_str}"
    body = clip_ansi(body, inner_w)
    pad = max(0, inner_w - cell_width(body))
    return body + (" " * pad)


def _enhanced_game_screen(g, paused, theme, color, demo, rows, cols, unicode_borders):
    p = lambda t, c: paint(t, c, theme, color)
    if unicode_borders:
        h, v, tl, tr, bl, br, ml, mr, sep = "─", "│", "┌", "┐", "└", "┘", "├", "┤", "·"
        policy_txt = POLICY_STRIP
    else:
        h, v, tl, tr, bl, br, ml, mr, sep = "-", "|", "+", "+", "+", "+", "+", "+", "|"
        policy_txt = POLICY_STRIP_ASCII

    box_w = max(ENHANCED_MIN_COLS - 1, cols - 1)
    inner_w = box_w - 2

    def frame_line(content):
        clipped = clip_ansi(content, inner_w)
        pad = max(0, inner_w - cell_width(clipped))
        return p(v, "muted") + clipped + (" " * pad) + p(v, "muted")

    def divider(title=""):
        if not title:
            return p(ml + h * inner_w + mr, "muted")
        label = f" {title} "
        rem = max(0, inner_w - len(label) - 1)
        return p(ml + h, "muted") + p(label, "info") + p(h * rem + mr, "muted")

    if g.remaining is None:
        clock = "ELAPSED " + _clock(g.tick // TICKS)
        clock_kind = "info"
    else:
        seconds = (g.remaining + TICKS - 1) // TICKS
        clock = "TIME LEFT " + _clock(seconds)
        clock_kind = "bad" if seconds <= 10 else "info"

    # Lines 1-4: Title/clock and metrics
    left_title = f" PAYMENT RUSH {sep} {NAMES[g.mode].upper()} {sep} STAGE {g.level}/8" + (" [DEMO] " if demo else " ")
    right_clock = f" {clock} "
    fill_top = max(1, inner_w - len(left_title) - len(right_clock) - 1)
    top_border = (
        p(tl + h, "muted")
        + p(left_title, "accent")
        + p(h * fill_top, "muted")
        + p(right_clock, clock_kind)
        + p(tr, "muted")
    )

    health = "PRACTICE" if g.mode == "sandbox" else "[" + bar(g.health, g.max_health, g.max_health) + "]"
    combo_kind = "reward" if g.combo >= 10 else "info"
    metrics_1 = (
        p(f" SCORE {g.score:06d}", "info")
        + "   " + p(f"COMBO x{g.combo:<3}", combo_kind)
        + "   " + p(f"ACCURACY {g.accuracy:5.1f}%", "text")
        + "   " + p(f"INTEGRITY {health}", "good" if g.health > 2 else "bad")
        + "   " + p(f"AVAIL {g.availability:5.1f}%", "text")
    )
    metrics_2 = (
        f" CREDITS {g.budget:>5}   QUEUE {len(g.queue):>2}/{g.queue_limit:<2}   IN FLIGHT {g.in_transit:<2}"
        f"   AVG {g.avg_latency:4.1f}s   BROKER {g.broker_status} {g.broker_utilization}%   LIQ {g.liquidity:>3}%   DLQ {len(g.dlq)}"
    )

    lines = [
        top_border,                                         # 1
        frame_line(metrics_1),                              # 2
        frame_line(metrics_2),                              # 3
        divider("NETWORK"),                                 # 4
    ]

    # Lines 5-9: Network and lanes
    lines.append(frame_line(" Sources: MOB / WEB / ATM / API -> PAYMENT HUB   Lanes: INSTANT / STANDARD / REVIEW"))  # 5
    flow_w = 26 if box_w >= 115 else 20
    for lane in LANES:
        lines.append(frame_line(_flow(g, lane, p, width=flow_w)))  # 6, 7, 8
    lines.append(divider("INCOMING PAYMENTS"))              # 9

    # Lines 10-11: Queue headings + selected-item hint
    sel = g.selected
    is_ops = getattr(g, "ruleset", "standard") == "operations"
    if is_ops:
        if sel is not None:
            sel_meta = f" Selected: {format_payment_id(sel.id)} {sep} {sel.source} {sep} {sel.cents/100:,.2f} CR {sep} Press ENTER to open details"
        else:
            sel_meta = " Waiting for payments"
        lines.append(frame_line(p(sel_meta, "info")))           # 10
        lines.append(frame_line("   ID          SRC     AMOUNT(CR)  ATTENTION              DEADLINE"))  # 11
    else:
        hint, perm = selected_hint(sel)
        if sel is not None:
            sel_meta = f" Selected: #{sel.reference} {sep} {sel.source} {sep} {sel.cents/100:,.2f} CR {sep} {hint} ({perm}) {sep} ENTER Details"
        else:
            sel_meta = f" {hint}"
        lines.append(frame_line(p(sel_meta, "info")))           # 10
        lines.append(frame_line("   REF    SRC  AMOUNT(CR)  FLAGS                STATE     DEADLINE"))  # 11

    # Lines 12-17 (+ extra rows at >= 120x35 or >30 height)
    extra_rows = max(0, rows - ENHANCED_MIN_ROWS)
    max_queue_rows = 10 if (cols >= WIDE_MIN_COLS and rows >= WIDE_MIN_ROWS) else 10
    queue_rows = min(max_queue_rows, 6 + extra_rows)
    extra_feedback = max(0, extra_rows - (queue_rows - 6)) if (cols >= WIDE_MIN_COLS and rows >= WIDE_MIN_ROWS) else 0
    extra_feedback = min(extra_feedback, 4)

    start = max(0, min(g.selection - queue_rows // 2, max(0, len(g.queue) - queue_rows)))
    for i in range(start, start + queue_rows):
        if i >= len(g.queue):
            empty_msg = "   Waiting for payments" if i == 0 else ""
            lines.append(frame_line(p(empty_msg, "muted")))
            continue
        if is_ops:
            lines.append(frame_line(_format_ops_enhanced_row(g, g.queue[i], i == g.selection, p, inner_w)))
        else:
            lines.append(frame_line(_format_enhanced_row(g, g.queue[i], i == g.selection, p, inner_w)))

    # Range line (18)
    rng_start = start + 1 if g.queue else 0
    rng_end = min(start + queue_rows, len(g.queue))
    lines.append(frame_line(
        f" Showing {rng_start}-{rng_end} of {len(g.queue)}   "
        f"Approved {g.approved} | Review {g.reviewed} | Reject {g.rejected}"
    ))

    # Incident line (19)
    inc_txt, inc_kind = _incident_summary(g, paused, inner_w - 1)
    lines.append(frame_line(p(" " + inc_txt, inc_kind)))

    # Confirmed feedback line (20) + optional extra feedback lines on >= 120x35
    lines.append(frame_line(p(" Last: " + g.message, g.message_type)))
    for k in range(extra_feedback):
        if k < len(g.log):
            t_log, l_kind, l_msg = g.log[k]
            lines.append(frame_line(p(f" Log {t_log/10:5.1f}s {l_kind.upper():<4} {l_msg}", l_kind)))
        else:
            lines.append(frame_line(""))

    # Policy line (21)
    lines.append(frame_line(p(" Policy: " + policy_txt, "info")))

    # Controls (Lines 22-30 = 9 lines: divider + 7 control rows + bottom border)
    lines.append(divider("CONTROLS (AUTO)" if demo else "CONTROLS"))  # 22
    col1 = [
        "[1] Instant",
        "[2] Standard",
        "[3] Review",
        "[4] Reject",
        "[UP/DOWN] or [W/S] Select",
        "[C] Check / Reconcile",
        "[R] Retry confirmed unsettled",
    ]
    recovery = g.recovery_options()
    col2 = [
        *(_recovery_control(option) for option in recovery.values()),
        "[U] Infrastructure shop",
        "[A] Audit / incidents" if g.active_incidents() else "[A] Audit log & KPIs",
        "[P] Resume" if paused else "[P] Pause",
    ]
    col3 = [
        "[?] Operations guide",
        "[Q] End shift / results",
        "",
        "",
        "",
        "",
        "",
    ]
    w1, w2 = 34, 32
    for i in range(7):
        row = (
            p(f" {col1[i]:<{w1}}", "muted" if demo and i < 5 else "text")
            + p(f" {col2[i]:<{w2}}", "muted" if demo and i < 5 else "text")
            + p(f" {col3[i]}", "text")
        )
        lines.append(frame_line(row))
    lines.append(p(bl + h * inner_w + br, "muted"))  # 30

    return [clip_ansi(ln, cols - 1) for ln in lines[:rows]]


def game_screen(g, paused, theme, color, demo=False, rows=MIN_ROWS, cols=MIN_COLS, display_mode="auto", unicode_ok=False):
    enhanced, unicode_borders = resolve_layout(cols, rows, display_mode, unicode_ok)
    if enhanced:
        return _enhanced_game_screen(g, paused, theme, color, demo, rows, cols, unicode_borders)

    p = lambda t, c: paint(t, c, theme, color)
    if g.remaining is None:
        clock = "ELAPSED " + _clock(g.tick // TICKS)
        clock_kind = "info"
    else:
        seconds = (g.remaining + TICKS - 1) // TICKS
        clock = "TIME LEFT " + _clock(seconds)
        clock_kind = "warn" if seconds <= 10 else "info"
    health = "PRACTICE" if g.mode == "sandbox" else "[" + bar(g.health, g.max_health, g.max_health) + "]"
    queue_rows = min(6, max(3, rows - 22))
    combo_kind = "reward" if g.combo >= 10 else "info"

    lines = [
        p(f" PAYMENT RUSH   {NAMES[g.mode].upper():<20} STAGE {g.level}/8", "accent")
        + "   " + p(clock, clock_kind) + (" DEMO" if demo else ""),
    ]
    if rows >= 29:
        lines.append("-" * 76)
    lines += [
        p(f" SCORE {g.score:06d}  ", "info")
        + p(f"COMBO x{g.combo:<3}", combo_kind)
        + p(f"  ACCURACY {g.accuracy:5.1f}%", "info")
        + "    " + p(f"INTEGRITY {health}", "good" if g.health > 2 else "bad"),
        f" CREDITS {g.budget:>5}  QUEUE {len(g.queue):>2}/{g.queue_limit:<2}  FLIGHT {g.in_transit:<2}  AVG {g.avg_latency:4.1f}s  LIQ {g.liquidity:>3}%  DLQ {len(g.dlq)}",
        p(" NETWORK", "info") + "    MOBILE / WEB / ATM / API -> PAYMENT HUB",
        *[_flow(g, lane, p) for lane in LANES],
    ]
    if rows >= 30:
        lines.append("-" * 76)
    is_ops = getattr(g, "ruleset", "standard") == "operations"
    if is_ops:
        hint_tail = " / Press ENTER to open payment details" if g.selected is not None else " / Waiting for payments"
        lines += [
            p(" INCOMING PAYMENTS", "info") + clip_ansi(hint_tail, 56),
            "    ID          SRC     AMOUNT(CR)  ATTENTION        SLA",
        ]
    else:
        hint, perm = selected_hint(g.selected)
        hint_tail = f" / {hint} ({perm})" if g.selected is not None else f" / {hint}"
        lines += [
            p(" INCOMING PAYMENTS", "info") + clip_ansi(hint_tail, 56),
            "    REF     SRC  AMOUNT(CR)  PRIORITY RSK RPT STATE      SLA",
        ]
    start = max(0, min(g.selection - queue_rows // 2, max(0, len(g.queue) - queue_rows)))
    for i in range(start, start + queue_rows):
        if i >= len(g.queue):
            lines.append("    Waiting for payments" if i == 0 else "")
            continue
        if is_ops:
            lines.append(_format_ops_compact_row(g, g.queue[i], i == g.selection, p))
        else:
            lines.append(_format_compact_row(g, g.queue[i], i == g.selection, p))
    lines.append(
        f" Showing {start+1 if g.queue else 0}-{min(start+queue_rows, len(g.queue))} of {len(g.queue)}"
        f"   Approved {g.approved} | Review {g.reviewed} | Reject {g.rejected}"
    )
    inc_txt, inc_kind = _incident_summary(g, paused, min(75, cols - 2))
    lines.append(p(" " + inc_txt[:75], inc_kind))
    lines.append(p(" " + g.message[:75], g.message_type))
    lines += ["-" * 76] + _game_controls(g, paused, demo, p)
    return [clip_ansi(ln, cols - 1) for ln in lines[:rows]]


def upgrades(g, theme, color):
    p = lambda t, c: paint(t, c, theme, color)
    lines = [
        p(" INFRASTRUCTURE SHOP / SIMULATION PAUSED", "accent"),
        "-" * 76,
        f" Available credits: {g.budget:,}",
        " Choose a number to purchase an upgrade.",
        "",
    ]
    for i, (name, base, desc) in enumerate(UPGRADES):
        max_tier = 1 if i == 2 else 2
        tier = g.upgrades[i]
        price = "MAX" if tier == max_tier else f"{base * (tier + 1)} CR"
        lines += [
            p(f" {i+1} {name:<16} Tier {tier}/{max_tier}       {price}", "good" if tier == max_tier else "text"),
            f"     {desc}",
            "",
        ]
    lines += [p(" " + g.message[:74], g.message_type), " [ENTER / U / Q] Return to shift"]
    return lines


def audit(g, theme, color, tab="log", payments=None, selection=0, rows=MIN_ROWS, cols=MIN_COLS):
    p = lambda t, c: paint(t, c, theme, color)
    rep = g.shift_report()
    summary = f" GRADE {rep['grade']} | AVAIL {g.availability:5.1f}% | BROKER {g.broker_status} | LIQ {g.liquidity}% | DLQ {len(g.dlq)}"
    tab_bar = (
        p(" [Audit Log]", "accent") + "   Payments   "
        if tab != "payments"
        else "  Audit Log   " + p("[Payments]", "accent") + "  "
    ) + p("([TAB] or [LEFT/RIGHT] switch)", "muted")
    if tab == "payments":
        items = payments or []
        max_rows = max(8, rows - 9)
        sel = max(0, min(selection, max(0, len(items) - 1)))
        start = max(0, min(sel - max_rows // 2, max(0, len(items) - max_rows)))
        body = ["    ID          SRC     AMOUNT(CR)  STATUS                   TIME"]
        if not items:
            body.append("    No payments recorded in this shift yet.")
        else:
            for idx in range(start, min(len(items), start + max_rows)):
                it = items[idx]
                mark = p(" > ", "sel_mark") if idx == sel else "   "
                pid = p(f"{it['display_id']:<10}", "sel_ref") if idx == sel else f"{it['display_id']:<10}"
                st = it["status"][:23]
                body.append(f"{mark} {pid}  {it['source']:<3} {it['cents']/100:>10,.2f} CR  {st:<23} {it['last_activity_time']}")
        lines = [
            p(" AUDIT / PAYMENTS (READ-ONLY) / SIMULATION PAUSED", "accent"),
            tab_bar,
            "-" * 76,
            p(summary[:75], "info"),
            *body,
            "",
            " [UP/DOWN] Select  [ENTER] Inspect  [TAB] Audit Log  [ESC/A] Return",
        ]
        return [clip_ansi(ln, cols - 1) for ln in lines[:rows]]

    lines = [
        p(" AUDIT LOG & LIVE KPIs / SIMULATION PAUSED", "accent"),
        tab_bar,
        "-" * 76,
        p(summary[:75], "info"),
    ]
    incidents = g.active_incidents()
    recovery = [option for option in g.recovery_options().values() if option["show"]]
    if incidents:
        lines.append(p(" ACTIVE INCIDENTS", "accent"))
        if g.ruleset == "operations" and any(inc["event"] in ("timeout", "reconcile") for inc in incidents):
            lines.append(" Open the payment before using C to check or reconcile.")
        for inc in incidents:
            kind = "bad" if inc["unmitigated_outage"] else "warn"
            impact = f"{inc['label']} ({inc['remaining_seconds']}s) - {inc['message']}"
            lines.extend(p(" " + line, kind) for line in wrap(impact, cols - 2, subsequent_indent="  "))
    if recovery:
        lines.append(p(" RECOVERY ON RETURN TO SHIFT", "accent"))
        for option in recovery:
            action = f"{_recovery_control(option)} - {option['reason']}"
            lines.extend(p(" " + line, "text") for line in wrap(action, cols - 2, subsequent_indent="  "))
    footer = [
        "",
        " [TAB] Payments tab    [ENTER / A / Q] Return to shift",
    ]
    log_rows = max(0, min(14, rows - len(lines) - len(footer)))
    lines.extend(p(f" {t/10:6.1f}s {kind.upper():<5} {msg[:60]}", kind) for t, kind, msg in g.log[:log_rows])
    return [clip_ansi(ln, cols - 1) for ln in lines + footer]


def achievements(profile, theme, color):
    p = lambda t, c: paint(t, c, theme, color)
    prog = achievement_progress(profile)
    active_count = len(profile.get("achievements", []))
    lines = [
        p(f" ACHIEVEMENTS ({active_count}/{len(ACHIEVEMENTS)}) / LOCAL PROFILE", "accent"),
        "-" * 76,
    ]
    for k, (title, desc) in ACHIEVEMENTS.items():
        done = k in profile["achievements"]
        pr = prog.get(k)
        pr_txt = f" ({pr['current']}/{pr['target']})" if pr else ""
        avail_desc = max(10, 49 - len(pr_txt))
        lines.append(
            p(
                f" {'[X]' if done else '[ ]'} {title:<18} {desc[:avail_desc]}{pr_txt}",
                "accent" if done else "muted",
            )
        )
    legacy_ids = [k for k in profile.get("legacy_achievements", []) if k in LEGACY_ACHIEVEMENTS]
    if legacy_ids:
        lines += [
            "-" * 76,
            p(" LEGACY ACHIEVEMENTS (retired modes)", "info"),
        ]
        for k in legacy_ids:
            title, desc = LEGACY_ACHIEVEMENTS[k]
            lines.append(p(f" [X] {title:<18} {desc[:49]}", "good"))
    lines += [
        "",
        f" Runs: {profile['stats']['runs']}   Correct routes: {profile['stats']['correct']}",
        " [ENTER] Return to menu",
    ]
    return [clip_ansi(ln, MIN_COLS - 1) for ln in lines[:MIN_ROWS]]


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


class RecordsScreen(list):
    """Records lines with the history for native terminal paging."""

    def __init__(self, lines, history, theme, color):
        super().__init__(lines)
        self.history = history
        self.theme = theme
        self.color = color


def records(profile, theme, color):
    p = lambda t, c: paint(t, c, theme, color)
    active_keys = sorted(
        (k for k in profile["best"] if not is_legacy_record_key(k)),
        key=lambda k: profile["best"][k],
        reverse=True,
    )
    legacy_keys = sorted(
        (k for k in profile["best"] if is_legacy_record_key(k)),
        key=lambda k: profile["best"][k],
        reverse=True,
    )
    max_active = 10 if legacy_keys else 15
    rows = [(k.replace(":", " / ").upper(), f"{profile['best'][k]:,}") for k in active_keys[:max_active]]
    if not rows:
        rows = [("No records yet.", "-")]
    lines = [
        p(" PERSONAL RECORDS / LOCAL ONLY", "accent"),
        *_table(("MODE / DIFFICULTY / MISSION", "BEST SCORE"), rows, (49, 18), p, right=(1,)),
    ]
    if legacy_keys:
        max_leg = max(1, MIN_ROWS - len(lines) - 5)
        lines.append(p(" LEGACY (read-only)", "info"))
        for k in legacy_keys[:max_leg]:
            lbl = k.replace(":", " / ").upper()
            lines.append(f"   {lbl:<49} {profile['best'][k]:>18,}")
    lines += [
        "",
        f" Career cleared: {len(profile['career_completed'])}/8   Missions unlocked: {min(8, profile['career_unlocked'])}",
        " [P] Personal performance   [ENTER] Return to menu",
    ]
    return RecordsScreen(
        [clip_ansi(ln, MIN_COLS - 1) for ln in lines[:MIN_ROWS]],
        profile["history"], theme, color,
    )


PERFORMANCE_PAGE_SIZE = 15


def _performance_rows(summary):
    rows = []
    for group in summary["groups"]:
        label = group["label"]
        combo = "-" if group["best_combo"] is None else str(group["best_combo"])
        change = group["score_change"] or "-"
        counts = group.get("metric_samples")
        if counts and len(rows) % PERFORMANCE_PAGE_SIZE == PERFORMANCE_PAGE_SIZE - 1:
            rows.append("")
        rows.append(
            f" {label:<33} {group['samples']:>2} {group['accuracy'] or '-':>6}"
            f" {group['availability'] or '-':>6} {combo if len(combo) <= 6 else '*':>6}"
            f" {group['best_grade'] or '-':>3} {change if len(change) <= 14 else '*':>14}"
        )
        if counts:
            rows.append(
                f"   Known values: Acc {counts['accuracy']}  Avail {counts['availability']}"
                f"  Combo {counts['best_combo']}  Grade {counts['grade']}  Score {counts['score']}"
            )
        for metric, value, width in (("Combo", combo, 6), ("Score chg", change, 14)):
            if len(value) > width:
                prefix = f" * {label} {metric}: "
                chunk_size = MIN_COLS - 1 - len(prefix)
                rows.extend(prefix + value[i:i + chunk_size] for i in range(0, len(value), chunk_size))
    return rows


def _performance_last_page(rows):
    return max(0, (len(rows) - 1) // PERFORMANCE_PAGE_SIZE)


def performance_last_page(summary):
    return _performance_last_page(_performance_rows(summary))


def performance_lines(summary, page, theme, color):
    rows = _performance_rows(summary)
    last_page = _performance_last_page(rows)
    start = min(page, last_page) * PERFORMANCE_PAGE_SIZE
    lines = [
        paint(" PERSONAL PERFORMANCE / LOCAL ONLY", "accent", theme, color),
        f" {summary['history_note']}",
    ]
    if rows:
        lines.extend(f" {note}" for note in METRIC_NOTES)
        lines.append(" Mode / Ruleset / Difficulty       N     Acc  Avail  Combo Gr.      Score chg")
        lines.extend(rows[start:start + PERFORMANCE_PAGE_SIZE])
    else:
        lines.append(" No Arcade or Career shifts in retained history.")
    if last_page:
        lines.append(f" Page {start // PERFORMANCE_PAGE_SIZE + 1}/{last_page + 1}   [UP/DOWN] Change page")
    lines.append(" [P] Personal records   [ENTER] Return to menu")
    return lines


def demo_screen(
    demo_session,
    theme,
    color,
    rows=MIN_ROWS,
    cols=MIN_COLS,
    display_mode="auto",
    unicode_ok=False,
):
    """Render Watch Demo showcase cleanly at 78x25, 100x30, and 120x35 (color or no-color ASCII)."""
    p = lambda t, c: paint(t, c, theme, color)
    w = max(MIN_COLS, int(cols)) - 1
    h_rows = max(MIN_ROWS, int(rows))
    sep = "-" * w
    elapsed_s = demo_session.elapsed_ticks // TICKS
    total_s = demo_session.duration_ticks // TICKS
    state_tag = {
        "playing": "",
        "paused": " | PAUSED",
        "complete": " | COMPLETE",
        "error": " | INTERRUPTED",
    }.get(demo_session.state, "")
    header = p(
        f" DEMO {_clock(elapsed_s)} / {_clock(total_s)} | NOT SAVED{state_tag}"
        + (f" | {demo_session.chapter_title}" if w >= 92 else ""),
        "accent" if demo_session.state != "error" else "bad",
    )

    if demo_session.state == "complete":
        footer_txt = " [Enter] Play Arcade  [2] Start Career  [R] Watch Again  [Esc/Q] Menu"
    elif demo_session.state == "error":
        footer_txt = " [R] Restart  [Esc/Q] Main Menu"
    else:
        pause_lbl = "[P] Resume" if demo_session.state == "paused" else "[P] Pause"
        footer_txt = f" {pause_lbl}  [R] Restart  [Enter] Play Arcade  [Esc/Q] Menu"
    footer = p(footer_txt, "accent")

    # Reserve 2 caption lines + 1 action/target line always
    act_parts = []
    if demo_session.action:
        sc = f"[{demo_session.shortcut}] " if demo_session.shortcut else ""
        act_parts.append(f"AUTO {sc}{demo_session.action}")
    elif demo_session.state == "paused":
        act_parts.append("PAUSED (Press P or Space to resume)")
    elif demo_session.state == "complete":
        act_parts.append("DEMO COMPLETE")
    elif demo_session.state == "error":
        act_parts.append("DEMO INTERRUPTED")
    else:
        act_parts.append(f"CHAPTER: {demo_session.chapter_title}")

    tgt = demo_session.target
    if tgt:
        t_type = tgt.get("type", "")
        t_id = tgt.get("id", "")
        if t_type == "payment":
            act_parts.append(f"Target #{t_id}")
        elif t_type == "lane":
            act_parts.append(f"Lane {t_id}")
        elif t_type == "control":
            act_parts.append(f"Control {t_id}")
        elif t_type == "upgrade":
            idx = int(t_id) if str(t_id).isdigit() else 0
            act_parts.append(f"Upgrade {UPGRADES[idx][0] if 0 <= idx < len(UPGRADES) else t_id}")
        elif t_type == "metric":
            act_parts.append(f"Metric {str(t_id).upper()}")
        elif t_type == "audit":
            act_parts.append("Audit Log")

    action_line = p(" " + " | ".join(act_parts), "warn" if demo_session.state == "paused" else "info")
    cap_wrapped = wrap(demo_session.caption or "", max(20, w - 2)) or [""]
    cap_lines = [p(" " + cap_wrapped[0], "text")]
    cap_lines.append(p(" " + (cap_wrapped[1] if len(cap_wrapped) > 1 else ""), "text"))

    # Body height = total rows - (header(1) + sep(1) + sep(1) + action(1) + captions(2) + sep(1) + footer(1)) = h_rows - 8
    body_h = max(6, h_rows - 8)
    body: list[str] = []
    g = demo_session.active_game

    if demo_session.state == "error":
        body = [
            "",
            p("  DEMO INTERRUPTED", "bad"),
            f"  {demo_session.error_message or 'Demo interrupted. Restart or return to the menu.'}",
            "",
            "  Press R to restart from 00:00 or Esc/Q to return to the menu.",
        ]
    elif demo_session.panel == "report" or demo_session.state == "complete":
        rep_wrap = demo_session.report or demo_session._build_sample_report()
        rep = rep_wrap["report"]
        hl = tgt.get("id") if (tgt and tgt.get("type") == "metric") else None
        lbl_hdr = "Demo results - Not saved"
        body.append(p(f" {rep_wrap['title']} | {lbl_hdr}", "good"))
        grade_txt = f"GRADE: {rep['grade']}"
        acc_txt = f"ACCURACY: {rep_wrap['accuracy']:.1f}%"
        avail_txt = f"AVAILABILITY: {rep_wrap['availability']:.1f}%"
        summary_line = (
            " "
            + p(f"[{grade_txt}]" if hl == "grade" else grade_txt, "accent" if hl == "grade" else "good")
            + "   "
            + p(f"[{acc_txt}]" if hl == "accuracy" else acc_txt, "accent" if hl == "accuracy" else "info")
            + "   "
            + p(f"[{avail_txt}]" if hl == "availability" else avail_txt, "accent" if hl == "availability" else "info")
        )
        body.append(summary_line)
        body.append(f" Score: {rep_wrap['score']:,}   Best combo: x{rep_wrap['best_combo']}   Incidents resolved: {rep_wrap['incidents_resolved']}")
        body.append(sep)
        for m1, v1, m2, v2 in rep_wrap["table_rows"][:max(4, body_h - 6)]:
            body.append(f" {m1:<19} {str(v1):>12}   |   {m2:<19} {str(v2):>12}")
        for obj in rep["objectives"]:
            if len(body) < body_h:
                mark = "PASS" if obj["met"] else "MISS"
                body.append(p(f" [{mark}] {obj['label']}: {obj['actual']} ({obj['target']})", "good" if obj["met"] else "warn"))
    elif demo_session.panel == "shop":
        body.append(p(f" INFRASTRUCTURE SHOP (GAME PAUSED)   CREDITS: {g.budget:,} CR", "info"))
        body.append(f" Queue capacity: {g.queue_limit} slots   Processor tier: {g.upgrades[0]}/2")
        body.append("")
        hl_idx = int(tgt["id"]) if (tgt and tgt.get("type") == "upgrade" and str(tgt.get("id")).isdigit()) else -1
        for i, (name, base, desc) in enumerate(UPGRADES):
            max_t = 1 if i == 2 else 2
            tier = g.upgrades[i]
            price = "MAX" if tier == max_t else f"{base * (tier + 1)} CR"
            mark = ">" if i == hl_idx else " "
            line = f" {mark} [{i+1}] {name:<15} Tier {tier}/{max_t}   {price:<8}  {desc}"
            body.append(p(line, "accent" if i == hl_idx else ("good" if tier > 0 else "text")))
        body.append("")
        body.append(p(f" Last: {g.message}", g.message_type))
    elif demo_session.panel == "audit":
        rep = g.shift_report()
        body.append(p(f" AUDIT LOG (GAME PAUSED) | AVAIL {g.availability:5.1f}% | LIQ {g.liquidity}% | RECONCILED {g.reconciled}", "info"))
        body.append(sep)
        for t_ev, kind, msg in g.log[:max(4, body_h - 3)]:
            body.append(p(f" {t_ev/10:5.1f}s {kind.upper():<5} {msg}", kind))
    elif demo_session.panel == "details":
        det = demo_session.detail_snapshot()
        ex_lbl = demo_session.example_label or "Temporary Operations Example"
        body.append(p(f" {ex_lbl}", "warn"))
        if det:
            body.append(p(f" {det['display_id']} | {det['status']} | Ref {det['reference']} | {det['amount_display']}", "info"))
            body.append(f" Channel: {det['source_name']}   Priority: {det['priority']}   Purpose: {det['purpose']}")
            parties = det["parties"]
            body.append(f" Sender: {parties['sender_name']} ({parties['sender_account_masked']}, {parties['sender_bank']})")
            body.append(f" Benef.: {parties['beneficiary_name']} ({parties['beneficiary_account_masked']}, {parties['beneficiary_bank']})")
            body.append(p(f" Screening: {det['screening']}", "warn" if det["screening"] != "Screening clear" else "good"))
            prior_txt = det["prior_match"]["summary"] if det.get("prior_match") else "None"
            body.append(p(f" Previous submission: {prior_txt}", "bad" if det.get("prior_match") else "muted"))
            body.append(sep)
            for ev in det["events"][-max(2, body_h - 9):]:
                body.append(f" {ev['time']}  {ev['label']}")
    else:
        # Live queue + network view (no Sandbox / Practice labels or redundant game timer!)
        if demo_session.example_label:
            body.append(p(f" {demo_session.example_label}", "warn"))
        metrics_line = (
            p(f" SCORE {g.score:06d}", "info")
            + "  " + p(f"COMBO x{g.combo:<2}", "reward" if g.combo >= 10 else "info")
            + f"  CREDITS {g.budget:>4}  QUEUE {len(g.queue)}/{g.queue_limit}  LIQ {g.liquidity:>3}%  DLQ {len(g.dlq)}"
        )
        body.append(metrics_line)
        hl_lane = tgt.get("id") if (tgt and tgt.get("type") == "lane") else None
        hub_tag = p("[*HUB*]", "accent") if hl_lane == "HUB" else p("[HUB]", "muted")
        body.append(f" NETWORK  MOB/WEB/ATM/API -> {hub_tag} -> INSTANT / STANDARD / REVIEW")
        for lane in LANES:
            ln_txt = _flow(g, lane, p, width=18 if w >= 95 else 13)
            if hl_lane == lane.value:
                ln_txt = p(">", "sel_mark") + ln_txt + p(" <--", "accent")
            body.append(ln_txt)

        inc_txt, inc_kind = _incident_summary(g, False, w - 1)
        body.append(p(" " + inc_txt, inc_kind))
        is_ops = g.ruleset == "operations"
        if is_ops:
            body.append("    ID          SRC     AMOUNT(CR)  ATTENTION        SLA")
        else:
            body.append("    REF     SRC  AMOUNT(CR)  PRIORITY RSK RPT STATE      SLA")

        # Reduce visible queue rows as needed to keep header, captions, and footer intact
        q_slots = max(2, body_h - len(body) - 1)
        hl_pid = tgt.get("payment_id") if (tgt and tgt.get("type") == "payment") else None
        start = max(0, min(g.selection - q_slots // 2, max(0, len(g.queue) - q_slots)))
        for i in range(start, start + q_slots):
            if i >= len(g.queue):
                if i == 0:
                    body.append(p("    Queue clear. Processing in-flight payments...", "muted"))
                else:
                    body.append("")
                continue
            tx = g.queue[i]
            is_sel = (tx.id == hl_pid) if hl_pid is not None else (i == g.selection)
            if is_ops:
                body.append(_format_ops_compact_row(g, tx, is_sel, p))
            else:
                body.append(_format_compact_row(g, tx, is_sel, p))
        body.append(p(" Last: " + g.message, g.message_type))

    body = body[:body_h]
    while len(body) < body_h:
        body.append("")

    all_lines = [header, sep] + body + [sep, action_line] + cap_lines + [sep, footer]
    return [clip_ansi(ln, w) for ln in all_lines[:h_rows]]


def debrief_view(debrief, page):
    rows, omitted = debrief
    page_size = 16
    pages = max(1, (len(rows) + page_size - 1) // page_size)
    page = min(max(1, page), pages)
    start = (page - 1) * page_size
    return {
        "page": page,
        "pages": pages,
        "omitted": omitted,
        "rows": [
            {"time": format_tick_time(tick), "summary": summary}
            for tick, summary in rows[start:start + page_size]
        ],
    }


def debrief_lines(view, theme, color):
    lines = [
        paint(" SHIFT DEBRIEF", "info", theme, color),
        f" Page {view['page']} of {view['pages']}",
    ]
    if view["omitted"]:
        lines.append(f" {view['omitted']} earlier events omitted.")
    lines.append("")
    lines.extend(f" {row['time']}  {row['summary']}" for row in view["rows"])
    if not view["rows"]:
        lines.append(" No events recorded.")
    return lines + ["", " [UP/DOWN] Change page   [ESC] Return to results"]


class ReviewableResults(list):
    """Results lines with a read-only review that the native terminal can open."""

    def __init__(self, lines, debrief, theme, color):
        super().__init__(lines)
        self.debrief = debrief
        self.theme = theme
        self.color = color


def results(g, new, save_status, theme, color, demo=False, rows_avail=MIN_ROWS, *, offer_debrief=True):
    p = lambda t, c: paint(t, c, theme, color)
    title = "SHIFT COMPLETE" if g.won else "SHIFT ENDED / INTEGRITY LOST" if g.health == 0 else "RUN ENDED"
    rows = [
        ("Score", f"{g.score:,}", "Accuracy", f"{g.accuracy:.1f}%"),
        ("Best combo", f"x{g.best_combo}", "Time", f"{g.time:.1f}s"),
        ("Stage", g.level, "Integrity left", g.health),
        ("Approved", g.approved, "Correct", g.correct),
        ("Review", g.reviewed, "Wrong", g.wrong),
        ("Rejected", g.rejected, "Missed", g.missed),
        ("Unresolved", len(g.queue) + g.in_transit, "Processed value", f"{g.completed_value/100:,.2f} CR"),
        ("Incidents resolved", g.recovered, "Checks", g.checked),
        ("Failovers", g.failovers, "Retries", g.retries),
        ("Upgrades", sum(g.upgrades), "Seed", g.seed),
    ]
    lines = [
        p(" " + title + " / SCOREBOARD", "good" if g.won else "warn"),
        *_table(
            ("METRIC", "VALUE", "METRIC", "VALUE"),
            rows,
            (18, 13, 18, 14),
            p,
            right=(1, 3),
            highlighted=(0, 1),
        ),
        " Unresolved at finish: not counted as errors. Processed value is fictional.",
        "",
        p(" ACHIEVEMENTS UNLOCKED", "info"),
    ]
    if new:
        titles = ["+ " + ACHIEVEMENTS[k][0] for k in new]
        achievement_rows = [
            p("  " + f"{titles[i]:<34}" + (titles[i + 1] if i + 1 < len(titles) else ""), "good")
            for i in range(0, len(titles), 2)
        ]
        available = max(0, MIN_ROWS - len(lines) - 2)
        if len(achievement_rows) > available and available:
            shown = (available - 1) * 2
            achievement_rows = achievement_rows[:available - 1] + [f"  + {len(titles)-shown} more (see Achievements)"]
        lines.extend(achievement_rows[:available])
    else:
        lines.append("  No new achievements.")
    tip = g.actionable_tip()
    if tip and rows_avail > len(lines) + 2:
        lines.append(p(" Tip: " + tip[:70], "warn"))
    controls = " [R] Replay seed   [ENTER] Main menu   [Q] Exit"
    if offer_debrief and not demo and g.debrief_available:
        lines += [save_status, " [D] Debrief  " + controls.lstrip()]
        return ReviewableResults(lines, g.debrief(), theme, color)
    return lines + [save_status, controls]
