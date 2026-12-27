@question-difficulty
Feature: Publish Questions that Players can reason about
  A generated Question is worth playing when Players can weigh its options
  without already being certain of the Answer or guessing blindly.

  Scenario Outline: Replace a fact that is too obvious or too obscure
    Given a generated Question whose fact is <difficulty> for Players
    When the Question is reviewed before publication
    Then the Question is rejected
    And the next attempt is told to use a different fact

    Examples:
      | difficulty  |
      | too obvious |
      | too obscure |

  Scenario: Clarify a Question that omits its subject
    Given a generated Question about a suitable fact
    But its prompt does not identify the person, work, or thing it asks about
    When the Question is reviewed before publication
    Then the Question is rejected
    And the next attempt is told what must be identified

  Scenario: Fail closed when no suitable Question is found
    Given every generated Question is too obvious or too obscure
    When the allowed attempts are exhausted
    Then no generated Question is published
