"""Nonblocking, in-memory browser adapter for the existing Python game and UI."""
from datetime import datetime, timezone
import json
from .engine import DIFFICULTIES, MODES, UPGRADES
from .__main__ import ROUTES, make_game
from .storage import fresh, record_run
from . import ui


def utc_day():
    return datetime.now(timezone.utc).date().isoformat()


class BrowserSession:
    """One tab's session; no disk writes, OS terminal calls or network access."""
    def __init__(self):
        self.profile = fresh()
        self.mode, self.diff, self.stage = "arcade", "normal", 1
        self.theme, self.state = "classic", "menu"
        self.day = utc_day()
        self.session_day = self.day
        self.g = None
        self.paused = False
        self.new = []
        self.save_status = ""

    def start(self, replay=False):
        if replay:
            g = self.g
            self.g = make_game(g.mode, g.difficulty, g.stage, g.seed, {}, self.session_day)
        else:
            self.day = self.session_day = utc_day()
            self.g = make_game(self.mode, self.diff, self.stage, None, {}, self.session_day)
        self.paused, self.state = False, "game"

    def finish(self, abandoned=False):
        self.new = []
        if self.g.mode == "sandbox":
            self.save_status = "Practice: scores not recorded."
        elif abandoned:
            self.save_status = "Shift ended early. Score not recorded."
        else:
            self.new = record_run(self.profile, self.g, self.session_day)
            self.save_status = "Score recorded for this browser session."
        self.state = "results"

    def tick(self, dt):
        if self.state == "game" and not self.paused:
            self.g.advance(max(0, min(float(dt), .25)))
            if self.g.over:
                self.finish()

    def key(self, key):
        key = str(key).lower()
        enter = key in ("enter", "\r", "\n")
        back = key in ("escape", "\x1b", "q")
        if self.state == "menu":
            if key in tuple("123456"):
                self.mode = MODES[int(key)-1]
            elif key == "d":
                opts = list(DIFFICULTIES)
                self.diff = opts[(opts.index(self.diff)+1) % len(opts)]
            elif key == "j":
                self.stage = min(self.profile["career_unlocked"], self.stage+1)
            elif key == "k":
                self.stage = max(1, self.stage-1)
            elif key == "t":
                self.theme = ui.THEMES[(ui.THEMES.index(self.theme)+1) % len(ui.THEMES)]
                self.profile["theme"] = self.theme
            elif key in ("h", "a", "l"):
                self.state = {"h":"help", "a":"achievements", "l":"records"}[key]
            elif enter or key == " ":
                self.start()
        elif self.state in ("help", "achievements", "records"):
            if enter or back:
                self.state = "menu"
        elif self.state == "game":
            if key == "q":
                self.g.ended = True
                self.finish(abandoned=True)
            elif key == "p":
                self.paused = not self.paused
            elif key in ("u", "a", "?"):
                self.state = {"u":"shop", "a":"audit", "?":"gamehelp"}[key]
            elif key == "x" and self.g.mode == "survival":
                if self.g.end_survival():
                    self.finish()
            elif not self.paused:
                if key in ROUTES:
                    self.g.route(ROUTES[key])
                elif key in ("up", "w"):
                    self.g.move(-1)
                elif key in ("down", "s"):
                    self.g.move(1)
                elif key == "c":
                    self.g.check()
                elif key == "r":
                    self.g.retry()
                elif key == "f":
                    self.g.failover()
                if self.g.over:
                    self.finish()
        elif self.state == "shop":
            if key in tuple("1234"):
                self.g.upgrade(int(key)-1)
            elif enter or back or key == "u":
                self.state = "game"
        elif self.state in ("audit", "gamehelp"):
            if enter or back or key == ("a" if self.state == "audit" else "?"):
                self.state = "game"
        elif self.state == "results":
            if key == "r":
                self.start(replay=True)
            elif enter or back:
                if self.g.mode == "career" and self.g.won:
                    self.stage = min(self.profile["career_unlocked"], self.g.stage+1)
                self.state = "menu"

    def frame(self):
        """JSON wire format: rendered terminal lines and touch-friendly key actions."""
        state, theme, g = self.state, self.theme, self.g
        if state == "menu":
            self.day = utc_day()
            lines = ui.menu(self.mode, self.diff, self.stage, self.profile, self.day, theme, True)
            lines = [line.replace("[Q] Quit", "") for line in lines]
            actions = [(str(i+1), ui.NAMES[m], m == self.mode) for i,m in enumerate(MODES)]
            actions += [("enter","Start shift",False),("d","Difficulty",False),
                        ("j","Next mission",False),("k","Previous mission",False),
                        ("t","Theme",False),("h","Guide",False),("a","Achievements",False),
                        ("l","Records",False)]
        elif state == "game":
            lines = ui.game_screen(g, self.paused, theme, True, rows=32)
            actions = [("up","↑ Select",False),("down","↓ Select",False),
                       ("1","Instant",False),("2","Standard",False),("3","Review",False),
                       ("4","Reject",False),("c","Check",False),("r","Retry",False),
                       ("f","Backup",False),("u","Shop",False),("a","Audit",False),
                       ("p","Resume" if self.paused else "Pause",False),("?","Help",False),
                       ("q","End shift",False)]
            if g.mode == "survival":
                actions.append(("x","Finish & score",False))
        elif state == "shop":
            lines = ui.upgrades(g, theme, True)
            actions = [(str(i+1), name, False) for i,(name,_,_) in enumerate(UPGRADES)]
            actions.append(("enter","Return to shift",False))
        elif state == "results":
            lines = ui.results(g, self.new, self.save_status, theme, True)
            lines = [line.replace("[Q] Exit", "[Q] Main menu") for line in lines]
            actions = [("r","Replay seed",False),("enter","Main menu",False)]
        else:
            if state == "audit":
                lines = ui.audit(g, theme, True)
            elif state in ("help","gamehelp"):
                lines = ui.help_screen(theme, True)
                if state == "gamehelp":
                    lines[-1] = " [ENTER] Return to shift"
            elif state == "achievements":
                lines = ui.achievements(self.profile, theme, True)
            else:
                lines = ui.records(self.profile, theme, True)
            actions = [("enter","Return to shift" if state in ("audit","gamehelp") else "Main menu",False)]
        lines = [line.replace("LOCAL PROFILE","BROWSER SESSION").replace("LOCAL ONLY","SESSION ONLY") for line in lines]
        return json.dumps({"state":state,"lines":lines,"actions":actions})
