@question-generation-provenance
Feature: Trace a generated Question to the code that produced it
  An Organizer can tell which code version generated a Question and notice when
  that version changes.

  Scenario: Record how a published Question was generated
    Given a deployed workflow knows its code commit
    When it publishes a generated Question
    Then the Game's Question Generation records that commit and the Use Case Run
    And the Use Case Run identifies the AI Calls that produced the Question

  Scenario: Tell the Organizer when the code version changes
    Given consecutive generated Questions came from different code commits
    When the later Game is scored
    Then the Organizer update names its code version and the version it changed from

  Scenario: Show an unchanged code version without a change notice
    Given consecutive generated Questions came from the same code commit
    When the later Game is scored
    Then the Organizer update names its code version without a change notice

  Scenario: Leave out Questions that QOTD did not generate
    Given an Organizer published the Question manually
    When the Game is scored
    Then it has no Question Generation
    And the Organizer update does not name a code version

  Scenario: Publish when the code commit is unknown
    Given the workflow runs without a known code commit
    When it publishes a generated Question
    Then the Question is published and its Question Generation has no commit

  Scenario: Deploy every Job with its code commit
    Given a reviewed commit is being deployed
    When its Cloud Run Jobs are declared
    Then each Job is given that commit
