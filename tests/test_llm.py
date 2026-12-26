import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from bugwitness import llm


@pytest.fixture
def server(monkeypatch):
    monkeypatch.setattr(llm.time, "sleep", lambda s: None)
    monkeypatch.setenv("NO_PROXY", "127.0.0.1")
    monkeypatch.setenv("TEST_KEY", "k")
    state = {"codes": [], "requests": []}

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            state["requests"].append((self.path, self.headers["Authorization"], json.loads(
                self.rfile.read(int(self.headers["Content-Length"])))))
            code = state["codes"].pop(0) if state["codes"] else 200
            self.send_response(code)
            self.end_headers()
            if code == 401:
                self.wfile.write(state["error"].encode())
                return
            self.wfile.write(json.dumps({"choices": [{"message": {"role": "assistant", "content": "hi"}}],
                                         "usage": {"prompt_tokens": 5, "completion_tokens": 1}}).encode())

        def log_message(self, *args):
            pass
    http = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=http.serve_forever, daemon=True).start()
    state["config"] = {"base_url": f"http://127.0.0.1:{http.server_port}/v1", "key_env": "TEST_KEY",
                       "model": "m", "extra_body": {"thinking": {"type": "disabled"}}}
    yield state
    http.shutdown()


def test_retries_when_rate_limited(server):
    server["codes"] = [429, 503]
    reply = llm.ChatModel("m", server["config"]).complete([{"role": "user", "content": "x"}], [])
    assert reply.message["content"] == "hi" and len(server["requests"]) == 3
    path, auth, body = server["requests"][-1]
    assert path == "/v1/chat/completions" and auth == "Bearer k"
    assert body["thinking"] == {"type": "disabled"}


def test_bad_request_is_not_retried(server):
    server["codes"] = [400]
    with pytest.raises(llm.LLMError, match="HTTP 400"):
        llm.ChatModel("m", server["config"]).complete([], [])
    assert len(server["requests"]) == 1


def test_missing_key(monkeypatch):
    monkeypatch.delenv("NOPE", raising=False)
    with pytest.raises(llm.LLMError, match="NOPE"):
        llm.ChatModel("m", {"key_env": "NOPE"})


def test_dotenv(tmp_path, monkeypatch):
    monkeypatch.delenv("BW_A", raising=False)
    (tmp_path / ".env").write_text("# note\nBW_A='1'\nBW_EMPTY=\n")
    llm.load_dotenv(tmp_path / ".env")
    assert llm.os.environ.pop("BW_A") == "1"


def test_connection_cut_while_reading_is_retried(server, monkeypatch):
    real, calls = llm.urllib.request.urlopen, []

    def flaky(*args, **kwargs):
        calls.append(1)
        if len(calls) == 1:
            raise llm.http.client.IncompleteRead(b"")
        if len(calls) == 2:
            raise llm.ssl.SSLError("record layer failure")
        return real(*args, **kwargs)
    monkeypatch.setattr(llm.urllib.request, "urlopen", flaky)
    assert llm.ChatModel("m", server["config"]).complete([], []).message["content"] == "hi"


def test_error_text_never_contains_the_key(server, monkeypatch):
    monkeypatch.setenv("TEST_KEY", "sk-abcdefgh12345678")
    server["codes"], server["error"] = [401], "Your api key: ****5678 is invalid (sk-abcdefgh12345678)"
    with pytest.raises(llm.LLMError) as info:
        llm.ChatModel("m", server["config"]).complete([], [])
    assert "HTTP 401" in str(info.value) and "5678" not in str(info.value)
