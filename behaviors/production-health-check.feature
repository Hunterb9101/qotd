@production-health-check
Feature: Verify each weekday Day in production
  After each scheduled QOTD run, a health check confirms that the expected
  Game transition happened. A failed check starts an investigation that
  files a private incident report, so the Organizer learns the cause rather
  than only that a run failed.

  Scenario: The weekday publication succeeded
    Given the scheduler started today's publication run and it succeeded
    And today's Game is published
    And its publication Outbound Message is sent
    When the publication health check runs
    Then the check passes and no investigation starts

  Scenario: The publication run failed or the Game was not published
    Given today's scheduled publication run failed, today's Game is not published, or its publication Outbound Message is not sent
    When the publication health check runs
    Then the check fails with a reason for each unmet expectation

  Scenario: The scheduler never started a run
    Given no scheduled run of the job started today
    When the health check runs
    Then the check fails and reports that the scheduler did not fire
    And a manually started run does not count as the scheduled run

  Scenario: The morning run scored the previous weekday's Game
    Given the scheduler started this morning's run and it succeeded
    And the Game from the previous weekday Day is scored
    And its Organizer scoring update Outbound Message is sent
    When the scoring health check runs
    Then the check passes
    And on a Monday the previous weekday Day is the preceding Friday

  Scenario: The previous weekday's Game is not scored
    Given the Game from the previous weekday Day is missing, pending, or unscored
    When the scoring health check runs
    Then the check fails and explains the Game's state, including when it awaits an Answer

  Scenario: Weekends have no Game
    Given today is a Saturday or Sunday
    When a health check runs
    Then it passes without inspecting production

  Scenario: A failed check is investigated privately
    Given a health check or a deployment failed
    When the investigation runs
    Then it files an incident report in the private operations repository
    And any proposed code fix is a draft pull request that is never merged automatically

  Scenario: Check output never contains Player data
    Given any health check result
    When the check reports it
    Then the output contains only run statuses, Game states, and reasons
    And never a Player email address or Submission text
