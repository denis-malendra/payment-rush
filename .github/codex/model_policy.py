"""Trusted developer model configuration and bounded per-request retry policy."""
import time

# These names are intentionally identical across the three projects.
DEFAULTS = {
    "AI_DEV_MAX_OUTPUT_TOKENS": (12000, 1000, 32000),
    "AI_DEV_RETRY_OUTPUT_TOKENS": (16000, 1000, 32000),
    "AI_MODEL_TIMEOUT_SECONDS": (240, 30, 600),
    "AI_MODEL_MAX_ATTEMPTS": (3, 1, 5),
    "AI_MODEL_JOB_TIMEOUT_MINUTES": (12, 3, 30),
    "AI_MODEL_TOTAL_DEADLINE_SECONDS": (600, 30, 1800),
    "AI_DEV_CONTEXT_CHARS": (120000, 60000, 150000),
}
RETRYABLE = {"timeout", "transport", "rate-limit", "server-error"}


def integer(environ, name):
    default, minimum, maximum = DEFAULTS[name]
    try:
        value = int(environ.get(name) or default)
    except (TypeError, ValueError):
        raise ValueError(f"{name} must be an integer") from None
    if not minimum <= value <= maximum:
        raise ValueError(f"{name} must be between {minimum} and {maximum}")
    return value


def settings(role, environ, qa_timeout):
    if role != "DEV":
        # QA is intentionally unaffected by the developer variables.
        return dict(initial=6000, retry=12000, timeout=qa_timeout, attempts=2,
                    deadline=2 * qa_timeout + 5, transport_retry=False, effort="medium")
    values = {name: integer(environ, name) for name in DEFAULTS}
    initial = values["AI_DEV_MAX_OUTPUT_TOKENS"]
    retry = values["AI_DEV_RETRY_OUTPUT_TOKENS"]
    if retry < initial:
        raise ValueError("AI_DEV_RETRY_OUTPUT_TOKENS must be at least AI_DEV_MAX_OUTPUT_TOKENS")
    effort = environ.get("AI_DEV_REASONING_EFFORT") or "medium"
    if effort not in {"low", "medium", "high"}:
        raise ValueError("AI_DEV_REASONING_EFFORT must be low, medium or high")
    # Keep one minute for setup/cleanup, bounded by the job timeout.
    deadline = min(values["AI_MODEL_TOTAL_DEADLINE_SECONDS"],
                   60 * (values["AI_MODEL_JOB_TIMEOUT_MINUTES"] - 1))
    return dict(initial=initial, retry=retry, timeout=values["AI_MODEL_TIMEOUT_SECONDS"],
                attempts=values["AI_MODEL_MAX_ATTEMPTS"], deadline=deadline,
                transport_retry=True, effort=effort, context=values["AI_DEV_CONTEXT_CHARS"])


class RetryPlan:
    def __init__(self, config):
        self.config = config
        self.end = time.monotonic() + config["deadline"]
        self.budget = config["initial"]
        self.attempt = 0

    def remaining(self):
        return max(0, self.end - time.monotonic())

    def begin(self):
        if self.attempt >= self.config["attempts"] or self.remaining() <= 0:
            raise TimeoutError("Model retry deadline exceeded")
        self.attempt += 1
        return min(self.config["timeout"], self.remaining())

    def retry_after(self, reason):
        if self.attempt >= self.config["attempts"]:
            return False
        if reason == "max_output_tokens" and self.budget < self.config["retry"]:
            self.budget = self.config["retry"]
            delay = 0
        elif self.config["transport_retry"] and reason in RETRYABLE:
            delay = min(8, 2 ** self.attempt)
        else:
            return False
        if self.remaining() <= delay:
            return False
        print(f"Retrying model request: reason={reason}, next budget={self.budget}, "
              f"attempt={self.attempt + 1}/{self.config['attempts']}, delay={delay}s", flush=True)
        if delay:
            time.sleep(delay)
        return True
