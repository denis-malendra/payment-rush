"""Payment Rush: deterministic arcade simulation of fictional payment operations."""
from dataclasses import dataclass
from enum import Enum
import random

TICKS = 10

class Route(str, Enum):
    INSTANT = "INSTANT"
    STANDARD = "STANDARD"
    REVIEW = "REVIEW"
    REJECT = "REJECT"

LANES = (Route.INSTANT, Route.STANDARD, Route.REVIEW)
DIFFICULTIES = {"easy": (32, 180, 7), "normal": (24, 145, 5), "hard": (17, 120, 4)}
MODES = ("arcade", "career", "survival", "incident", "daily", "sandbox")
MISSIONS = (
    ("Junior Operator", "Learn regular and urgent routing.", 1),
    ("Payment Specialist", "Balance multiple incoming channels.", 2),
    ("Fraud Analyst", "Repeated references and risk alerts take priority.", 3),
    ("Integration Engineer", "Check unknown API outcomes before retrying.", 4),
    ("System Analyst", "Consumer lag and traffic surges strain the queue.", 5),
    ("Incident Commander", "Restore gateways using backup routing.", 6),
    ("Payment Architect", "Upgrade your capacity and processing speed.", 7),
    ("CTO", "Survive every incident type at peak throughput.", 8),
)
UPGRADES = (
    ("Processor", 220, "Faster processing"),
    ("Queue", 180, "+4 queue slots"),
    ("Backup", 260, "Free/fast failover; shorter outages"),
    ("Observability", 200, "Faster status checks and more SLA time"),
)
EVENTS = ("gateway", "timeout", "surge", "lag", "database", "liquidity", "audit")
SOURCES = ("MOB", "WEB", "ATM", "API")

@dataclass
class Payment:
    id: int
    reference: str
    cents: int
    source: str
    urgent: bool
    risk: bool
    duplicate: bool
    created: int
    deadline: int
    state: str = "NEW"
    route_used: Route | None = None
    outcome_settled: bool = False
    check_until: int = 0

    @property
    def route(self):
        return Route.REJECT if self.duplicate else Route.REVIEW if self.risk else Route.INSTANT if self.urgent else Route.STANDARD

@dataclass
class Flight:
    payment: Payment
    lane: Route
    start: int
    due: int
    unknown: bool = False

