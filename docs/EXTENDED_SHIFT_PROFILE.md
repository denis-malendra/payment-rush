# Extended shift memory and timing

Survival was retired from new play in 2.4 and is available as historical records. The extended workload uses Standard Sandbox, the current endless mode. Survival coverage remains pending owner approval of Sandbox as a substitute or measurements from a revision that still supports Survival. A fixed seed of 42 drives generated arrivals and incidents, and the built-in auto player acts once per 100 ms simulated tick. The run passes 30 minutes at tick 18,000 and two hours at tick 72,000.

## Measurements

Linux, CPython 3.12.3 and Node.js 24.22.3. Memory is retained MiB after garbage collection. Durations are median and 95th percentile in microseconds over the last 1,000 ticks at each checkpoint, measured separately from Python allocation tracing.

| Measurement | 30 min before | 30 min after | 2 h before | 2 h after |
| --- | ---: | ---: | ---: | ---: |
| Python engine allocations (MiB) | 1.65 | 1.53 | 6.11 | 5.64 |
| Auto action + engine tick (µs p50 / p95) | 6.5 / 62.5 | 6.4 / 61.4 | 6.6 / 64.6 | 5.9 / 54.1 |
| Auto action + browser adapter tick and JSON frame (µs p50 / p95) | 374.8 / 488.6 | 367.1 / 490.6 | 372.6 / 493.0 | 361.4 / 475.7 |
| JavaScript event-handler replay heap (MiB) | 5.39 | 4.88 | 7.14 | 4.85 |
| JavaScript event-handler replay (µs p50 / p95) | 0.72 / 7.40 | 0.67 / 5.86 | 0.69 / 7.25 | 0.66 / 5.25 |
| JavaScript event keys retained | 5,597 | 0 | 22,822 | 0 |

Engine and adapter tick costs were broadly flat across the two checkpoints. Small timing differences are descriptive, with one run per measurement. The JavaScript numbers cover the actual event handler from `web/app.js` on identical, real `BrowserSession.frame()` output, using Node's V8 with DOM and audio effects stubbed. They exclude layout, rendering and Pyodide.

Full-browser measurements at both checkpoints are pending. The workspace has Playwright but lacks the pinned Pyodide 0.27.7 assets. System Chromium 158.0.8127.0 also timed out during a sandboxed blank-browser launch after its crash handler encountered an operating-system permission error.

On the current checkout, a separate Linux CPython 3.12.3 run started allocation tracing immediately after fixture construction. Timing runs were separate from tracing and sampled the last 1,000 ticks per checkpoint.

| Measurement | 30 min | 2 h |
| --- | ---: | ---: |
| Traced engine allocations after GC (MiB) | 0.97 | 3.39 |
| Auto action + engine tick (µs p50 / p95) | 2.36 / 25.53 | 2.35 / 25.48 |
| Auto action + adapter tick and JSON frame (µs p50 / p95) | 153.14 / 218.41 | 151.78 / 220.94 |

Retained engine allocations rose over the shift while both measured tick costs were stable within this run.

## Retention

At 30 minutes there were 1,481 original references, 1,793 closed IDs, 1,174 settled references and 101 detailed records. At two hours there were 6,115 originals, 7,282 closed IDs, 4,854 settled references and 102 detailed records. Both revisions produced the same totals, including 313 and 1,169 rejections, and 41 and 172 retries at the two checkpoints.

- The ordered reference list supports deterministically selecting repeat arrivals. Original metadata supports repeat evidence and exact Operations matching after a detailed record has been evicted. The closed IDs prevent completing the same request twice, and the settled-reference set prevents settlement under a different request ID. This history grows with shift activity and remains shift-scoped. Compact slotted identity and original metadata objects save about 481 KiB of traced allocations at two hours while preserving the underlying data. The rerun reproduced the history counts and stable tick costs, so it provides no basis for further pruning.
- The archive holds the latest 100 closed records plus live records and any pinned record. Fifteen consecutive expiry and recovery cycles on one pinned payment produce 31 events. The record now retains the latest 20 events and counts the 11 earlier events, preserving same-tick order even when more than 20 events share a single tick.
- `BrowserSession.frame()` drains numeric events in sequence during regular shifts. The JavaScript handler no longer holds a second copy of their keys. Clearing those keys in the earlier two-hour replay released about 2.11 MiB of V8 heap. Demo event-source switches and repeated session notices still use deduplication.

## Reproduce

From the source checkout, run the workload for each revision with `Game("sandbox", seed=42)`, using `TICKS` from `payment_rush.engine`. Call `game.auto_action()` then `game.advance(1 / TICKS)` 72,000 times with no wall-clock delay. Time each pair with `time.perf_counter_ns()`. For the memory run, enable `tracemalloc.start(8)` before the loop. At ticks 18,000 and 72,000, call `gc.collect()` and read the live bytes from `tracemalloc.get_traced_memory()[0]`.

For the adapter run, attach the seeded game to a `BrowserSession` in state `"game"` with `run_id = 1`. Replace each `game.advance(...)` with `session.tick(...)` and `session.frame()`. For the Node replay, write the returned frames as newline-delimited JSON outside the timing interval. Feed the same frames in order to the original and updated `handleEngineEvents` functions in a Node `vm` with reduced motion enabled and DOM, announcement and audio callbacks stubbed. Time only event handling with `process.hrtime.bigint()`. Launch Node with `--expose-gc` and use `global.gc()`, `process.memoryUsage().heapUsed` and `seenEventKeys.size` at the two checkpoints.

### Offline Chromium regression and profile

On an offline runner with Playwright, sandbox-capable Chromium and the local Pyodide 0.27.7 distribution, run the following from the source checkout. The profiler requires Chromium's sandbox, serves the built site and runtime assets from disk, and blocks other page requests. Pass a Chromium executable as the final argument to use a system installation.

```powershell
python scripts/build_web.py dist/web
python tests/test_ai_extended_shift_chromium.py | node - dist/web path/to/pyodide
```

The test runs seed 42 in the packaged Python engine at a controlled 10 Hz virtual clock. It renders every tick through the actual graphical snapshot path in a 1440 × 900 viewport. Warm-up batches contain 100 virtual ticks. The last 1,000 ticks before each checkpoint run in batches of 10, with a browser animation frame between batches. Each output JSON row reports the post-GC V8 heap, DOM node count, and WebAssembly linear memory capacity, along with p50/p95 for the synchronous auto action, tick, and snapshot and for animation-frame intervals during sampled batches. Linear memory capacity includes unused pages. Frame intervals reflect the accelerated workload and include opportunities for layout and paint. Sound output is muted for timing.

The profiler checks that the browser receives every numeric event in sequence, retains zero numeric keys, and requests one sound and announcement per confirmed disposition. Each interval must publish one of its own confirmed settlements in the polite live region. It checks the settlement's exact reference after the application debounce during warm-up, outside the timing samples.

The focused regression exercises the two checkpoints, tracks retry IDs and references, and checks both settlement guards after eviction. It also verifies the pinned timeline across repeated recoveries.

```sh
python -m unittest discover -s tests -p test_ai_extended_shift.py -v
```
