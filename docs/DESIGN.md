# Game design and architecture

## Product intent

An approachable terminal arcade with meaningful trade-offs inspired by payment operations, not a replica of any bank or real-world system. A 90-second shift is the main onboarding loop. Career introduces mechanics gradually; Sandbox enables safe practice.

## State model

A new request is classified in priority order repeat > risk > urgent > regular, then dispatched.
Routing lanes have cooldowns and asynchronous transit time. A dropped acknowledgement moves the request to UNKNOWN; a status query with finite delay confirms settlement or marks RETRY. A retry preserves the Payment instance and reference. Terminal completion is guarded by request ID and settled reference. Repeat references may be rejected but never settle a second time.
An in-flight payment can miss its deadline. Virtual time pauses for shops, help, audit, resizing and player pause. A long wall-clock stall is capped per frame so machine suspend cannot wipe out a shift.

The game uses a 10 Hz deterministic, single-threaded engine. Arrival RNG, event RNG and per-payment outcome RNG are separate, keeping deterministic daily arrival/event sequences independent of routing decisions (until a player loses). UI renders virtual time rather than changing the rules.

## Modules

- engine.py: payments, queues, flights, events, SLA, routing, upgrades, scoring and mode rules.
- terminal.py: POSIX cbreak/select or Windows console + nonblocking msvcrt, ANSI alternate-screen rendering and teardown.
- ui.py: ASCII-safe screens and colors; text remains meaningful without color.
- storage.py: validated local profile, atomic file replacement, v0.1 score migration, achievements.
- __main__.py: CLI, virtual clock, keyboard state, menu overlays, demo, daily seeds.
- scripts/: portable zipapp and native archive/checksum builders.
- tests/: unit, simulation, sizing and actual POSIX PTY smoke tests.

## Simplifications

Risk is a plainly marked fictional flag, repeated references are explicitly identified, and credits are not money. No real fraud model, balances, ledger, AML decision, bank connectivity, Kafka client, or operational security control. Review is a terminal disposition rather than a real investigation. Consumer lag is expressed as increased processing time. Liquidity is represented as slower settlement. Failover is a simplified scoring choice. References are kept in-memory for a run; no real user data is accepted.

## Roadmap beyond 1.0

More event chains, local challenge import enhancements, controller support, optional online services with a separate security/privacy design. Multiplayer and internet leaderboards are not needed for the offline release.
