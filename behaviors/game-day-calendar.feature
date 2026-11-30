@game-day-calendar
Feature: Schedule Games on weekday Days
  A Game is played on each weekday Day in America/Denver. Weekends carry no
  Game, so a Game's Deadline and scoring fall on the next weekday Day.

  Scenario: A weekday Game is scored on the next weekday Day
    Given a Game is published on a weekday Day
    When QOTD determines when that Game is scored
    Then it is scored on the next weekday Day, skipping Saturday and Sunday
    And its Deadline is 7:00 AM America/Denver on that scoring Day

  Scenario: The Deadline follows Mountain daylight saving time
    Given a Game's scoring Day falls on either side of a daylight saving change
    When QOTD determines that Game's Deadline
    Then the Deadline is 7:00 AM local America/Denver time on the scoring Day

  Scenario: A scoring Day scores the most recent weekday Game
    Given QOTD scores on a Day
    When it determines which Game to score
    Then it scores the Game from the most recent earlier weekday Day

  Scenario: The final weekday of a month closes its Series
    Given a calendar month
    When QOTD checks whether a Day is the final Game Day of that month
    Then only the last weekday Day of the month qualifies, even when the month ends on a weekend
