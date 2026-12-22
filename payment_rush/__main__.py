"""CLI entry point and real-time loop."""
import argparse
import os
import sys
import time
from . import __version__
from .engine import DIFFICULTIES, Game, Route
from .storage import load_scores, save_score
from .terminal import Terminal
from .ui import MIN_COLS, MIN_ROWS, game_screen, menu, results

ROUTES = dict(zip("1234", (Route.INSTANT, Route.STANDARD, Route.REVIEW, Route.REJECT)))


def play(args):
    color = not args.no_color and "NO_COLOR" not in os.environ
    scores = load_scores()
    difficulty = args.difficulty
    state = "menu"
    g = None
    paused = False
    saved = False
    with Terminal() as terminal:
        last = time.monotonic()
        was_small = False
        while True:
            now = time.monotonic()
            dt, last = now - last, now
            keys = terminal.keys()
            size = terminal.size()
            small = size.columns < MIN_COLS or size.lines < MIN_ROWS
            if small:
                if "q" in keys:
                    return 0
                terminal.draw([f"Resize terminal to {MIN_COLS}x{MIN_ROWS} or larger.",
                               f"Current size: {size.columns}x{size.lines}. Game paused.", "Q: quit"])
                was_small = True
                time.sleep(.1)
                continue
            if state == "game" and not paused and not was_small:
                g.advance(dt)
                if g.over:
                    saved = save_score(g.difficulty, g.score)
                    scores[g.difficulty] = max(g.score, scores.get(g.difficulty, 0))
                    state = "results"
                    keys = []  # Do not let a routing keystroke skip the result.
            was_small = False
            for key in keys:
                if key == "\x03":
                    raise KeyboardInterrupt
                if state == "menu":
                    if key == "q":
                        return 0
                    if key in "123" and key:
                        difficulty = list(DIFFICULTIES)[int(key)-1]
                    elif key in ("\r", "\n", " "):
                        g, paused, state = Game(difficulty, args.seed), False, "game"
                elif state == "game":
                    if key == "q":
                        state = "menu"  # Abandoned runs are not saved.
                    elif key == "p":
                        paused = not paused
                    elif not paused:
                        if key in ROUTES:
                            g.route(ROUTES[key])
                        elif key in ("up", "w"):
                            g.move(-1)
                        elif key in ("down", "s"):
                            g.move(1)
                        if g.over:
                            saved = save_score(g.difficulty, g.score)
                            scores[g.difficulty] = max(g.score, scores.get(g.difficulty, 0))
                            state = "results"
                            break
                else:
                    if key == "q":
                        return 0
                    if key == "r":
                        g, paused, state = Game(difficulty, args.seed), False, "game"
                    elif key in ("\r", "\n"):
                        state = "menu"
            if state == "menu":
                lines = menu(difficulty, scores, color)
            elif state == "game":
                lines = game_screen(g, scores.get(difficulty, 0), paused, color)
            else:
                lines = results(g, saved, color)
            terminal.draw(lines)
            time.sleep(.08)


def main(argv=None):
    parser = argparse.ArgumentParser(description="Payment Rush - a fictional banking arcade game.")
    parser.add_argument("--version", action="version", version=__version__)
    parser.add_argument("--difficulty", choices=DIFFICULTIES, default="normal")
    parser.add_argument("--seed", type=int, help="Replay a deterministic payment sequence.")
    parser.add_argument("--no-color", action="store_true", help="Disable ANSI colors.")
    args = parser.parse_args(argv)
    try:
        return play(args)
    except (KeyboardInterrupt, EOFError):
        return 0
    except (RuntimeError, OSError) as exc:
        print(f"Payment Rush: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
