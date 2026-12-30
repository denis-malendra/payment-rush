"""Loopback upstream for the Codex Action Responses API proxy."""

import json
import os
import runpy
import sys
import threading
from http.client import HTTPException
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from queue import Empty, Queue
from tempfile import SpooledTemporaryFile
from urllib.error import HTTPError
from urllib.request import HTTPRedirectHandler, Request, build_opener

UPSTREAM = "https://api.openai.com/v1/responses"
policy = runpy.run_path(str(Path(__file__).with_name("model_policy.py")))
FAILURES = {
    "max_output_tokens": "model output token limit",
    "content_filter": "model content filter",
    "server_error": "model server error",
    "rate_limit_exceeded": "model rate limit",
}


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def response_events(upstream, spool, streaming, plan):
    if not streaming:
        data = upstream.read()
        if plan.remaining() <= 0:
            raise TimeoutError("Model retry deadline exceeded")
        spool.write(data)
        return json.loads(data)

    result = {}
    for line in upstream:
        if plan.remaining() <= 0:
            raise TimeoutError("Model retry deadline exceeded")
        spool.write(line)
        if not line.startswith(b"data:"):
            continue
        data = line[5:].strip()
        if not data or data == b"[DONE]":
            continue
        event = json.loads(data)
        if event.get("type") in {"response.completed", "response.incomplete", "response.failed"}:
            result = event["response"]
        elif event.get("type") == "error":
            result = {"status": "failed", "error": event}
    if not result:
        raise OSError("Upstream stream ended without a terminal response")
    return result


def exchange(payload, headers, spool, ready, status_file, config=None):
    opener = build_opener(NoRedirect())
    streaming = payload.get("stream") is True
    config = config or policy["settings"](os.environ.get("AI_MODEL_ROLE", "QA"), os.environ, 180)
    plan = policy["RetryPlan"](config)
    sent_headers = False

    def clear():
        spool.seek(0)
        spool.truncate()

    def failure(reason, status=502):
        status_file.write_text(reason)
        clear()
        if sent_headers:
            event = {"type": "error", "message": reason}
            spool.write(f"data: {json.dumps(event)}\n\n".encode())
        else:
            ready.put((status, "application/json", False))
            spool.write(json.dumps({"error": {"message": reason}}).encode())

    # Keep the Codex client alive while upstream requests are retried. Never
    # forward partial output: the only visible stream is the terminal attempt.
    if streaming and config["transport_retry"]:
        ready.put((200, "text/event-stream", True))
        sent_headers = True

    while True:
        clear()
        payload["max_output_tokens"] = plan.budget
        request = Request(UPSTREAM, data=json.dumps(payload).encode(), headers=headers)
        try:
            timeout = plan.begin()
            with opener.open(request, timeout=timeout) as upstream:
                if streaming and not sent_headers:
                    ready.put((upstream.status, "text/event-stream", True))
                    sent_headers = True
                result = response_events(upstream, spool, streaming, plan)
                response_status = upstream.status
                content_type = upstream.headers.get("Content-Type")
            if plan.remaining() <= 0:
                raise TimeoutError("Model retry deadline exceeded")
        except HTTPError as error:
            with error:
                status = error.code
            category = "rate-limit" if status == 429 else "server-error" if 500 <= status < 600 else "http"
            print(f"Responses API HTTP status {status}, budget {plan.budget}", flush=True)
            if plan.retry_after(category):
                continue
            failure({"rate-limit": "model rate limit", "server-error": "model server error"}.get(
                category, "model request failed"), status)
            return
        except (OSError, HTTPException) as error:
            category = ("timeout" if isinstance(error, TimeoutError) or
                        isinstance(getattr(error, "reason", None), TimeoutError) else "transport")
            print(f"Responses API category={category}, detail={type(error).__name__}", flush=True)
            if plan.retry_after(category):
                continue
            failure("model request timeout" if category == "timeout" else "model connection failure",
                    504 if category == "timeout" else 502)
            return
        except (ValueError, KeyError) as error:
            print(f"Responses API invalid response ({type(error).__name__})", flush=True)
            failure("model invalid response")
            return

        status = result.get("status")
        reason = (result.get("incomplete_details") or {}).get("reason") or (
            result.get("error") or {}
        ).get("code")
        usage = result.get("usage") or {}
        print(json.dumps({
            "status": status, "reason": reason if reason in FAILURES else None,
            "attempt": plan.attempt, "budget": plan.budget,
            "total_tokens": usage.get("total_tokens"),
            "input_tokens": usage.get("input_tokens"),
            "output_tokens": usage.get("output_tokens"),
            "reasoning_tokens": (usage.get("output_tokens_details") or {}).get("reasoning_tokens"),
        }), flush=True)
        if status != "completed":
            retry_reason = {"server_error": "server-error",
                            "rate_limit_exceeded": "rate-limit"}.get(reason, reason)
            if (reason != "max_output_tokens" or status == "incomplete") and plan.retry_after(retry_reason):
                continue
            status_file.write_text(FAILURES.get(reason, "model response did not complete"))
        if not sent_headers:
            ready.put((response_status, content_type, False))
        return


