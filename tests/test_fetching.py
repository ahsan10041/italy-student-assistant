import httpx
import pytest

from assistant.fetching import Fetcher, FetchError, load_sources


def fetcher(handler) -> Fetcher:
    return Fetcher(httpx.Client(transport=httpx.MockTransport(handler)), pause=0)


def test_respects_robots():
    def handler(request):
        if request.url.path == "/robots.txt":
            return httpx.Response(200, text="User-agent: *\nDisallow: /private")
        return httpx.Response(200, text="hello", headers={"content-type": "text/html; charset=utf-8"})

    f = fetcher(handler)
    assert f.fetch("https://a.it/public") == (b"hello", "text/html")
    with pytest.raises(FetchError, match=r"robots\.txt"):
        f.fetch("https://a.it/private/page")


def test_missing_robots_allows_and_broken_robots_blocks():
    assert fetcher(lambda r: httpx.Response(404 if r.url.path == "/robots.txt" else 200)).fetch("https://a.it/x")
    with pytest.raises(FetchError):
        fetcher(lambda r: httpx.Response(500)).fetch("https://a.it/x")


def test_retries_server_errors():
    calls = []

    def handler(request):
        if request.url.path == "/robots.txt":
            return httpx.Response(404)
        calls.append(1)
        return httpx.Response(200 if len(calls) == 3 else 503)

    fetcher(handler).fetch("https://a.it/x")
    assert len(calls) == 3


def test_source_list_is_valid():
    assert len(load_sources()) >= 10
