from __future__ import annotations

import base64
from datetime import UTC, datetime
from email.message import EmailMessage
from typing import Any

import pytest

from qotd.domain.scoring import parse_deterministic_answer
from qotd.external.email.gmail import GmailAdapter


def _b64(text: str, encoding: str = "utf-8", *, padded: bool = True) -> str:
    encoded = base64.urlsafe_b64encode(text.encode(encoding)).decode("ascii")
    return encoded if padded else encoded.rstrip("=")


def _part(mime_type: str, text: str, *, charset: str | None = None, encoding: str = "utf-8") -> dict[str, Any]:
    part: dict[str, Any] = {"mimeType": mime_type, "body": {"data": _b64(text, encoding)}}
    if charset is not None:
        part["headers"] = [{"name": "Content-Type", "value": f'{mime_type}; charset="{charset}"'}]
    return part


def _gmail_message(payload: dict[str, Any], **overrides: Any) -> dict[str, Any]:
    headers = [
        {"name": "From", "value": "Ada Player <Ada@Example.com>"},
        {"name": "Subject", "value": "Re: QOTD - 11-30-26"},
    ]
    return {"id": "msg-1", "threadId": "thread-1", "internalDate": "1796058000000",
            "payload": {**payload, "headers": headers + payload.get("headers", [])}, **overrides}


OUTLOOK_REPLY = (
    "C\r\n"
    "\r\n"
    "________________________________\r\n"
    "From: QOTD <qotd@example.com>\r\n"
    "Sent: Monday, November 30, 2026 12:00 PM\r\n"
    "To: qotd-group@googlegroups.com\r\n"
    "Subject: QOTD - 11-30-26\r\n"
    "\r\n"
    "Which shout has become such a WoW thing that Blizzard says even Alliance players can use it?\r\n"
    "A) Lok'tar ogar!\r\n"
    "B) Stand with Stormwind!\r\n"
    "C) For the Horde!\r\n"
    "D) Victory for Azeroth!\r\n"
)

OUTLOOK_REPLY_WITHOUT_SEPARATOR = (
    "C\n"
    "From: QOTD <qotd@example.com>\n"
    "Date: Monday, November 30, 2026 at 12:00 PM\n"
    "To: qotd-group@googlegroups.com\n"
    "Subject: QOTD - 11-30-26\n"
    "A) Lok'tar ogar!\n"
    "C) For the Horde!\n"
)

WRAPPED_GMAIL_REPLY = (
    "B\n"
    "\n"
    "On Mon, Nov 30, 2026 at 12:00 PM Question of the Day <\n"
    "qotd@example.com> wrote:\n"
    "\n"
    "> Which shout...?\n"
    "> A) Lok'tar ogar!\n"
)


@pytest.mark.behavior("player-reply-quoted-history")
def test_outlook_quoted_header_block_ends_the_player_reply() -> None:
    assert GmailAdapter.clean_message_text(OUTLOOK_REPLY) == "C"


@pytest.mark.behavior("player-reply-quoted-history")
def test_outlook_quoted_header_block_without_separator_ends_the_player_reply() -> None:
    assert GmailAdapter.clean_message_text(OUTLOOK_REPLY_WITHOUT_SEPARATOR) == "C"


@pytest.mark.behavior("player-reply-quoted-history")
def test_outlook_reply_is_interpreted_without_ai_review() -> None:
    interpretation = parse_deterministic_answer(GmailAdapter.clean_message_text(OUTLOOK_REPLY))

    assert (interpretation.option, interpretation.needs_review) == ("C", False)


@pytest.mark.behavior("player-reply-quoted-history")
def test_wrapped_gmail_attribution_ends_the_player_reply() -> None:
    assert GmailAdapter.clean_message_text(WRAPPED_GMAIL_REPLY) == "B"


@pytest.mark.behavior("player-reply-quoted-history")
def test_player_line_starting_with_from_is_preserved() -> None:
    body = "From: my gut, B\nTo be honest I had to guess"

    assert GmailAdapter.clean_message_text(body) == "From: my gut, B\nTo be honest I had to guess"


@pytest.mark.behavior("player-reply-quoted-history")
def test_player_line_starting_with_on_is_preserved() -> None:
    body = "On reflection, D\nFinal answer"

    assert GmailAdapter.clean_message_text(body) == "On reflection, D\nFinal answer"


@pytest.mark.parametrize(
    ("body", "expected"),
    [
        ("A\n> quoted\n> lines", "A"),
        ("A\nOn Mon, Nov 30, 2026 at 12:00 PM QOTD <qotd@example.com> wrote:\nquoted", "A"),
        ("A\n-----Original Message-----\nFrom: QOTD", "A"),
        ("  B  \r\n\r\n[image: image.png]\r\n", "B"),
    ],
)
def test_existing_quoted_history_markers_still_end_the_reply(body: str, expected: str) -> None:
    assert GmailAdapter.clean_message_text(body) == expected