class ResponsesHandler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_POST(self):
        if self.path not in {"/responses", "/v1/responses"}:
            self.send_error(404)
            return
        authorization = self.headers.get("Authorization", "")
        if not authorization.startswith("Bearer "):
            self.send_error(401)
            return
        try:
            length = int(self.headers["Content-Length"])
            if not 0 < length <= 32 * 1024 * 1024:
                raise ValueError
            payload = json.loads(self.rfile.read(length))
            if not isinstance(payload, dict):
                raise ValueError
        except (TypeError, ValueError):
            self.send_error(400)
            return

        headers = {"Authorization": authorization, "Content-Type": "application/json"}
        for name in ("OpenAI-Beta", "OpenAI-Organization", "OpenAI-Project", "User-Agent"):
            if value := self.headers.get(name):
                headers[name] = value
        ready = Queue()
        with SpooledTemporaryFile(max_size=1024 * 1024) as spool:
            def receive():
                try:
                    exchange(payload, headers, spool, ready, self.server.status_file, self.server.config)
                except (OSError, HTTPException, ValueError, KeyError) as error:
                    self.server.status_file.write_text("model response did not complete")
                    print(f"Responses API relay failed ({type(error).__name__})", flush=True)
                    spool.seek(0)
                    spool.truncate()
                    if payload.get("stream") is True:
                        spool.write(b'data: {"type":"error","message":"Model response did not complete"}\n\n')
                    ready.put((502, "text/plain", False))
                finally:
                    ready.put(None)

            worker = threading.Thread(target=receive, daemon=True)
            worker.start()
            try:
                reply = ready.get()
                if reply is None:
                    self.send_error(502)
                    return
                status, content_type, keepalive = reply
                self.send_response(status)
                self.send_header("Content-Type", content_type or "application/octet-stream")
                self.end_headers()
                while keepalive:
                    try:
                        if ready.get(timeout=10) is None:
                            break
                    except Empty:
                        self.wfile.write(b": waiting for upstream response\n\n")
                worker.join()
                spool.seek(0)
                while chunk := spool.read(65536):
                    self.wfile.write(chunk)
            finally:
                worker.join()


def main():
    directory = Path(sys.argv[1])
    sys.stdout = (directory / "diagnostics").open("a", buffering=1)
    config = policy["settings"](os.environ.get("AI_MODEL_ROLE", "QA"), os.environ, 180)
    with ThreadingHTTPServer(("127.0.0.1", 0), ResponsesHandler) as server:
        server.status_file = directory / "failure"
        server.config = config
        (directory / "endpoint").write_text(f"http://127.0.0.1:{server.server_port}/v1/responses")
        server.serve_forever()


if __name__ == "__main__":
    main()
