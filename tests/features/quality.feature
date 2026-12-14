Feature: Security and performance

  # NFR-02 Performance
  # Business rule: 150 users can each ask a question at the same time, and answers stay fast.
  @performance
  Scenario: 150 users ask a question at the same time
    Given 150 users using the app
    When all 150 users ask a question at the same time
    Then fewer than 1% of the requests fail
    And at least 95% of the answers start to appear within 5 seconds
    And at least 95% of the answers are complete within 30 seconds
