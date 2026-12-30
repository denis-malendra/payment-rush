import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from queue import Queue
from unittest.mock import patch

from responses_retry import exchange, policy
from urllib.error import HTTPError


class FakeStream(io.BytesIO):
    status = 200
    headers = {"Content-Type": "text/event-stream"}


def response(status, reason=None):
    result = {"status": status, "usage": {"output_tokens": 15}}
    if reason:
        result["incomplete_details"] = {"reason": reason}
    event = {"type": f"response.{status}", "response": result}
    return b"data: " + json.dumps(event).encode() + b"\n\n"


class ResponsesRetryTest(unittest.TestCase):
    def check_exchange(self, responses, budgets, failure=None):
        with tempfile.TemporaryDirectory() as directory:
            status = Path(directory) / "failure"
            ready = Queue()
            spool = io.BytesIO()
            diagnostics = io.StringIO()
            with patch("responses_retry.build_opener") as opener, redirect_stdout(diagnostics):
                send = opener.return_value.open
                send.side_effect = [FakeStream(body) for body in responses]
                exchange({"stream": True}, {}, spool, ready, status)

            self.assertEqual(
                [json.loads(call.args[0].data)["max_output_tokens"] for call in send.call_args_list],
                budgets,
            )
            self.assertEqual(spool.getvalue(), responses[-1])
            self.assertEqual(ready.get_nowait(), (200, "text/event-stream", True))
            self.assertTrue(ready.empty())
            self.assertEqual(status.read_text() if status.exists() else None, failure)
            self.assertEqual(diagnostics.getvalue().count('"output_tokens": 15'), len(budgets))

    def test_completed(self):
        self.check_exchange([response("completed")], [6000])

    def test_retries_token_limit(self):
        self.check_exchange(
            [response("incomplete", "max_output_tokens"), response("completed")],
            [6000, 12000],
        )

    def test_reports_repeated_token_limit(self):
        capped = response("incomplete", "max_output_tokens")
        self.check_exchange([capped, capped], [6000, 12000], "model output token limit")

    def test_developer_retries_timeout_and_discards_incomplete_output(self):
        with tempfile.TemporaryDirectory() as directory:
            status = Path(directory) / "failure"
            ready = Queue()
            spool = io.BytesIO()
            config = policy["settings"]("DEV", {}, 180)
            truncated = response("incomplete", "max_output_tokens")
            completed = response("completed")
            with patch("responses_retry.build_opener") as opener, patch("time.sleep"):
                send = opener.return_value.open
                send.side_effect = [FakeStream(truncated), TimeoutError("sensitive"), FakeStream(completed)]
                exchange({"stream": True}, {}, spool, ready, status, config)
                self.assertEqual([json.loads(call.args[0].data)["max_output_tokens"] for call in send.call_args_list],
                                 [12000, 16000, 16000])
                self.assertEqual([call.kwargs["timeout"] for call in send.call_args_list], [240] * 3)
            self.assertEqual(spool.getvalue(), completed)
            self.assertEqual(ready.get_nowait(), (200, "text/event-stream", True))
            self.assertTrue(ready.empty())
            self.assertFalse(status.exists())

    def test_developer_retries_429_and_503_but_not_401(self):
        with tempfile.TemporaryDirectory() as directory:
            status = Path(directory) / "failure"
            config = policy["settings"]("DEV", {}, 180)
            for codes, expected, last in [([429, 503], 3, None), ([401], 1, "model request failed")]:
                with self.subTest(codes=codes), patch("responses_retry.build_opener") as opener, patch("time.sleep"):
                    ready, spool = Queue(), io.BytesIO()
                    send = opener.return_value.open
                    send.side_effect = [HTTPError("https://example.invalid", code, "", {}, io.BytesIO(b"private"))
                                        for code in codes] + [FakeStream(response("completed"))]
                    exchange({"stream": True}, {}, spool, ready, status, config)
                    self.assertEqual(send.call_count, expected)
                    self.assertEqual(status.read_text() if status.exists() else None, last)
                    self.assertNotIn(b"private", spool.getvalue())
                    self.assertEqual(ready.get_nowait(), (200, "text/event-stream", True))
                    self.assertTrue(ready.empty())

    def test_does_not_retry_content_filter(self):
        self.check_exchange(
            [response("incomplete", "content_filter")], [6000], "model content filter"
        )


if __name__ == "__main__":
    unittest.main()
