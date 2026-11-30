@player-reply-quoted-history
Feature: Separate a Player's reply from quoted history
  QOTD interprets only the text a Player wrote in a Submission, not the
  Question that their email client quoted beneath it.

  Scenario: Outlook quotes the Question under a header block
    Given a Player replies "C" from Outlook
    And Outlook quotes the Question beneath a "From:", "Sent:", "To:", and "Subject:" header block
    When QOTD reads the Submission
    Then the Submission text is "C"
    And the Answer is interpreted as C without AI review

  Scenario: Gmail wraps the attribution line across two lines
    Given a Player replies "B" from Gmail
    And Gmail splits the "On … wrote:" attribution line across two lines above the quoted Question
    When QOTD reads the Submission
    Then the Submission text is "B"

  Scenario: An HTML-only reply quotes the Question in a blockquote
    Given a Player replies "B" in an HTML-only email
    And the "On … wrote:" attribution is followed directly by the quoted Question in a blockquote
    When QOTD reads the Submission
    Then the Submission text is "B"

  Scenario: A Player's own line starts with "From:"
    Given a Player's reply contains a line starting with "From:" that is not followed by a quoted header block
    When QOTD reads the Submission
    Then that line remains part of the Submission text
