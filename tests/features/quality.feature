Feature: Security and performance

  @todo
  @performance
  Scenario: 500 users can log in at the same time
    Given 500 guest users with accounts
    When all 500 guests log in at the same time
    Then every guest is logged in
    And at least 95% of the logins complete within 1 second