Feature: Security and performance

  # NFR-02 Performance
  # Business rule: 150 users can ask questions at the same time, and answers stay fast.
  # Manual run: perf/run-bdd-performance.sh
  @performance
  Scenario: 150 users ask questions at the same time
    Given 150 users using the app
    When all 150 users ask questions at the same time for 10 minutes
    Then fewer than 1% of the requests fail
    And at least 95% of the answers start to appear within 5 seconds
    And at least 95% of the answers are complete within 30 seconds
