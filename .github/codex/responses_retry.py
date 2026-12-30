"""Loopback upstream for the Codex Action Responses API proxy."""

import json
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
BUDGETS = (6000, 12000)
FAILURES = {
    "max_output_tokens": "model output token limit",
    "content_filter": "model content filter",
    "server_error": "model server error",
    "rate_limit_exceeded": "model rate limit",
}


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def response_events(upstream, spool, streaming):
    if not streaming:
        data = upstream.read()
        spool.write(data)
        return json.loads(data)

    result = {}
    for line in upstream:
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
    return result


def exchange(payload, headers, spool, ready, status_file):
    opener = build_opener(NoRedirect())
    streaming = payload.get("stream") is True
    for budget in BUDGETS:
        payload["max_output_tokens"] = budget
        request = Request(UPSTREAM, data=json.dumps(payload).encode(), headers=headers)
        try:
            upstream = opener.open(request, timeout=180)
        except HTTPError as error:
            with error:
                reason = "model rate limit" if error.code == 429 else "model response did not complete"
                if error.code >= 500:
                    reason = "model server error"
                status_file.write_text(reason)
                print(f"Responses API HTTP status {error.code}, budget {budget}", flush=True)
                if streaming and budget == BUDGETS[1]:
                    # The client already received the stream headers.
                    event = {"type": "error", "message": reason}
                    spool.write(f"data: {json.dumps(event)}\n\n".encode())
                else:
                    ready.put((error.code, error.headers.get("Content-Type"), False))
                    spool.write(error.read())
            return
        with upstream:
            if budget == BUDGETS[0] and streaming:
                ready.put((upstream.status, "text/event-stream", True))
            result = response_events(upstream, spool, streaming)

        status = result.get("status")
        reason = (result.get("incomplete_details") or {}).get("reason") or (
            result.get("error") or {}
        ).get("code")
        usage = result.get("usage") or {}
        print(json.dumps({
            "status": status, "reason": reason if reason in FAILURES else None,
            "budget": budget, "input_tokens": usage.get("input_tokens"),
            "output_tokens": usage.get("output_tokens"),
            "reasoning_tokens": (usage.get("output_tokens_details") or {}).get("reasoning_tokens"),
        }), flush=True)
        if status == "incomplete" and reason == "max_output_tokens" and budget == BUDGETS[0]:
            print("Retrying once with a 12000-token output budget", flush=True)
            spool.seek(0)
            spool.truncate()
            continue
        if status != "completed":
            status_file.write_text(FAILURES.get(reason, "model response did not complete"))
        if not streaming:
            ready.put((upstream.status, upstream.headers.get("Content-Type"), False))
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
                    exchange(payload, headers, spool, ready, self.server.status_file)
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
    with ThreadingHTTPServer(("127.0.0.1", 0), ResponsesHandler) as server:
        server.status_file = directory / "failure"
        (directory / "endpoint").write_text(f"http://127.0.0.1:{server.server_port}/v1/responses")
        server.serve_forever()


if __name__ == "__main__":
    main()
