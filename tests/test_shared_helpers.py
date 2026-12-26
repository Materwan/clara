"""The helpers several parts of Clara share (TODO « One shared helper each »)."""

from __future__ import annotations

import httpx
import pytest

from clara import github_api
from clara.connectors.github import GitHub
from clara.connectors.github import GitHubError as ApiGitHubError
from clara.connectors.mail import html_to_text
from clara.connectors.web import Web
from clara.gate.outside import one_line
from clara.http_retry import retrying
from clara.knowledge.github_snapshot import GitHubError, parse_repo
from clara.knowledge.ingest import IngestError, clean_path
from clara.textutil import cut, json_object, relative_parts


def answers(*statuses, headers=None):
    left = list(statuses)

    async def send():
        return httpx.Response(left.pop(0), headers=headers or {"retry-after": "0"})

    return send, left


@pytest.mark.parametrize(
    ("method", "statuses", "final"),
    [
        ("GET", (429, 503, 200), 200),
        ("GET", (429, 429, 429, 200), 429),  # three tries
        ("POST", (503, 200), 503),  # a POST may have been handled
        ("POST", (429, 200), 200),
        ("GET", (500, 200), 500),
    ],
)
async def test_retrying(method, statuses, final):
    send, _ = answers(*statuses)
    assert (await retrying(method, send)).status_code == final


@pytest.mark.parametrize("headers", [{"retry-after": "60"}, {"x-ratelimit-remaining": "0"}])
async def test_a_long_github_limit_is_not_retried(headers):
    send, left = answers(429, 200, headers=headers)
    assert (await retrying("GET", send, give_up=github_api.no_retry)).status_code == 429
    assert left == [200]


@pytest.mark.parametrize("name", ["../user", "owner/..", "./x", "owner/.", "a/b/c"])
def test_a_repository_name_cannot_leave_its_path(name):
    assert not github_api.REPO.match(name)
    with pytest.raises(GitHubError):
        parse_repo(name)


def test_dotted_repository_names_still_pass():
    assert github_api.REPO.match("o/.github") and github_api.REPO.match("o/a..b")


@pytest.mark.parametrize(
    "markup",
    [
        "<!doctype html><html><head><meta charset=utf-8><title>T</title><body><h1>Hello</h1><p>Visible text</p>",
        "<head><title>T</title><h1>Hello</h1><p>Visible text</p>",  # no </head>, no <body>
        "<head><style>x{}</style></head><h1>Hello</h1><embed src=x><p>Visible text</p>",
        "<html><head></head>Hello <p>Visible text</p>",
    ],
)
def test_html_is_read_when_the_head_is_not_closed(markup):
    for text in (html_to_text(markup), Web._page("https://e.example/", "text/html", markup.encode(), "utf-8").text):
        assert "Hello" in text and "Visible text" in text
        assert "x{}" not in text and "T\n" not in text


def test_what_is_in_the_head_is_not_read():
    markup = "<head><noscript><img src=x>no</noscript><script>js</script></head><body>yes"
    assert html_to_text(markup) == "yes"
    assert Web._page("https://e.example/", "text/html", markup.encode(), "utf-8").text == "yes"


def test_json_object():
    assert json_object('Here: {"a": 1} (I used {x} as a placeholder)') == {"a": 1}
    with pytest.raises(ValueError):
        json_object("no {object} here")


def test_relative_parts():
    assert relative_parts("/a\\./b//c") == ["a", "b", "c"]
    assert relative_parts("a/../b") is None
    assert relative_parts("a/ .. /b", strip=True) is None


def test_a_control_character_cannot_hide_an_up_step():
    for path in ("a/.\x00./b", "a/\x01../b"):
        with pytest.raises(IngestError):
            clean_path(path)


def test_cut():
    assert cut("abcd", 4) == "abcd"
    assert cut("ab cde", 4) == "ab …"
    assert cut("ab cde", 4, trim=True) == "ab…"


def test_a_card_line_has_no_blank_looking_padding():
    assert one_line("a\u3164\ufe0e\u17b4b", 20) == "a b"


async def test_github_write_is_not_repeated_after_503():
    seen = []

    def answer(request):
        seen.append(request.method)
        return httpx.Response(503, headers={"retry-after": "0"})

    client = GitHub("token", transport=httpx.MockTransport(answer))
    with pytest.raises(ApiGitHubError):
        await client.request("PUT", "/repos/a/b/pulls/1/merge", json={})
    assert seen == ["PUT"]
