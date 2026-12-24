"""Terminal command centre: compact 78x25 ASCII and enhanced 100x30+ layouts."""
import re
import sys
from textwrap import wrap

from .engine import (
    LANES,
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
from .payment_details import RULESET_LABELS, format_payment_id
from .storage import ACHIEVEMENTS

MIN_COLS, MIN_ROWS = 78, 25
ENHANCED_MIN_COLS, ENHANCED_MIN_ROWS = 100, 30
WIDE_MIN_COLS, WIDE_MIN_ROWS = 120, 35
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
    "survival": "Survival",
    "incident": "Incident Commander",
    "daily": "Daily Challenge",
    "sandbox": "Sandbox",
}
DESCS = {
    "arcade": "90-second shift with increasing pressure",
    "career": "Eight missions, from operator to CTO",
    "survival": "How long can you keep the bank alive?",
    "incident": "Frequent API and infrastructure failures",
    "daily": "Same UTC daily seed, normal difficulty, local score",
    "sandbox": "Practice freely; no integrity losses or records",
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


def menu(mode, diff, stage, profile, day, theme, color, display_mode="auto", ruleset="standard"):
    p = lambda t, c: paint(t, c, theme, color)
    disp = (display_mode or profile.get("display_mode", "auto")).upper()
    eff_ruleset = ruleset if mode == "arcade" else "standard"
    ruleset_lbl = RULESET_LABELS.get(eff_ruleset, "Standard play")
    rules_line = (
        f"  Ruleset: {ruleset_lbl:<14} [O] Standard/Operations   [I] Ops practice"
        if mode == "arcade"
        else f"  Ruleset: {ruleset_lbl:<14} (Operations available in Arcade mode)"
    )
    return [
        p("  PAYMENT RUSH    /    OPERATIONS ARCADE", "accent"),
        "  Keep payments moving. Stay calm when production fails.",
        "-" * 76,
        p("  SELECT MODE", "info"),
        *[
            p(f"  {i+1} {NAMES[m]:<20} {DESCS[m]}", "accent" if m == mode else "text")
            for i, m in enumerate(MODES)
        ],
        "-" * 76,
        f"  Difficulty: {('normal (fixed)' if mode == 'daily' else diff.upper())}   [D] change difficulty",
        p(rules_line, "info" if eff_ruleset == "operations" else "text"),
        f"  Career: {stage}/8  {MISSIONS[stage-1][0]}   [J/K] select unlocked mission",
        f"  {MISSIONS[stage-1][1]}",
        f"  Best today ({day} UTC): {profile['daily'].get(day, 0):,}",
        f"  Achievements: {len(profile['achievements'])}/{len(ACHIEVEMENTS)}   Theme: {theme}   Display: {disp}",
        "",
        "  [H] Guide   [A] Achievements   [L] Records   [T] Theme   [V] Display",
        p("  [ENTER] Start shift    [G] Learn to play    [Q] Quit", "accent"),
        "  All payments are fictional. No connection to banking systems.",
    ]


def help_screen(theme, color, in_shift=False):
    p = lambda t, c: paint(t, c, theme, color)
    practice_line = (
        "  Guided practice is available from the main menu after this shift."
        if in_shift
        else "  [G] Learn to play (5-step guided practice, unscored)."
    )
    footer = "  [ENTER] Return to shift" if in_shift else "  [ENTER] Return to menu    [G] Learn to play"
    return [
        p("  HOW TO PLAY / QUICK GUIDE", "accent"),
        "-" * 76,
        "  Every row is a fictional payment. Arrows/W/S select; ENTER opens details.",
        "  Route by the FIRST matching condition:",
        p("  4 REJECT    Repeated reference (even if it is also risky/urgent)", "warn"),
        "  3 REVIEW    Risk alert (even if urgent)",
        "  1 INSTANT   Urgent with no risk/repeat",
        "  2 STANDARD  All other new payments",
        "",
        "  SLA is the time left before a payment expires. Watch the queue.",
        "  In details: LEFT/RIGHT switch pages; ESC returns; UP/DOWN switch queued.",
        "  Operations ruleset (Arcade): inspect evidence before routing with 1-4/C/R.",
        "",
        p("  UNKNOWN/MISMATCH: C checks/reconciles. RETRY: R reuses original ref.", "info"),
        "  Never blindly retry an unknown payment. A settled outcome is final.",
        "  DOWN: F activates backup (credits); B trips free circuit breaker.",
        "  E recovers dead-letter queue (DLQ); V rebalances settlement liquidity.",
        "  U shop; A audit/Payments; P pause; Q end shift; X finish & save Survival.",
        practice_line,
        "",
        p(footer, "accent"),
    ]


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


def payment_detail_screen(g, detail, paused, theme, color, page=0, rows=MIN_ROWS, cols=MIN_COLS, read_only=False):
    """Dedicated payment details screen for 78x25 and 100x30+ terminals and ASCII view.

    At 78x25: lines 1-3 header/status/SLA/incident, 4-18 content, 19-21 queue summary & feedback, 22-25 controls.
    Left/Right changes pages between Decision, Parties, and History (newest page first).
    """
    p = lambda t, c: paint(t, c, theme, color)
    max_w = max(MIN_COLS - 1, cols - 1)
    rows_total = max(MIN_ROWS, rows)
    sep = "-" * min(max_w, max(76, max_w))
    content_budget = rows_total - 10  # 15 lines at 25 rows; 20+ lines at 30+ rows

    # Build History pages first (newest page first) so total page count is exact.
    events_newest_first = list(reversed(detail["events"]))
    hist_entries = [f" {ev['time']}  {ev['label']}" for ev in events_newest_first]
    if detail.get("omitted_events", 0) > 0:
        hist_entries.append(f" ({detail['omitted_events']} earlier events omitted)")
    if not hist_entries:
        hist_entries = [" No recorded events yet."]

    hist_per_page = max(4, content_budget - 2)
    hist_pages = [
        hist_entries[i:i + hist_per_page]
        for i in range(0, len(hist_entries), hist_per_page)
    ] or [[" No recorded events yet."]]
    total_pages = 2 + len(hist_pages)
    clamped_page = max(0, min(int(page), total_pages - 1))

    # --- Lines 1-3: ID, status, SLA, incident ---
    if detail["remaining_seconds"] is not None:
        if detail["held"]:
            sla_txt = f"HELD {detail['remaining_seconds']}s"
            sla_kind = "warn"
        elif detail["sla_urgency"] == "bad":
            sla_txt = f"! {detail['remaining_seconds']}s"
            sla_kind = "bad"
        elif detail["sla_urgency"] == "warn":
            sla_txt = f"{detail['remaining_seconds']}s"
            sla_kind = "warn"
        else:
            sla_txt = f"{detail['remaining_seconds']}s"
            sla_kind = "good"
    else:
        sla_txt = "Closed"
        sla_kind = "muted"

    page_name = "Decision" if clamped_page == 0 else "Parties" if clamped_page == 1 else f"History {clamped_page - 1}/{len(hist_pages)}"
    page_tag = f"Page {clamped_page + 1}/{total_pages} ({page_name})"
    st_kind = (
        "warn" if detail["state"] in ("UNKNOWN", "MISMATCH", "DLQ")
        else "info" if detail["state"] in ("CHECK", "RECONCILE", "FLIGHT")
        else "good" if detail["state"] in ("RETRY", "settled", "reviewed", "rejected")
        else "bad" if detail["state"] in ("wrong_choice", "expired", "duplicate_prevented", "recovery_skipped")
        else "text"
    )
    line1 = (
        p(f" {detail['display_id']}", "accent")
        + "  " + p(detail["status"], st_kind)
        + "  " + p(f"SLA {sla_txt}", sla_kind)
        + "  " + p(page_tag, "info")
    )
    if read_only:
        line2 = p(" READ-ONLY AUDIT RECORD  |  Payment actions disabled in Audit view", "info")
    else:
        inc_txt, inc_kind = _incident_summary(g, paused, False, sep="|")
        line2 = p(" " + inc_txt, inc_kind)
    header_lines = [line1, line2, sep]

    # --- Lines 4-(rows_total-7): Content ---
    content = []
    if clamped_page == 0:
        content.append(p(" DECISION EVIDENCE", "info"))
        content.append(
            f" Reference: {detail['reference']}   Channel: {detail['source_name']} ({detail['source']})   "
            f"Priority: {detail['priority']}"
        )
        content.append(f" Amount: {detail['amount_display']}   Purpose: {detail['purpose']}   Received: {detail['created_time']}")
        prior = detail.get("prior_match")
        if prior is not None:
            for ln in wrap(f"Previous submission: {prior['summary']}", max_w - 2)[:2]:
                content.append(p(" " + ln, "bad"))
        else:
            content.append(" Previous submission: None")
        scr_kind = "warn" if detail["screening"] != "Screening clear" else "good"
        content.append(p(f" Screening: {detail['screening']}", scr_kind))
        lane_txt = detail["lane"] or "None"
        held_txt = "  HELD" if detail["held"] else ""
        content.append(f" Processing: Lane {lane_txt}   Dispatches: {detail['attempts']}{held_txt}")
        if detail.get("last_result"):
            content.append(f" Last result: {detail['last_result']}")
        if detail.get("recovery"):
            rec_info = detail["recovery"]
            content.append(p(f" Recovery: {rec_info['reason'] or 'DLQ'} - {rec_info['note']}", "warn"))
        if detail.get("wrong_choice"):
            wc = detail["wrong_choice"]
            content.append(p(f" Mistake: Chose {wc['chosen']}, expected {wc['expected']}.", "bad"))
            for ln in wrap(wc["explanation"] or "", max_w - 2)[:2]:
                content.append(p(" " + ln, "warn"))
        elif detail.get("closed_reason") and not detail.get("recovery"):
            content.append(p(f" Outcome: {detail['closed_reason']}", "warn"))
        # At 100x30 or larger, use extra vertical room for recent history preview.
        if cols >= ENHANCED_MIN_COLS and rows_total >= ENHANCED_MIN_ROWS and len(content) < content_budget - 2:
            content.append(p(" RECENT HISTORY (newest first)", "info"))
            for hline in hist_entries[:max(1, content_budget - len(content))]:
                content.append(hline)
    elif clamped_page == 1:
        parties = detail["parties"]
        content.append(p(" PARTIES & INSTRUCTION", "info"))
        content.append(f" Sender:       {parties['sender_name']}")
        content.append(f" Sender bank:  {parties['sender_bank']}   Account {parties['sender_account_masked']}")
        content.append("")
        content.append(f" Beneficiary:  {parties['beneficiary_name']}")
        content.append(f" Benef. bank:  {parties['beneficiary_bank']}   Account {parties['beneficiary_account_masked']}")
        content.append("")
        content.append(f" Reference: {detail['reference']}   Amount: {detail['amount_display']}   Purpose: {detail['purpose']}")
        content.append(f" Channel: {detail['source_name']} ({detail['source']})   Priority: {detail['priority']}")
        content.append(f" Received: {detail['created_time']}   Shift elapsed: {detail['elapsed_time']}")
        if cols >= ENHANCED_MIN_COLS and rows_total >= ENHANCED_MIN_ROWS and len(content) < content_budget - 2:
            content.append("")
            content.append(p(" RECENT HISTORY (newest first)", "info"))
            for hline in hist_entries[:max(1, content_budget - len(content))]:
                content.append(hline)
    else:
        hist_idx = clamped_page - 2
        content.append(p(f" PAYMENT HISTORY (newest first · part {hist_idx + 1}/{len(hist_pages)})", "info"))
        content.extend(hist_pages[hist_idx])

    # Pad or trim content strictly to content_budget lines.
    content = content[:content_budget]
    while len(content) < content_budget:
        content.append("")

    # --- Lines 19-21 (3 lines): Queue summary and feedback ---
    other_slas = [
        g.payment_deadline(tx, cells=6)["remaining_seconds"]
        for tx in g.queue
        if tx.id != detail["id"]
    ]
    other_txt = f"Next SLA {min(other_slas)}s" if other_slas else "No other queued"
    q_summary = f" QUEUE {len(g.queue)}/{g.queue_limit}  |  {other_txt}  |  DLQ {len(g.dlq)}  |  {POLICY_STRIP_COMPACT}"
    fb_line = p(" " + g.message, g.message_type)
    mid_lines = [sep, q_summary, fb_line]

    # --- Lines 22-25 (4 lines): Controls ---
    actions = set(detail["actions"])
    def act_tag(key_ch, label):
        txt = f"[{key_ch.upper()}] {label}"
        return p(txt, "text") if key_ch in actions else p(txt, "muted")

    if read_only:
        ctrl_lines = [
            p(f" AUDIT RECORD {detail['display_id']} (READ-ONLY)   [LEFT/RIGHT] Pages", "info"),
            " [ESC] Back to Payments list       [A / Q] Return to shift",
            " Payment routing, check, and retry commands are disabled in Audit view.",
            "",
        ]
    else:
        ctrl_lines = [
            p(f" ACTIONS FOR {detail['display_id']}   [LEFT/RIGHT] Pages   [UP/DOWN] Adjacent queued", "info"),
            " " + "   ".join((
                act_tag("1", "Instant"),
                act_tag("2", "Standard"),
                act_tag("3", "Review"),
                act_tag("4", "Reject"),
            )),
            " " + "   ".join((
                act_tag("c", "Check"),
                act_tag("r", "Retry"),
                "[ESC] Back",
            )),
            " [F] Backup  [B] Breaker  [E] DLQ  [V] Liquidity  [P] Pause  [Q] End",
        ]

    all_lines = header_lines + content + mid_lines + ctrl_lines
    return [clip_ansi(ln, max_w) for ln in all_lines[:rows_total]], clamped_page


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


def _incident_summary(g, paused, demo, sep="|"):
    if paused:
        return "PAUSED - press P to resume", "warn"
    incidents = g.active_incidents()
    if incidents:
        lead = incidents[0]
        extra = f" {sep} +{len(incidents)-1}" if len(incidents) > 1 else ""
        prefix = "BOSS WAVE: " if g.boss_active else "INCIDENT: "
        ev = lead["event"]
        lane = f"{lead['down_lane']} " if lead["down_lane"] else ""
        if ev in ("gateway", "database"):
            if lead["mitigated"]:
                action = "Mitigated"
            elif g.failover_cost == 0:
                action = "F Backup Free | B Breaker"
            elif g.budget >= g.failover_cost:
                action = f"F Backup {g.failover_cost} CR | B Breaker"
            else:
                action = f"F Backup {g.failover_cost} CR (need {g.failover_cost - g.budget}) | B Breaker"
            return f"{prefix}{lane}down {sep} {lead['remaining_seconds']}s {sep} {action}{extra}", "bad" if not lead["mitigated"] else "info"
        if ev == "liquidity":
            action = f"V Rebalance {g.liquidity_rebalance_cost} CR" if g.budget >= g.liquidity_rebalance_cost else f"V Rebalance ({g.liquidity_rebalance_cost} CR, low)"
            return f"{prefix}LIQUIDITY {sep} {lead['remaining_seconds']}s {sep} {action}{extra}", "warn"
        return f"{prefix}{ev.upper()} {sep} {lead['remaining_seconds']}s{extra}", "warn"
    if g.mode == "survival":
        return (
            "SURVIVAL: X ends demo (no scores recorded)." if demo
            else "SURVIVAL: X ends run and saves your score."
        ), "good"
    return "INFRASTRUCTURE: NORMAL", "good"


def _game_controls(g, paused, demo, p):
    """Two side-by-side vertical lists, with all actions visible at 78x25."""
    gameplay = [
        "[1] Instant",
        "[2] Standard",
        "[3] Review",
        "[4] Reject",
        POLICY_STRIP_COMPACT,
        "[UP/DOWN] or [W/S] Select",
        ("[X] Finish demo" if demo else "[X] Finish and save") if g.mode == "survival" else "[B] Breaker  [E] DLQ  [V] Liquidity",
        "[B] Breaker  [E] DLQ  [V] Liquidity" if g.mode == "survival" else "",
    ]
    menu_col = [
        "[C] Check status",
        "[R] Retry payment",
        "[F] Gateway backup",
        "[U] Infrastructure shop",
        "[A] Audit log",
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
    inc_txt, inc_kind = _incident_summary(g, paused, demo, sep=sep)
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
    col2 = [
        "[F] Gateway backup",
        "[B] Circuit breaker (free)",
        "[E] Recover DLQ",
        "[V] Rebalance liquidity",
        "[U] Infrastructure shop",
        "[A] Audit log & KPIs",
        "[P] Resume" if paused else "[P] Pause",
    ]
    col3 = [
        "[?] Operations guide",
        "[Q] End shift / results",
        ("[X] Finish demo" if demo else "[X] Finish & save") if g.mode == "survival" else "",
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
    inc_txt, inc_kind = _incident_summary(g, paused, demo, sep="|")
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
        *[p(f" {t/10:6.1f}s {kind.upper():<5} {msg[:60]}", kind) for t, kind, msg in g.log[:14]],
        "",
        " [TAB] Payments tab    [ENTER / A / Q] Return to shift",
    ]
    return [clip_ansi(ln, cols - 1) for ln in lines[:rows]]


def achievements(profile, theme, color):
    p = lambda t, c: paint(t, c, theme, color)
    return [
        p(" ACHIEVEMENTS / LOCAL PROFILE", "accent"),
        "-" * 76,
        *[
            p(
                f" {'[X]' if k in profile['achievements'] else '[ ]'} {title:<19} {desc[:47]}",
                "accent" if k in profile["achievements"] else "muted",
            )
            for k, (title, desc) in ACHIEVEMENTS.items()
        ],
        "",
        f" Runs: {profile['stats']['runs']}   Correct routes: {profile['stats']['correct']}",
        " [ENTER] Return to menu",
    ]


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


def records(profile, theme, color):
    p = lambda t, c: paint(t, c, theme, color)
    keys = sorted(profile["best"], key=lambda k: profile["best"][k], reverse=True)
    rows = [(k.replace(":", " / ").upper(), f"{profile['best'][k]:,}") for k in keys[:15]]
    if not rows:
        rows = [("No records yet.", "-")]
    return [
        p(" PERSONAL RECORDS / LOCAL ONLY", "accent"),
        *_table(("MODE / DIFFICULTY / MISSION", "BEST SCORE"), rows, (49, 18), p, right=(1,)),
        "",
        f" Career cleared: {len(profile['career_completed'])}/8   Missions unlocked: {profile['career_unlocked']}",
        " [ENTER] Return to menu",
    ]


def results(g, new, save_status, theme, color, demo=False, rows_avail=MIN_ROWS):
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
    return lines + [save_status, " [R] Replay seed   [ENTER] Main menu   [Q] Exit"]
