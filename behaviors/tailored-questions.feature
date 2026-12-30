@tailored-questions
Feature: Tailor Questions to Player Interests
  Players know some subjects better than most people do. A tailored Question
  draws on one of those subjects and may go deeper into it. Tailored Questions
  are scheduled for Fridays.

  Scenario: Generate a tailored Question from a Player Interest
    Given the Day is scheduled for a tailored Question
    When a Question is generated for the Day
    Then its topic is researched within that Day's Player Interest
    And its difficulty is judged by what Players know about that Player Interest

  Scenario: Rotate through every Player Interest
    Given a sequence of Days scheduled for tailored Questions
    When a Player Interest is chosen for each Day
    Then no Player Interest repeats until all of them have been used
    And choosing again for the same Day gives the same Player Interest and focus

  Scenario: Keep other Days at general difficulty
    Given the Day is not scheduled for a tailored Question
    When a Question is generated for the Day
    Then no Player Interest is used

  Scenario: Reject a tailored Question that Players still could not reason about
    Given a tailored Question that Players could only guess at blindly
    When the Question is reviewed before publication
    Then the Question is rejected
