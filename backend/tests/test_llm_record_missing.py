"""The record-missing mode: a recorded answer replays, a new request is sent and saved."""

import httpx
import httpx2

from app.llm.recording import Cassette, record_missing_transport, request_key, requests_sent
from app.settings import Settings

BODY = {"model": "m", "messages": [{"role": "user", "content": "q"}]}
ANSWER = {"choices": [{"message": {"content": "ok"}}], "usage": {"cost": 0.0001}}


class Provider:
    def __init__(self, status: int = 200) -> None:
        self.status, self.sent = status, 0

    def handler(self, request):
        self.sent += 1
        return httpx.Response(self.status, json=ANSWER)


def client(cassette: Cassette, provider: Provider) -> httpx.Client:
    inner = httpx.MockTransport(provider.handler)
    return httpx.Client(transport=record_missing_transport(cassette, inner))


def test_a_new_request_is_sent_and_saved_and_the_next_one_replays(tmp_path):
    cassette, provider = Cassette(tmp_path), Provider()
    http = client(cassette, provider)
    assert http.post("https://x/v1/chat", json=BODY).json() == ANSWER
    assert http.post("https://x/v1/chat", json=BODY).json() == ANSWER
    assert provider.sent == 1
    assert cassette.get(request_key(BODY)) is not None
    fresh = Provider()  # a later run, with the answer already on disk, sends nothing
    client(Cassette(tmp_path), fresh).post("https://x/v1/chat", json=BODY)
    assert fresh.sent == 0


def test_an_error_answer_is_not_saved_so_the_next_run_asks_again(tmp_path):
    cassette, provider = Cassette(tmp_path), Provider(status=429)
    http = client(cassette, provider)
    assert http.post("https://x/v1/chat", json=BODY).status_code == 429
    assert cassette.get(request_key(BODY)) is None
    http.post("https://x/v1/chat", json=BODY)
    assert provider.sent == 2


def test_it_works_on_the_anthropic_client_flavour(tmp_path):
    cassette, sent = Cassette(tmp_path), []

    def handler(request):
        sent.append(1)
        return httpx2.Response(200, json=ANSWER)

    transport = record_missing_transport(cassette, httpx2.MockTransport(handler), httpx2)
    http = httpx2.Client(transport=transport)
    for _ in range(2):
        assert http.post("https://x/v1/messages", json=BODY).json() == ANSWER
    assert len(sent) == 1


def test_the_sent_count_goes_up_for_a_request_that_left_whatever_the_answer(tmp_path):
    before = requests_sent()
    ok, bad = Provider(), Provider(status=429)
    for provider, body in ((ok, BODY), (ok, BODY), (bad, {**BODY, "model": "n"})):
        client(Cassette(tmp_path), provider).post("https://x/v1/chat", json=body)  # 2nd replays
    assert requests_sent() - before == 2


def test_settings_accept_the_mode():
    assert Settings(_env_file=None, model_mode="record_missing").model_mode == "record_missing"
