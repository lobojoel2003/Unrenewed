"""Proofreading: volunteers suggest corrections; reviewers accept or reject them."""

from __future__ import annotations

import difflib
import hmac
from html import escape
from typing import Annotated

import psycopg
from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import RedirectResponse, Response
from markupsafe import Markup

from unrenewed.db import queries
from unrenewed.models import EntryKind
from unrenewed.parse import parse_entry
from unrenewed_web.pages import record_context
from unrenewed_web.scans import first_scan
from unrenewed_web.state import conn, csrf_ok, is_reviewer, render, state

router = APIRouter()
Conn = Annotated[psycopg.Connection, Depends(conn)]
MAX_TEXT = 2000


def word_diff(old: str, new: str) -> Markup:
    """Inline word-level diff with <del>/<ins>."""
    a, b = old.split(), new.split()
    out: list[str] = []
    for op, i1, i2, j1, j2 in difflib.SequenceMatcher(a=a, b=b, autojunk=False).get_opcodes():
        if op == "equal":
            out.append(escape(" ".join(a[i1:i2])))
            continue
        if i2 > i1:
            out.append(f"<del>{escape(' '.join(a[i1:i2]))}</del>")
        if j2 > j1:
            out.append(f"<ins>{escape(' '.join(b[j1:j2]))}</ins>")
    return Markup(" ".join(out))  # noqa: S704 - every piece is escaped above


@router.get("/proofread", include_in_schema=False)
def queue(request: Request, c: Conn, page: int = 1, thanks: int = 0) -> Response:
    page = max(1, min(page, 1000))
    rows = queries.review_queue(c, limit=12, offset=(page - 1) * 12)
    total = int(rows[0]["total"]) if rows else 0
    return render(
        request,
        "proofread_list.html",
        {
            "rows": [(r, first_scan(r)) for r in rows],
            "total": total,
            "page": page,
            "pages": max(1, -(-total // 12)),
            "thanks": bool(thanks),
            "stats": queries.stats(c),
        },
    )


@router.get("/proofread/{entry_id}", include_in_schema=False)
def task(request: Request, c: Conn, entry_id: int) -> Response:
    ctx = record_context(c, entry_id, state(request).settings.today())
    return render(
        request, "proofread_item.html", {**ctx, "text": ctx["entry"]["text"], "error": None}
    )


@router.post("/proofread/{entry_id}", include_in_schema=False)
def submit(
    request: Request,
    c: Conn,
    entry_id: int,
    text: Annotated[str, Form()],
    csrf: Annotated[str, Form()] = "",
    note: Annotated[str, Form()] = "",
    name: Annotated[str, Form()] = "",
    website: Annotated[str, Form()] = "",  # honeypot: humans leave it empty
    action: Annotated[str, Form()] = "submit",
) -> Response:
    ctx = record_context(c, entry_id, state(request).settings.today())
    text = text.replace("\r\n", "\n").strip()
    error = None
    if not csrf_ok(request, csrf):
        error = "Your session expired. Please submit again."
    elif website:
        raise HTTPException(400, "Submission rejected.")
    elif not text or len(text) > MAX_TEXT:
        error = f"The corrected text must be between 1 and {MAX_TEXT} characters."
    elif text == ctx["entry"]["text"]:
        error = "The text is unchanged. Edit it to match the scan, then submit."
    if error or action == "preview":
        preview = parse_entry(text, EntryKind(ctx["entry"]["kind"])) if text else None
        return render(
            request,
            "proofread_item.html",
            {
                **ctx,
                "text": text,
                "error": error,
                "preview": preview,
                "note": note,
                "name": name,
            },
            status=400 if error else 200,
        )
    client = request.client.host if request.client else "unknown"
    if not state(request).limiter.allow(client):
        raise HTTPException(429, "Too many corrections from your address in the last hour.")
    queries.create_correction(c, entry_id, text, note.strip()[:500], name.strip()[:80])
    return RedirectResponse("/proofread?thanks=1", status_code=303)


# ------------------------------------------------------------------ review


@router.get("/review", include_in_schema=False)
def review(request: Request, c: Conn, status: str = "pending") -> Response:
    if not state(request).settings.review_token:
        return render(request, "review_login.html", {"disabled": True, "error": None})
    if not is_reviewer(request):
        return render(request, "review_login.html", {"disabled": False, "error": None})
    status = status if status in ("pending", "accepted", "rejected") else "pending"
    rows = queries.corrections(c, status, limit=100)
    return render(
        request,
        "review.html",
        {
            "rows": [(r, word_diff(r["old_text"], r["new_text"])) for r in rows],
            "status": status,
        },
    )


@router.post("/review/login", include_in_schema=False)
def login(
    request: Request, token: Annotated[str, Form()], csrf: Annotated[str, Form()] = ""
) -> Response:
    expected = state(request).settings.review_token
    client = request.client.host if request.client else "unknown"
    if not state(request).limiter.allow(f"login:{client}"):
        raise HTTPException(429, "Too many attempts. Try again later.")
    if not expected or not csrf_ok(request, csrf) or not hmac.compare_digest(token, expected):
        return render(
            request,
            "review_login.html",
            {"disabled": not expected, "error": "That token is not right."},
            status=403,
        )
    request.session["reviewer"] = True
    return RedirectResponse("/review", status_code=303)


@router.post("/review/logout", include_in_schema=False)
def logout(request: Request, csrf: Annotated[str, Form()] = "") -> Response:
    if csrf_ok(request, csrf):
        request.session.pop("reviewer", None)
    return RedirectResponse("/", status_code=303)


@router.post("/review/{correction_id}", include_in_schema=False)
def decide(
    request: Request,
    c: Conn,
    correction_id: int,
    decision: Annotated[str, Form()],
    csrf: Annotated[str, Form()] = "",
    reviewer_note: Annotated[str, Form()] = "",
) -> Response:
    if not is_reviewer(request):
        raise HTTPException(403, "Sign in as a reviewer first.")
    if not csrf_ok(request, csrf) or decision not in ("accept", "reject"):
        raise HTTPException(400, "Invalid review request.")
    try:
        queries.review_correction(
            c, correction_id, decision == "accept", reviewer_note.strip()[:500]
        )
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc
    return RedirectResponse("/review", status_code=303)
