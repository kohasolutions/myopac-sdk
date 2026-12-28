from __future__ import annotations

import asyncio
import json
import threading
from collections.abc import Callable, Iterator
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import httpx
import pytest

import kohasolutions as sdk

CASES: dict[str, Any] = json.loads(
    (Path(__file__).parents[2] / "spec" / "cases.json").read_text(encoding="utf-8")
)
SECRET = "mcs_very_secret"
Answer = Callable[[httpx.Request, int], httpx.Response]


class Server:
    """Answers from a function, and remembers what it was asked."""

    def __init__(self, answer: Answer, token: Callable[[], httpx.Response] | None = None) -> None:
        self.answer, self.token = answer, token
        self.calls: list[httpx.Request] = []
        self.tokens = 0

    def __call__(self, request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/v1/oauth/token":
            self.tokens += 1
            if self.token:
                return self.token()
            body = {"access_token": f"mct_{self.tokens}", "expires_in": 3600}
            return httpx.Response(200, json=body)
        self.calls.append(request)
        return self.answer(request, len(self.calls))

    def client(self, **options: Any) -> sdk.Client:
        http = httpx.Client(transport=httpx.MockTransport(self))
        return sdk.Client("https://lib.example.org", "mcl_1", SECRET, http_client=http, **options)

    def async_client(self, **options: Any) -> sdk.AsyncClient:
        async def handle(request: httpx.Request) -> httpx.Response:
            await asyncio.sleep(0)
            return self(request)

        http = httpx.AsyncClient(transport=httpx.MockTransport(handle))
        return sdk.AsyncClient(
            "https://lib.example.org", "mcl_1", SECRET, http_client=http, **options
        )


def ok(body: object, status: int = 200, headers: dict[str, str] | None = None) -> httpx.Response:
    sent = {"x-request-id": "req_test", **(headers or {})}
    return httpx.Response(status, json=body, headers=sent)


def page(items: list[Any], total: int | None = None) -> httpx.Response:
    return ok(items, 200, {"x-total-count": str(len(items) if total is None else total)})


def refusal(status: int, code: str, headers: dict[str, str] | None = None) -> httpx.Response:
    return ok({"error": "No", "error_code": code}, status, headers)


@pytest.fixture(autouse=True)
def waits(monkeypatch: pytest.MonkeyPatch) -> Iterator[list[float]]:
    slept: list[float] = []
    monkeypatch.setattr("kohasolutions._transport.time.sleep", slept.append)
    yield slept


def patrons(count: int, first: int = 1) -> list[dict[str, Any]]:
    return [{**CASES["patron"], "patron_id": first + n} for n in range(count)]


def test_reads_a_record_with_real_dates_and_keeps_new_fields() -> None:
    body = {**CASES["patron"], "from_the_future": {"a": 1}}
    patron = Server(lambda *_: ok(body)).client().patrons.get(41)
    assert patron.surname == "زینب"
    assert patron.expiry_date == date(2099, 6, 15)
    assert patron.updated_on == datetime(2026, 12, 27, 10, 0, 0, 123000, tzinfo=timezone.utc)
    assert patron.raw["from_the_future"] == {"a": 1}
    # Not sent under the narrower permission: absent, and told apart from an empty value by `raw`.
    assert patron.email is None and "email" not in patron.raw


def test_reads_the_account() -> None:
    server = Server(lambda *_: ok(CASES["account"]))
    account = server.client().patrons.account(41)
    assert server.calls[0].url.path == "/api/v1/patrons/41/account"
    assert (account.balance, account.currency) == (5.5, "USD")
    line = account.outstanding_debits.lines[0]
    assert isinstance(line, sdk.models.AccountLine) and line.amount_outstanding == 7.5


def test_a_record_that_lost_a_field_is_an_error_not_a_guess() -> None:
    body = {k: v for k, v in CASES["patron"].items() if k != "restricted"}
    with pytest.raises(sdk.KohaError, match="restricted"):
        Server(lambda *_: ok(body)).client().patrons.get(1)


def test_threads_share_one_token() -> None:
    server = Server(lambda *_: ok(CASES["patron"]))
    client = server.client()
    threads = [threading.Thread(target=client.patrons.get, args=(n,)) for n in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert (server.tokens, len(server.calls)) == (1, 8)


def test_a_refused_token_is_renewed_once_and_a_wrong_key_does_not_loop() -> None:
    server = Server(lambda _r, n: refusal(401, "unauthorized") if n == 1 else ok(CASES["patron"]))
    assert server.client().patrons.get(1).patron_id == 41
    assert server.tokens == 2
    always = Server(lambda *_: refusal(401, "unauthorized"))
    with pytest.raises(sdk.AuthenticationError):
        always.client().patrons.get(1)
    assert len(always.calls) == 2
    bad = Server(lambda *_: ok({}), token=lambda: refusal(401, "invalid_client"))
    with pytest.raises(sdk.AuthenticationError):
        bad.client().patrons.get(1)
    assert bad.tokens == 1


def test_walks_the_pages_and_stops() -> None:
    server = Server(
        lambda r, _n: page(patrons(2) if int(r.url.params["_page"]) < 3 else patrons(1), 5)
    )
    pager = server.client().patrons.list(
        surname="a&b=ü+", match="contains", order_by="-surname", per_page=2
    )
    assert len(list(pager)) == 5
    assert [c.url.params["_page"] for c in server.calls] == ["1", "2", "3"]
    assert dict(server.calls[0].url.params) == {
        "surname": "a&b=ü+",
        "_match": "contains",
        "_order_by": "-surname",
        "_page": "1",
        "_per_page": "2",
    }


def test_count_fetches_one_record() -> None:
    server = Server(lambda *_: page(patrons(1), 900))
    assert server.client().patrons.list().count() == 900
    assert server.calls[0].url.params["_per_page"] == "1"


def test_find_never_guesses() -> None:
    found = {"none": [], "one": patrons(1), "two": patrons(2)}
    client = Server(lambda r, _n: page(found[r.url.params["surname"]])).client()
    assert client.patrons.find(surname="none") is None
    one = client.patrons.find(surname="one")
    assert one is not None and one.patron_id == 1
    with pytest.raises(sdk.MultipleResultsError):
        client.patrons.find(surname="two")


def test_find_with_no_value_asks_nothing() -> None:
    server = Server(lambda *_: page(patrons(1)))
    with pytest.raises(sdk.KohaError, match="at least one filter"):
        server.client().patrons.find(cardnumber=None)
    assert server.calls == []


def test_sends_dates_with_their_zone_and_booleans() -> None:
    server = Server(lambda *_: page([]))
    client = server.client()
    list(
        client.biblios.list(
            updated_since=datetime(2026, 12, 27, tzinfo=timezone(timedelta(hours=5)))
        )
    )
    list(client.checkouts.list(checked_in=False))
    list(client.biblios.items(7))
    assert server.calls[0].url.params["updated_since"] == "2026-12-27T00:00:00+05:00"
    assert b"%2B05" in server.calls[0].url.raw_path
    assert server.calls[1].url.params["checked_in"] == "false"
    assert server.calls[2].url.path == "/api/v1/biblios/7/items"
    with pytest.raises(sdk.KohaError, match="time zone"):
        client.biblios.list(updated_since=datetime(2026, 12, 27))


def test_reads_are_tried_again(waits: list[float]) -> None:
    def answer(request: httpx.Request, n: int) -> httpx.Response:
        if n == 1:
            return refusal(503, "internal")
        if n == 2:
            return refusal(429, "too_many_requests", {"retry-after": "7"})
        if n == 3:
            raise httpx.ConnectError("lost", request=request)
        return ok(CASES["patron"])

    server = Server(answer)
    assert server.client(max_retries=3).patrons.get(1).patron_id == 41
    assert len(server.calls) == 4
    assert waits[1] == 7


def test_gives_up_when_the_wait_is_too_long(waits: list[float]) -> None:
    server = Server(lambda *_: refusal(429, "too_many_requests", {"retry-after": "900"}))
    with pytest.raises(sdk.RateLimitError) as caught:
        server.client().patrons.get(1)
    assert caught.value.retry_after == 900
    assert (len(server.calls), waits) == (1, [])


@pytest.mark.parametrize(("status", "code", "kind"), CASES["errors"])
def test_errors(status: int, code: str, kind: str) -> None:
    with pytest.raises(sdk.ApiError) as caught:
        Server(lambda *_: refusal(status, code)).client(max_retries=0).patrons.get(1)
    err = caught.value
    assert type(err).__name__ == kind
    assert (err.status, err.code, err.request_id) == (status, code, "req_test")


def test_password_check() -> None:
    replies = [
        ok(CASES["password"], 201),
        refusal(400, "validation_failed"),
        refusal(400, "account_locked"),
        refusal(503, "internal"),
    ]
    server = Server(lambda _r, n: replies[n - 1])
    client = server.client()
    right = client.patrons.check_password("LIB-1", "pw")
    assert right is not None and right.patron_id == 41
    assert json.loads(server.calls[0].content) == {"identifier": "LIB-1", "password": "pw"}
    assert client.patrons.check_password("LIB-1", "no") is None
    with pytest.raises(sdk.SignInRefusedError):
        client.patrons.check_password("LIB-1", "pw")
    # Once only: a second try by itself could lock the patron out.
    with pytest.raises(sdk.ServerError):
        client.patrons.check_password("LIB-1", "pw")
    assert client.patrons.check_password("LIB-1", "") is None
    assert len(server.calls) == 4


def test_time_runs_out() -> None:
    def answer(request: httpx.Request, _n: int) -> httpx.Response:
        raise httpx.ReadTimeout("slow", request=request)

    with pytest.raises(sdk.RequestTimeoutError):
        Server(answer).client(max_retries=0).patrons.get(1)


def test_does_not_follow_a_redirect_and_names_a_wrong_address() -> None:
    server = Server(lambda *_: ok("", 302, {"location": "https://elsewhere.example/"}))
    with pytest.raises(sdk.ApiError, match="did not come from the API"):
        server.client().patrons.get(1)
    assert len(server.calls) == 1
    with pytest.raises(sdk.ApiError, match="did not come from the API"):
        Server(lambda *_: httpx.Response(200, text="<html>")).client().patrons.get(1)


def test_an_id_cannot_leave_its_path() -> None:
    server = Server(lambda *_: refusal(404, "not_found"))
    client = server.client()
    with pytest.raises(sdk.NotFoundError):
        client.libraries.get("../patrons?x=1")
    assert server.calls[0].url.raw_path == b"/api/v1/libraries/..%2Fpatrons%3Fx%3D1"
    for empty in ("", ".."):
        with pytest.raises(sdk.KohaError, match="empty"):
            client.libraries.get(empty)


def test_the_secret_is_in_no_error_event_or_printed_client() -> None:
    events: list[sdk.RequestEvent] = []
    server = Server(lambda *_: refusal(500, "internal"))
    client = server.client(max_retries=0, on_request=events.append)
    with pytest.raises(sdk.ServerError) as caught:
        list(client.patrons.list(cardnumber="CARD-9"))
    seen = repr([caught.value, events, client, vars(client), vars(client._transport)])
    assert len(events) == 2
    for word in (SECRET, "mct_", "CARD-9"):
        assert word not in seen


def test_set_up_mistakes_are_said_at_once(monkeypatch: pytest.MonkeyPatch) -> None:
    for url in ("http://library.example.org", "library", "https://u:p@library.example.org"):
        with pytest.raises(sdk.ConfigurationError):
            sdk.Client(url, "a", "b")
    with pytest.raises(sdk.ConfigurationError):
        sdk.Client("https://library.example.org")
    monkeypatch.setenv("KOHASOLUTIONS_BASE_URL", "https://library.example.org/api/v1/")
    monkeypatch.setenv("KOHASOLUTIONS_CLIENT_ID", "a")
    monkeypatch.setenv("KOHASOLUTIONS_CLIENT_SECRET", "b")
    with sdk.Client() as client:
        assert repr(client) == "Client('https://library.example.org')"


@pytest.mark.parametrize("case", CASES["webhooks"], ids=lambda c: c["name"])
def test_webhooks(case: dict[str, Any]) -> None:
    def read() -> sdk.WebhookEvent:
        return sdk.verify_webhook(
            case["body"], case["signature"], case["secret"], tolerance=case["tolerance"]
        )

    if "refused" in case:
        with pytest.raises(sdk.WebhookVerificationError) as caught:
            read()
        assert caught.value.reason == case["refused"]
    else:
        event = read()
        assert (event.type, event.data["note"]) == ("loan.checked_out", "زینب")


def test_webhook_while_the_secret_changes() -> None:
    body = CASES["webhooks"][0]["body"]
    both = f"{sdk.sign_webhook(body, 'old')},{sdk.sign_webhook(body, 'new').split(',')[1]}"
    for secret in ("old", "new"):
        assert sdk.verify_webhook(body.encode(), both, secret).id == "evt_1"


def test_async_client() -> None:
    server = Server(
        lambda r, _n: page(patrons(2), 4) if "_page" in r.url.params else ok(CASES["patron"])
    )

    async def run() -> None:
        async with server.async_client() as client:
            await asyncio.gather(*(client.patrons.get(n) for n in range(5)))
            assert server.tokens == 1
            assert len([p async for p in client.patrons.list(per_page=2)]) == 4
            assert await client.patrons.list().count() == 4
            with pytest.raises(sdk.MultipleResultsError):
                await client.patrons.find(surname="x")

    asyncio.run(run())


def test_async_errors_and_password() -> None:
    replies = [
        refusal(401, "unauthorized"),
        ok(CASES["password"], 201),
        refusal(400, "validation_failed"),
        refusal(404, "not_found"),
    ]
    server = Server(lambda _r, n: replies[n - 1])

    async def run() -> None:
        client = server.async_client()
        assert await client.patrons.check_password("LIB-1", "pw") is not None
        assert server.tokens == 2
        assert await client.patrons.check_password("LIB-1", "no") is None
        with pytest.raises(sdk.NotFoundError):
            await client.patrons.account(9)

    asyncio.run(run())


def test_ordinary_koha_the_match_is_always_said() -> None:
    """Without it Koha reads "12" as "contains 12", and finds the patron with card 3123."""
    server = Server(lambda r, n: page([]))
    lib = server.client()
    assert lib.patrons.find(cardnumber="12") is None
    lib.patrons.list(cardnumber="12").page()
    assert [c.url.params["_match"] for c in server.calls] == ["exact", "exact"]


def test_ordinary_koha_a_list_without_a_total() -> None:
    def answer(request: httpx.Request, _: int) -> httpx.Response:
        number, size = (int(request.url.params[k]) for k in ("_page", "_per_page"))
        return ok(patrons(5)[(number - 1) * size : number * size])

    server = Server(answer)
    lib = server.client()
    assert [p.patron_id for p in lib.patrons.list(per_page=2)] == [1, 2, 3, 4, 5]
    assert len(server.calls) == 3
    assert lib.patrons.list().page().total is None
    with pytest.raises(sdk.KohaError, match="does not say how many"):
        lib.patrons.list().count()
    with pytest.raises(sdk.MultipleResultsError):
        lib.patrons.find(surname="x")


def test_ordinary_koha_own_words_for_a_refusal() -> None:
    malformed = [{"message": "Malformed query string", "path": "/query/updated_since"}]
    answers: list[object] = [{"error": "Validation failed"}, {"error": "Password expired"}]
    lib = Server(lambda r, n: ok([*answers, malformed][n - 1], 400)).client()
    assert lib.patrons.check_password("a", "b") is None
    with pytest.raises(sdk.SignInRefusedError) as refused:
        lib.patrons.check_password("a", "b")
    assert refused.value.code == "password_expired"
    with pytest.raises(sdk.BadRequestError, match="updated_since"):
        lib.patrons.list().page()


def test_ordinary_koha_a_patron_without_our_own_fields() -> None:
    record = {k: v for k, v in patrons(1)[0].items() if k not in ("active", "koha_borrowernumber")}
    patron = Server(lambda r, n: ok(record)).client().patrons.get(1)
    assert patron.active is None and patron.patron_id == 1
