"""Every test talks to a fake service on this PC. Nothing here can reach a real one or cost money."""
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from epub_recommender.common import llm
from epub_recommender.common.llm import GeminiProvider, LLMError, OpenAIProvider, Usage, ask

SCHEMA = {"type": "object", "properties": {"humor": {"type": "integer", "enum": [0, 1, 2, 3]}},
          "required": ["humor"], "additionalProperties": False}


class FakeService:
    def __init__(self):
        self.replies, self.requests = [], []
        fake = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                fake.requests.append((self.path, dict(self.headers), body))
                status, reply = fake.replies.pop(0)
                data = json.dumps(reply).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.send_header("Retry-After-Ms", "1")
                self.end_headers()
                self.wfile.write(data)

            def log_message(self, *args):
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_port}"
        threading.Thread(target=self.server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True).start()


def openai_reply(text):
    return 200, {"id": "x", "object": "chat.completion", "created": 0, "model": "m",
                 "choices": [{"index": 0, "finish_reason": "stop", "message": {"role": "assistant", "content": text}}],
                 "usage": {"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15}}


def gemini_reply(text):
    return 200, {"candidates": [{"content": {"role": "model", "parts": [{"text": text}]}, "finishReason": "STOP"}],
                 "usageMetadata": {"promptTokenCount": 10, "candidatesTokenCount": 3, "thoughtsTokenCount": 2}}


@pytest.fixture(scope="module")
def running_service():
    fake = FakeService()
    yield fake
    fake.server.shutdown()
    fake.server.server_close()


@pytest.fixture
def service(running_service):
    running_service.replies, running_service.requests = [], []
    return running_service


@pytest.fixture(scope="module", params=["openai", "gemini"])
def kind(request):
    return request.param


@pytest.fixture(scope="module")
def provider(kind, running_service):  # shared, because the libraries are slow to set up
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(llm, "TRIES", 1)
        return (OpenAIProvider if kind == "openai" else GeminiProvider)("synthetic-key", "test-model", running_service.url)


@pytest.fixture
def reply(kind):
    return openai_reply if kind == "openai" else gemini_reply


def test_valid_answer_is_returned_with_its_token_count(provider, service, reply):
    service.replies = [reply('{"humor": 2}')]
    answer = ask(provider, "Rate it.", "Quiet", SCHEMA)
    assert (answer.data, answer.usage) == ({"humor": 2}, Usage(10, 5))


def test_request_demands_the_schema_and_offers_no_tools(provider, service, reply, kind):
    service.replies = [reply('{"humor": 2}')]
    ask(provider, "Rate it.", "Quiet", SCHEMA)
    [(path, _, body)] = service.requests
    if kind == "openai":
        assert body["response_format"]["json_schema"]["strict"] is True
        assert body["response_format"]["json_schema"]["schema"] == SCHEMA
    else:
        assert "test-model:generateContent" in path
        assert body["generationConfig"]["responseMimeType"] == "application/json"
        assert body["generationConfig"]["responseJsonSchema"] == SCHEMA
    assert "tools" not in body and "synthetic-key" not in path + json.dumps(body)


@pytest.mark.parametrize("bad", ["", "not json", '{"humor": 9}', '{"humor": 1, "extra": 1}', "[]"])
def test_answer_off_the_schema_is_asked_for_once_more_and_both_are_counted(provider, service, reply, bad):
    service.replies = [reply(bad), reply('{"humor": 1}')]
    answer = ask(provider, "Rate it.", "Quiet", SCHEMA)
    assert (answer.data, answer.usage) == ({"humor": 1}, Usage(20, 10))


def test_two_bad_answers_are_refused_but_still_counted(provider, service, reply):
    service.replies = [reply("my private answer")] * 2
    with pytest.raises(LLMError) as error:
        ask(provider, "Rate it.", "Quiet", SCHEMA)
    assert error.value.usage == Usage(20, 10)
    assert "private" not in str(error.value)


@pytest.mark.parametrize(("status", "message"), [(401, "set-key (openai|gemini)"), (429, "too many questions"), (500, "problem")])
def test_service_errors_are_plain_and_never_repeat_the_prompt(provider, service, status, message):
    service.replies = [(status, {"error": {"message": "You sent: my private prompt", "code": status}})]
    with pytest.raises(LLMError, match=message) as error:
        ask(provider, "Rate it.", "my private prompt", SCHEMA)
    assert "private" not in str(error.value)
    assert error.value.__suppress_context__  # so a logged traceback leaves the original error out


def test_used_up_credit_is_not_called_too_many_questions(monkeypatch, service):
    monkeypatch.setattr(llm, "TRIES", 1)
    service.replies = [(429, {"error": {"message": "x", "type": "insufficient_quota", "code": "credit_balance_exhausted"}})]
    with pytest.raises(LLMError, match="OpenAI credit has run out"):
        ask(OpenAIProvider("synthetic-key", "test-model", service.url), "Rate it.", "Quiet", SCHEMA)


def test_tokens_from_a_bad_answer_are_kept_when_the_next_try_fails(provider, service, reply):
    service.replies = [reply("bad"), (500, {})]
    with pytest.raises(LLMError) as error:
        ask(provider, "Rate it.", "Quiet", SCHEMA)
    assert error.value.usage == Usage(10, 5)


def test_absurdly_nested_answer_does_not_crash_the_app(provider, service, reply):
    service.replies = [reply("[" * 100_000)] * 2
    with pytest.raises(LLMError):
        ask(provider, "Rate it.", "Quiet", SCHEMA)


def test_busy_service_is_tried_again(service):
    service.replies = [(503, {}), openai_reply('{"humor": 2}')]
    answer = ask(OpenAIProvider("synthetic-key", "test-model", service.url), "Rate it.", "Quiet", SCHEMA)
    assert answer.data == {"humor": 2} and len(service.requests) == 2


def test_options_go_with_every_openai_question(service):
    service.replies = [openai_reply('{"humor": 2}')]
    ask(OpenAIProvider("synthetic-key", "test-model", service.url, max_completion_tokens=9), "Rate it.", "Quiet", SCHEMA)
    assert service.requests[0][2]["max_completion_tokens"] == 9


def test_a_retired_model_is_explained(provider, service):
    service.replies = [(404, {"error": {"message": "gone", "code": 404}})]
    with pytest.raises(LLMError, match="retired") as error:
        ask(provider, "Rate it.", "Quiet", SCHEMA)
    assert not error.value.may_be_billed


def test_a_lost_connection_may_still_be_billed(monkeypatch):
    monkeypatch.setattr(llm, "TRIES", 1)
    with pytest.raises(LLMError, match="couldn't reach OpenAI") as error:
        ask(OpenAIProvider("synthetic-key", "test-model", "http://127.0.0.1:9"), "Rate it.", "Quiet", SCHEMA)
    assert error.value.may_be_billed


def test_ai_turned_off_makes_no_request():
    with pytest.raises(LLMError, match="turned off"):
        ask(llm.connect("none", "", ""), "Rate it.", "Quiet", SCHEMA)


@pytest.mark.parametrize(("make", "address"), [(OpenAIProvider, "https://api.openai.com/v1/"),
                                               (GeminiProvider, "https://generativelanguage.googleapis.com/")])
def test_no_environment_setting_can_send_the_key_to_another_address(monkeypatch, service, make, address):
    for name in ("OPENAI_BASE_URL", "GOOGLE_GEMINI_BASE_URL", "HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY"):
        monkeypatch.setenv(name, service.url)
    monkeypatch.setattr(llm, "TRIES", 1)
    client = make("synthetic-key", "test-model").client
    assert str(client.base_url if make is OpenAIProvider else client._api_client._http_options.base_url) == address
    with pytest.raises(LLMError):  # there is no such service, and the proxy isn't asked
        ask(make("synthetic-key", "test-model", "http://service.invalid"), "Rate it.", "Quiet", SCHEMA)
    assert service.requests == []
