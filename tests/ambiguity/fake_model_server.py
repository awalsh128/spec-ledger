"""A stand-in for Anthropic's Messages API and OpenAI's Responses API, run inside a container
by the isolation checks. Never shipped.

It prints each request as one JSON line, and answers by the mode given as its argument: `reply` with a code
block, `tool` by asking for one tool call and then replying, or `hang` by never answering.
"""

import json
import sys
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PORT = 8000
REPLY = {"type": "text", "text": "```python\nx = 1\n```"}
TOOL_CALL = {"type": "tool_use", "id": "toolu_1", "name": "Bash", "input": {}}
MESSAGES, RESPONSES = "/v1/messages", "/v1/responses"
RESPONSES_REPLY = {
    "type": "message",
    "id": "msg_1",
    "role": "assistant",
    "content": [{"type": "output_text", "text": REPLY["text"]}],
}
RESPONSES_TOOL_CALL = {
    "type": "custom_tool_call",
    "id": "ctc_1",
    "call_id": "call_1",
    "name": "exec",
    "input": "text(1)",
}


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, format, *args):
        """Keep stderr quiet: the recorded requests are the log."""

    def do_HEAD(self):
        self._answer("application/json", b"")

    def do_GET(self):
        if self.headers.get("upgrade"):
            self.send_error(426)  # no WebSocket here: ask over plain HTTP
            return
        self._answer("application/json", b"{}")

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["content-length"])))
        print(json.dumps({"path": self.path, "body": body}), flush=True)
        path = self.path.partition("?")[0]
        if path not in (MESSAGES, RESPONSES):
            self._answer("application/json", b"{}")
            return
        if MODE == "hang":
            time.sleep(3600)
        if path == MESSAGES:
            asks_for_tool = MODE == "tool" and "tool_result" not in json.dumps(body["messages"])
            events = _events(body["model"], TOOL_CALL if asks_for_tool else REPLY)
        else:
            answered = any(item.get("type") == "custom_tool_call_output" for item in body["input"])
            asks_for_tool = MODE == "tool" and not answered
            events = _responses_events(RESPONSES_TOOL_CALL if asks_for_tool else RESPONSES_REPLY)
        stream = "".join(f"event: {event['type']}\ndata: {json.dumps(event)}\n\n" for event in events)
        self._answer("text/event-stream", stream.encode())

    def _answer(self, content_type, body):
        self.send_response(200)
        self.send_header("content-type", content_type)
        self.send_header("content-length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def _events(model, block):
    """One assistant message holding `block`, as the API streams it."""
    message = {
        "id": "msg_1",
        "type": "message",
        "role": "assistant",
        "model": model,
        "content": [],
        "stop_reason": None,
        "stop_sequence": None,
        "usage": {"input_tokens": 1, "output_tokens": 1},
    }
    if block["type"] == "text":
        start, delta, stop = {**block, "text": ""}, {"type": "text_delta", "text": block["text"]}, "end_turn"
    else:
        delta = {"type": "input_json_delta", "partial_json": '{"command": "id"}'}
        start, stop = block, "tool_use"
    return [
        {"type": "message_start", "message": message},
        {"type": "content_block_start", "index": 0, "content_block": start},
        {"type": "content_block_delta", "index": 0, "delta": delta},
        {"type": "content_block_stop", "index": 0},
        {
            "type": "message_delta",
            "delta": {"stop_reason": stop, "stop_sequence": None},
            "usage": {"output_tokens": 1},
        },
        {"type": "message_stop"},
    ]


def _responses_events(item):
    """One response holding `item`, as the API streams it."""
    usage = {"input_tokens": 1, "output_tokens": 1, "total_tokens": 2}
    return [
        {"type": "response.created", "response": {"id": "resp_1"}},
        {"type": "response.output_item.done", "output_index": 0, "item": item},
        {"type": "response.completed", "response": {"id": "resp_1", "output": [item], "usage": usage}},
    ]


if __name__ == "__main__":
    MODE = sys.argv[1]
    ThreadingHTTPServer(("", PORT), Handler).serve_forever()
