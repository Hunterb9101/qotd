@player-reply-decoding
Feature: Decode a Player's reply in its declared character set
  QOTD reads a Submission's text using the character set the Player's email
  client declared, so non-ASCII text is not garbled before interpretation.

  Scenario: Reply declares a non-UTF-8 character set
    Given a Player replies "Ça c'est B" in an email part declared as windows-1252
    When QOTD reads the Submission
    Then the Submission text is "Ça c'est B"

  Scenario: Reply declares an unknown character set
    Given a Player's reply declares a character set QOTD does not recognize
    When QOTD reads the Submission
    Then QOTD reads the text as UTF-8 instead of failing
