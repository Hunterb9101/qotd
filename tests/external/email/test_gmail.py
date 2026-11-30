from __future__ import annotations

import pytest

from qotd.domain.scoring import parse_deterministic_answer
from qotd.external.email.gmail import GmailAdapter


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