def test_parse_gmail_message_reads_single_part_plain_text_and_headers() -> None:
    parsed = GmailAdapter.parse_gmail_message(_gmail_message(_part("text/plain", "B\r\n")))

    assert (parsed.message_id, parsed.thread_id, parsed.sender_email, parsed.subject, parsed.body_text) == (
        "msg-1", "thread-1", "ada@example.com", "Re: QOTD - 11-30-26", "B",
    )
    assert parsed.sent_at == datetime(2026, 11, 30, 17, tzinfo=UTC)


def test_parse_gmail_message_prefers_plain_text_in_multipart_alternative() -> None:
    payload = {"mimeType": "multipart/alternative", "body": {"size": 0},
               "parts": [_part("text/html", "<div>Ignored HTML</div>"), _part("text/plain", "C")]}

    assert GmailAdapter.parse_gmail_message(_gmail_message(payload)).body_text == "C"


def test_parse_gmail_message_reads_plain_text_nested_in_multipart_mixed() -> None:
    alternative = {"mimeType": "multipart/alternative", "parts": [_part("text/plain", "D"), _part("text/html", "<p>D</p>")]}
    attachment = {"mimeType": "image/png", "filename": "image.png", "body": {"attachmentId": "att-1", "size": 10}}
    payload = {"mimeType": "multipart/mixed", "parts": [alternative, attachment]}

    assert GmailAdapter.parse_gmail_message(_gmail_message(payload)).body_text == "D"


def test_parse_gmail_message_reads_html_only_reply_without_quoted_history() -> None:
    html_body = (
        '<div dir="ltr">A</div><br><div class="gmail_quote">'
        '<div class="gmail_attr">On Mon, Nov 30, 2026 at 12:00 PM QOTD &lt;qotd@example.com&gt; wrote:<br></div>'
        "<blockquote>Which shout...?<br>A) Lok'tar ogar!<br>B) Stand with Stormwind!</blockquote></div>"
    )

    assert GmailAdapter.parse_gmail_message(_gmail_message(_part("text/html", html_body))).body_text == "A"


def test_parse_gmail_message_decodes_unpadded_base64url() -> None:
    payload = {"mimeType": "text/plain", "body": {"data": _b64("B?", padded=False)}}

    assert GmailAdapter.parse_gmail_message(_gmail_message(payload)).body_text == "B?"


def test_parse_gmail_message_without_body_data_or_internal_date_is_empty() -> None:
    parsed = GmailAdapter.parse_gmail_message(
        _gmail_message({"mimeType": "text/plain", "body": {"size": 0}}, internalDate=None)
    )

    assert (parsed.body_text, parsed.sent_at) == ("", None)


@pytest.mark.behavior("player-reply-decoding")
def test_parse_gmail_message_decodes_the_declared_charset() -> None:
    payload = _part("text/plain", "Ça c'est B", charset="windows-1252", encoding="cp1252")

    assert GmailAdapter.parse_gmail_message(_gmail_message(payload)).body_text == "Ça c'est B"


@pytest.mark.behavior("player-reply-decoding")
def test_parse_gmail_message_falls_back_to_utf8_for_an_unknown_charset() -> None:
    payload = _part("text/plain", "Ça c'est B", charset="x-not-a-charset")

    assert GmailAdapter.parse_gmail_message(_gmail_message(payload)).body_text == "Ça c'est B"


def _rfc822() -> EmailMessage:
    message = EmailMessage()
    message["From"] = "Ada Player <Ada@Example.com>"
    message["Subject"] = "Re: QOTD - 11-30-26"
    message["Message-ID"] = "<msg-1@example.com>"
    message["Date"] = "Mon, 30 Nov 2026 10:00:00 -0700"
    return message


def test_parse_rfc822_message_prefers_plain_text_alternative() -> None:
    message = _rfc822()
    message.set_content("C")
    message.add_alternative("<div>Ignored</div>", subtype="html")

    parsed = GmailAdapter.parse_rfc822_message(message)

    assert (parsed.message_id, parsed.sender_email, parsed.body_text) == ("<msg-1@example.com>", "ada@example.com", "C")
    assert parsed.sent_at == datetime(2026, 11, 30, 17, tzinfo=UTC)


@pytest.mark.behavior("player-reply-quoted-history")
def test_parse_rfc822_message_reads_html_only_body() -> None:
    message = _rfc822()
    message.set_content("<p>B</p><p>On Mon, Nov 30, 2026 QOTD wrote:</p><blockquote>A) x</blockquote>", subtype="html")

    assert GmailAdapter.parse_rfc822_message(message).body_text == "B"


@pytest.mark.behavior("player-reply-decoding")
def test_parse_rfc822_message_decodes_the_declared_charset() -> None:
    message = _rfc822()
    message.set_content("Ça c'est B".encode("cp1252"), maintype="text", subtype="plain",
                        params={"charset": "windows-1252"}, cte="base64")

    assert GmailAdapter.parse_rfc822_message(message).body_text == "Ça c'est B"
