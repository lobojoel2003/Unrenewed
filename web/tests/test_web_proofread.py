"""Proofreading and review: the full volunteer → reviewer → verdict loop."""

import html
import re
from collections.abc import Callable

import pytest
from fastapi.testclient import TestClient

from unrenewed_web.proofread import word_diff

pytestmark = [pytest.mark.db, pytest.mark.ocr]


def test_word_diff_escapes_html() -> None:
    out = str(word_diff("A <b>x</b> c", "A <i>y</i> c"))
    assert "<del>&lt;b&gt;x&lt;/b&gt;</del>" in out
    assert "<ins>&lt;i&gt;y&lt;/i&gt;</ins>" in out
    assert "<b>" not in out


def test_full_correction_loop(
    make_client: Callable[..., TestClient], csrf_from: Callable[[str], str], review_token: str
) -> None:
    client = make_client("t_web_loop")
    queue = client.get("/proofread").text
    entry_id = int(re.search(r'href="/proofread/(\d+)"', queue).group(1))  # type: ignore[union-attr]
    form = client.get(f"/proofread/{entry_id}").text
    token = csrf_from(form)
    fixed = "THE LANTERN SONG; w Ann Doe, m Ben Roe. © Lantern Music Co.; 24Apr38; EP158000."

    # Preview parses without saving.
    preview = client.post(
        f"/proofread/{entry_id}", data={"csrf": token, "text": fixed, "action": "preview"}
    )
    assert preview.status_code == 200
    assert "How your text parses" in preview.text and "EP158000" in preview.text

    # Guard rails.
    assert (
        client.post(f"/proofread/{entry_id}", data={"csrf": "wrong", "text": fixed}).status_code
        == 400
    )
    assert (
        client.post(
            f"/proofread/{entry_id}", data={"csrf": token, "text": fixed, "website": "spam"}
        ).status_code
        == 400
    )
    assert (
        client.post(f"/proofread/{entry_id}", data={"csrf": token, "text": "x" * 2001}).status_code
        == 400
    )

    done = client.post(
        f"/proofread/{entry_id}",
        data={"csrf": token, "text": fixed, "note": "date was garbled", "name": "tester"},
        follow_redirects=False,
    )
    assert done.status_code == 303 and done.headers["location"] == "/proofread?thanks=1"
    assert "Thank you" in client.get("/proofread?thanks=1").text
    assert "1 correction waiting for review" in client.get(f"/record/{entry_id}").text

    # Reviewer signs in (wrong token first) and accepts.
    login = client.get("/review").text
    bad = client.post("/review/login", data={"token": "nope", "csrf": csrf_from(login)})
    assert bad.status_code == 403
    ok = client.post(
        "/review/login",
        data={"token": review_token, "csrf": csrf_from(login)},
        follow_redirects=False,
    )
    assert ok.status_code == 303
    review = client.get("/review").text
    assert "<ins>" in review and "date was garbled" in review and "tester" in review
    cid = int(re.search(r'action="/review/(\d+)"', review).group(1))  # type: ignore[union-attr]
    assert (
        client.post(f"/review/{cid}", data={"decision": "accept", "csrf": "bad"}).status_code == 400
    )
    accepted = client.post(
        f"/review/{cid}",
        data={"decision": "accept", "csrf": csrf_from(review), "reviewer_note": "matches scan"},
        follow_redirects=False,
    )
    assert accepted.status_code == 303

    record = client.get(f"/api/record/{entry_id}").json()
    assert record["verified"] is True
    assert record["title"] == "The Lantern Song"
    assert record["reg_number"] == "EP158000"
    assert "proofread" in client.get(f"/record/{entry_id}").text
    assert "matches scan" in client.get("/review?status=accepted").text
    assert (
        client.post(
            f"/review/{cid}", data={"decision": "reject", "csrf": csrf_from(review)}
        ).status_code
        == 404
    )

    # Signing out ends reviewer access.
    client.post("/review/logout", data={"csrf": csrf_from(review)})
    assert "Reviewer token" in client.get("/review").text


def test_review_disabled_without_token(make_client: Callable[..., TestClient]) -> None:
    client = make_client("t_web_notoken", review_token=None)
    page = client.get("/review").text
    assert "Reviewing is switched off" in page
    assert 'name="token"' not in page
    r = client.post("/review/login", data={"token": "guess", "csrf": "x"})
    assert r.status_code == 403


def test_unchanged_text_is_rejected(client: TestClient, csrf_from: Callable[[str], str]) -> None:
    queue = client.get("/proofread").text
    entry_id = re.search(r'href="/proofread/(\d+)"', queue).group(1)  # type: ignore[union-attr]
    form = client.get(f"/proofread/{entry_id}").text
    current = re.search(r"<textarea[^>]*>(.*?)</textarea>", form, re.S).group(1)  # type: ignore[union-attr]
    r = client.post(
        f"/proofread/{entry_id}", data={"csrf": csrf_from(form), "text": html.unescape(current)}
    )
    assert r.status_code == 400
    assert "The text is unchanged" in r.text