class Game:
    """One run. Time is virtual, and each simulated operation is serialized."""
    def __init__(self, mode="arcade", difficulty="normal", seed=None, stage=1, sandbox=None):
        if mode not in MODES or difficulty not in DIFFICULTIES:
            raise ValueError("Invalid mode or difficulty")
        self.mode, self.difficulty, self.stage = mode, difficulty, max(1, min(8, stage))
        self.seed = seed if seed is not None else random.SystemRandom().randrange(2**32)
        self.rng = random.Random(self.seed)
        self.event_rng = random.Random(self.seed ^ 0xA17E)
        self.interval, self.deadline, self.max_health = DIFFICULTIES[difficulty]
        self.tick, self.remainder = 0, 0.0
        self.ended = False
        self.duration = {"arcade": 900, "career": 600, "survival": None, "incident": 900,
                         "daily": 900, "sandbox": None}[mode]
        self.sandbox = sandbox or {}
        self.interval = self.sandbox.get("interval_ticks", self.interval) if mode == "sandbox" else self.interval
        self.sandbox_incidents = self.sandbox.get("incidents", True)
        self.health = self.max_health
        self.score = self.combo = self.best_combo = self.correct = self.wrong = self.missed = 0
        self.completed_value = self.approved = self.rejected = self.reviewed = 0
        self.recovered = self.checked = self.retries = self.failovers = self.incidents = self.total_latency = 0
        self.budget = 300 if mode != "sandbox" else 9999
        self.upgrades = [0, 0, 0, 0]
        self.queue, self.flights, self.log = [], [], []
        self.references, self.settled_refs, self.closed_ids = [], set(), set()
        self.selection, self.serial = 0, 0
        self.next_arrival = self.interval
        self.next_incident = 80 if mode == "incident" else 180
        self.event, self.event_until, self.down_lane = "", 0, None
        self.failover_until = 0
        self.audit_baseline = 0
        self.cooldowns = {r: 0 for r in LANES}
        self.message, self.message_type = "Select a payment; press 1-4 to send it.", "info"
        self.spawn()

    @property
    def time(self): return self.tick / TICKS
    @property
    def level(self):
        if self.mode == "career": return self.stage
        return min(8, 1 + self.tick // (115 if self.mode != "survival" else 200))
    @property
    def over(self): return self.ended or (self.health == 0 and self.mode != "sandbox") or (self.duration is not None and self.tick >= self.duration)
    @property
    def won(self): return self.duration is not None and self.tick >= self.duration and self.health > 0
    @property
    def accuracy(self):
        n = self.correct + self.wrong + self.missed
        return 100 * self.correct / n if n else 100.0
    @property
    def queue_limit(self): return 8 + 4 * self.upgrades[1]
    @property
    def selected(self):
        return self.queue[self.selection] if self.queue else None
    @property
    def in_transit(self): return len(self.flights)
    @property
    def remaining(self): return None if self.duration is None else max(0, self.duration - self.tick)
    @property
    def avg_latency(self): return self.total_latency / self.correct / TICKS if self.correct else 0
    @property
    def failover_cost(self): return 0 if self.upgrades[2] else 35

    def clamp(self): self.selection = max(0, min(self.selection, len(self.queue) - 1))
    def end_survival(self):
        if self.mode != "survival" or self.over: return False
        self.ended = True
        return True

    def move(self, offset):
        if self.queue: self.selection = (self.selection + offset) % len(self.queue)

    def notify(self, message, kind="info"):
        self.message, self.message_type = message, kind
        if kind != "info":
            self.log.insert(0, (self.tick, kind, message))
            del self.log[100:]

    def penalty(self, message, missed=False):
        if self.mode != "sandbox": self.health = max(0, self.health - 1)
        self.score = max(0, self.score - 35)
        self.combo = 0
        if missed: self.missed += 1
        else: self.wrong += 1
        self.notify(message, "bad")

    def spawn(self):
        # Consume the same arrival sequence even when a queue is full.
        self.serial += 1
        # First two career stages and the beginning of arcade ease new players in.
        complex_rules = self.level >= 2 or self.mode in ("incident", "sandbox")
        dup = bool(complex_rules and self.references and self.rng.random() < .16)
        ref = self.rng.choice(self.references) if dup else f"{self.serial:06d}"
        if not dup: self.references.append(ref)
        p = Payment(self.serial, ref, self.rng.randrange(1500, 960000),
                    self.rng.choice(SOURCES), self.rng.random() < .46,
                    complex_rules and self.rng.random() < .20, dup, self.tick,
                    self.tick + max(80, self.deadline - (self.level - 1)*5) + self.upgrades[3]*25)
        if len(self.queue) >= self.queue_limit:
            self.penalty("Queue overflow: a payment was lost.", True)
            return
        self.queue.append(p)

    def available(self, lane):
        if lane == Route.REJECT: return True
        if self.cooldowns[lane] > self.tick: return False
        return not (self.down_lane == lane and self.event_until > self.tick and self.failover_until <= self.tick)

    def lane_state(self, lane):
        if self.down_lane == lane and self.event_until > self.tick:
            return "BACKUP" if self.failover_until > self.tick else "DOWN"
        if self.event == "lag" and lane == Route.STANDARD: return "SLOW"
        return "BUSY" if not self.available(lane) else "OPEN"

    def finish(self, p, route):
        """One completion per request. A duplicate reference can never settle twice."""
        if p.id in self.closed_ids: return
        self.closed_ids.add(p.id)
        if route in (Route.INSTANT, Route.STANDARD):
            if p.reference in self.settled_refs:
                self.penalty(f"{p.reference} already settled; duplicate prevented.")
                return
            self.settled_refs.add(p.reference)
            self.completed_value += p.cents
            self.approved += 1
        elif route == Route.REJECT: self.rejected += 1
        else: self.reviewed += 1
        self.correct += 1
        self.combo += 1
        self.best_combo = max(self.best_combo, self.combo)
        self.total_latency += self.tick - p.created
        points = 100 + min(60, (self.combo - 1)*5) + max(0, (p.deadline-self.tick)//5)
        self.score += points
        self.budget += 24
        self.notify(f"+{points}  #{p.reference} -> {route.value}  x{self.combo}", "good")

    def remove_selected(self):
        p = self.queue.pop(self.selection)
        self.clamp()
        return p

    def route(self, lane):
        p = self.selected
        if self.over or p is None: return False
        if p.state != "NEW":
            self.notify("Use C to check UNKNOWN, then R to retry RETRY-ready payments.", "warn")
            return False
        if lane != p.route:
            self.remove_selected()
            self.closed_ids.add(p.id)
            self.penalty(f"#{p.reference}: expected {p.route.value}.")
            return False
        if not self.available(lane):
            self.notify(f"{lane.value} unavailable. Select another payment or use F.", "warn")
            return False
        self.remove_selected()
        self.send(p, lane)
        return True

    def send(self, p, lane, retry=False):
        if lane == Route.REJECT:
            self.finish(p, lane)
            return
        latency = {Route.INSTANT: 12, Route.STANDARD: 19, Route.REVIEW: 16}[lane]
        if self.event == "lag" and lane == Route.STANDARD: latency += 18
        if self.event == "liquidity" and lane == Route.STANDARD: latency += 10
        latency = max(5, latency - 4*self.upgrades[0])
        self.cooldowns[lane] = self.tick + max(3, 7 - self.upgrades[0]*2)
        p.route_used = lane
        # An acknowledgement can be lost; the outcome is determined once, before status checking.
        unknown = (not retry and lane in (Route.INSTANT, Route.STANDARD)
                   and self.event == "timeout" and random.Random(f"{self.seed}:{p.id}:timeout").random() < .65)
        if unknown: p.outcome_settled = random.Random(f"{self.seed}:{p.id}:outcome").random() < .5
        p.state = "FLIGHT"
        self.flights.append(Flight(p, lane, self.tick, self.tick+latency, unknown))
        self.notify(f"#{p.reference} sent to {lane.value}. Awaiting response.")

    def check(self):
        p = self.selected
        if self.over or p is None or p.state != "UNKNOWN":
            self.notify("Select an UNKNOWN payment before checking status.", "warn")
            return False
        self.checked += 1
        p.state, p.check_until = "CHECK", self.tick + max(2, 10 - self.upgrades[3]*4)
        self.notify(f"Checking status for #{p.reference}...")
        return True

    def retry(self):
        p = self.selected
        if self.over or p is None or p.state != "RETRY":
            self.notify("Retry blocked: status must first confirm NOT SETTLED.", "warn")
            return False
        if not self.available(p.route_used):
            self.notify("Retry lane unavailable. Wait or fail over.", "warn")
            return False
        self.remove_selected()
        self.retries += 1
        self.send(p, p.route_used, retry=True)
        return True

    def failover(self):
        if self.over or not self.down_lane or self.failover_until > self.tick:
            self.notify("No active gateway needs failover.", "info")
            return False
        if self.budget < self.failover_cost:
            self.notify("Not enough credits for backup routing.", "warn")
            return False
        self.budget -= self.failover_cost
        self.failover_until = self.event_until
        self.failovers += 1
        self.notify(f"Backup activated: {self.down_lane.value} accepting traffic.", "good")
        return True

    def upgrade(self, i):
        if self.over or not 0 <= i < len(UPGRADES) or self.upgrades[i] >= (1 if i == 2 else 2):
            return False
        cost = UPGRADES[i][1] * (1+self.upgrades[i])
        if self.budget < cost:
            self.notify("Not enough credits for upgrade.", "warn")
            return False
        self.budget -= cost
        self.upgrades[i] += 1
        self.notify(f"{UPGRADES[i][0]} upgraded to tier {self.upgrades[i]}.", "good")
        return True

    def start_event(self, event=None):
        if self.mode == "sandbox" and not self.sandbox_incidents: return
        event_pool = EVENTS[:max(1, min(7, self.level+1))]
        if self.mode == "incident": event_pool = EVENTS
        if self.mode == "sandbox": event_pool = self.sandbox.get("events", EVENTS)
        if self.mode == "career":
            event_pool = {4:("timeout",), 5:("lag","surge"), 6:("gateway","database"), 7:("liquidity","audit"), 8:EVENTS}.get(self.stage, ("gateway",))
        self.event = event or self.event_rng.choice(event_pool)
        self.incidents += 1
        self.audit_baseline = self.wrong + self.missed
        self.event_until = self.tick + (75 if self.mode == "incident" else 55)
        self.failover_until, self.down_lane = 0, None
        if self.event == "gateway": self.down_lane = self.event_rng.choice((Route.INSTANT, Route.STANDARD))
        elif self.event == "database": self.down_lane = Route.REVIEW
        if self.down_lane and self.upgrades[2]: self.event_until -= 15
        text = {
            "gateway": f"{self.down_lane.value if self.down_lane else ''} gateway DOWN. F activates backup.",
            "timeout": "API acknowledgement lost. C checks UNKNOWN; R retries safely.",
            "surge": "Peak traffic! More arrivals than usual.",
            "lag": "Consumer lag: standard processing slower.",
            "database": "Review datastore unavailable. F activates backup.",
            "liquidity": "Settlement liquidity constrained; standard processing slower.",
            "audit": "Audit wave: keep the routing log clean.",
        }[self.event]
        self.notify(text, "warn")

    def step(self):
        if self.over: return
        selected = self.selected
        self.tick += 1
        if self.event and self.tick >= self.event_until:
            self.recovered += 1
            if self.event == "audit" and self.wrong + self.missed == self.audit_baseline:
                self.score += 200
                self.budget += 50
                self.notify("Clean audit! +200 points and 50 credits.", "good")
            self.event, self.down_lane, self.failover_until = "", None, 0
            if self.message != "Clean audit! +200 points and 50 credits.":
                self.notify("Incident resolved. Normal operations resumed.", "good")
        if self.tick >= self.next_incident:
            if self.mode != "career" or self.stage >= 4: self.start_event()
            self.next_incident = self.tick + (130 if self.mode == "incident" else max(155, 235-self.level*7))
        for f in self.flights[:]:
            if self.tick >= f.due:
                self.flights.remove(f)
                p = f.payment
                if f.unknown:
                    if len(self.queue) >= self.queue_limit:
                        self.closed_ids.add(p.id)
                        self.penalty(f"#{p.reference}: status response queue overflow.", True)
                    else:
                        p.state = "UNKNOWN"
                        self.queue.insert(0,p)
                        self.selection += 1 if len(self.queue)>1 else 0
                        self.clamp()
                        self.notify(f"#{p.reference} outcome UNKNOWN. Select it and press C.", "warn")
                else:
                    self.finish(p, f.lane)
            elif self.tick >= f.payment.deadline:
                self.flights.remove(f)
                self.closed_ids.add(f.payment.id)
                self.penalty(f"#{f.payment.reference}: processing SLA missed.", True)
        for p in self.queue[:]:
            if p.state == "CHECK" and self.tick >= p.check_until:
                if p.outcome_settled:
                    self.queue.remove(p)
                    self.finish(p, p.route_used)
                    continue
                p.state = "RETRY"
                self.notify(f"#{p.reference} NOT SETTLED. Select and press R.", "good")
            if self.tick >= p.deadline:
                self.queue.remove(p)
                self.closed_ids.add(p.id)
                self.penalty(f"#{p.reference} expired (SLA missed).", True)
        self.clamp()
        if selected is not None and selected in self.queue:
            self.selection = self.queue.index(selected)
        if self.over:
            # At shift end, unresolved items are explicitly reported but are not errors.
            return
        if self.tick >= self.next_arrival:
            self.spawn()
            factor = .89 ** (self.level-1)
            if self.event == "surge": factor *= .64
            self.next_arrival = self.tick + max(7, int(self.interval*factor))

    def advance(self, seconds):
        if seconds < 0: raise ValueError("Time cannot be negative")
        self.remainder += seconds*TICKS
        steps = int(self.remainder + 1e-8)
        self.remainder = max(0, self.remainder - steps)
        for _ in range(steps):
            if self.over: break
            self.step()

    def auto_action(self):
        """A conservative tutorial/demo player: never bypass the routing rules."""
        if self.down_lane and self.failover_until <= self.tick:
            self.failover()
        # Prefer earliest deadline, not necessarily queue order.
        for p in sorted(self.queue, key=lambda x:x.deadline):
            self.selection = self.queue.index(p)
            if p.state == "UNKNOWN": return self.check()
            if p.state == "RETRY" and self.available(p.route_used): return self.retry()
            if p.state == "NEW" and self.available(p.route): return self.route(p.route)
        return False
