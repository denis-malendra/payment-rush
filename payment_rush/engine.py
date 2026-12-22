"""Deterministic, terminal-independent simulation. No external systems or data."""
from dataclasses import dataclass
from enum import Enum
import random


class Route(str, Enum):
    INSTANT = "INSTANT"
    STANDARD = "STANDARD"
    REVIEW = "REVIEW"
    REJECT = "REJECT"


@dataclass(frozen=True)
class Difficulty:
    interval: float
    deadline: float
    queue_limit: int
    health: int


DIFFICULTIES = {
    "easy": Difficulty(3.2, 15, 8, 6),
    "normal": Difficulty(2.4, 12, 8, 5),
    "hard": Difficulty(1.7, 9, 7, 4),
}


@dataclass(frozen=True)
class Payment:
    id: int
    reference: str
    cents: int
    priority: bool
    alert: bool
    duplicate: bool
    created: float
    deadline: float

    @property
    def route(self) -> Route:
        if self.duplicate:
            return Route.REJECT
        if self.alert:
            return Route.REVIEW
        return Route.INSTANT if self.priority else Route.STANDARD


class Game:
    SHIFT_SECONDS = 90.0
    LANES = (Route.INSTANT, Route.STANDARD, Route.REVIEW)

    def __init__(self, difficulty="normal", seed=None):
        self.difficulty = difficulty
        self.rules = DIFFICULTIES[difficulty]
        self.rng = random.Random(seed)
        self.time = 0.0
        self.health = self.rules.health
        self.score = self.combo = self.best_combo = 0
        self.correct = self.wrong = self.missed = 0
        self.queue = []
        self.history = []
        self.references = []
        self.selection = 0
        self.serial = 0
        self.next_arrival = self.rules.interval
        self.next_outage = 24.0
        self.outage_route = None
        self.outage_until = 0.0
        self.cooldowns = {r: 0.0 for r in self.LANES}
        self.message = "SHIFT STARTED. Route the first payment."
        self.message_type = "info"
        self.spawn()

    @property
    def level(self):
        return min(4, 1 + int(self.time // 22.5))

    @property
    def over(self):
        return self.health <= 0 or self.time >= self.SHIFT_SECONDS

    @property
    def accuracy(self):
        total = self.correct + self.wrong + self.missed
        return 100 * self.correct / total if total else 100.0

    @property
    def selected(self):
        return self.queue[self.selection] if self.queue else None

    def clamp_selection(self):
        self.selection = min(max(self.selection, 0), max(0, len(self.queue) - 1))

    def move(self, offset):
        if self.queue:
            self.selection = (self.selection + offset) % len(self.queue)

    def notify(self, message, kind="info"):
        self.message, self.message_type = message, kind

    def penalty(self, message, missed=False):
        self.health = max(0, self.health - 1)
        self.score = max(0, self.score - 25)
        self.combo = 0
        if missed:
            self.missed += 1
        else:
            self.wrong += 1
        self.notify(message, "bad")

    def spawn(self):
        if len(self.queue) >= self.rules.queue_limit:
            self.penalty("QUEUE OVERFLOW - an incoming payment was lost.", missed=True)
            return
        self.serial += 1
        duplicate = bool(self.references and self.rng.random() < 0.16)
        if duplicate:
            reference = self.rng.choice(self.references)
        else:
            reference = f"REF-{self.serial:04d}"
            self.references.append(reference)
        self.queue.append(Payment(
            self.serial, reference, self.rng.randrange(1500, 960000),
            self.rng.random() < 0.45, self.rng.random() < 0.19,
            duplicate, self.time,
            self.time + max(5, self.rules.deadline - (self.level - 1) * 1.1),
        ))

    def available(self, route):
        return (route == Route.REJECT or
                (self.cooldowns[route] <= self.time and
                 not (route == self.outage_route and self.time < self.outage_until)))

    def route(self, route):
        if self.over or not self.queue:
            return False
        if not self.available(route):
            self.notify(f"{route.value} unavailable. Select another payment and wait.", "warn")
            return False
        payment = self.queue.pop(self.selection)
        self.clamp_selection()
        correct = payment.route == route
        self.history.insert(0, (payment.reference, route.value, correct))
        self.history = self.history[:4]
        if route in self.cooldowns:
            self.cooldowns[route] = self.time + 0.8
        if not correct:
            self.penalty(f"{payment.reference}: incorrect. Expected {payment.route.value}.")
            return False
        self.correct += 1
        self.combo += 1
        self.best_combo = max(self.best_combo, self.combo)
        bonus = min(50, (self.combo - 1) * 5)
        speed = int(max(0, payment.deadline - self.time) * 2)
        points = 100 + bonus + speed
        self.score += points
        self.notify(f"+{points}  {payment.reference} -> {route.value}  |  combo x{self.combo}", "good")
        return True

    def advance(self, seconds):
        if seconds < 0:
            raise ValueError("elapsed time cannot be negative")
        if self.over:
            return
        # Step through arrivals, expiries and incidents in chronological order.
        end = min(self.time + seconds, self.SHIFT_SECONDS)
        while self.time < end and not self.over:
            deadline = min((p.deadline for p in self.queue), default=float("inf"))
            restoration = self.outage_until if self.outage_route else float("inf")
            self.time = min(end, self.next_arrival, self.next_outage, deadline, restoration)
            if self.outage_route and self.time >= self.outage_until:
                self.notify(f"{self.outage_route.value} restored.", "good")
                self.outage_route = None
            if self.time >= self.next_outage:
                self.outage_route = self.rng.choice(self.LANES)
                self.outage_until = self.time + 4.0
                self.next_outage = self.time + 22.0
                self.notify(f"INCIDENT: {self.outage_route.value} offline for 4s.", "warn")
            if self.time >= self.SHIFT_SECONDS:
                break
            expired = [p for p in self.queue if p.deadline <= self.time]
            for p in expired:
                self.queue.remove(p)
                self.penalty(f"{p.reference} expired - SLA missed.", missed=True)
                if self.over:
                    break
            self.clamp_selection()
            if self.over:
                break
            if self.time >= self.next_arrival:
                self.spawn()
                self.next_arrival = self.time + max(0.65, self.rules.interval * (0.82 ** (self.level - 1)))
