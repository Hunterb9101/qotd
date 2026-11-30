@ai-call-usage
Feature: Record AI Call token usage
  QOTD preserves available AI Call usage metadata without interrupting a
  Question publication.

  Scenario: Provider returns token counts as strings
    Given an AI provider returns decimal-string token counts with a successful response
    When QOTD records the resulting AI Call
    Then it records whole-number token usage
    And the successful response remains available to the publication workflow

  Scenario: Provider call fails without returning usage
    Given an AI provider request fails before returning token usage
    When QOTD records the failed AI Call
    Then it records the failure with empty token usage
    And the provider's original error is reported by the publication workflow
