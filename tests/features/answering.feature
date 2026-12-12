Feature: Answering questions from film notes

  @llm
  Scenario: The answer names the director of the film asked about
    Given a logged-in user
    When the user asks "Who directed Festen?"
    Then the answer contains "Thomas Vinterberg"
    And the answer does not name "Lars von Trier"
    And the answer does not name "Erik Balling"

  @llm
  Scenario: A film from the same year as another film gets only its own director
    Given a logged-in user
    When the user asks "What year was Festen made, and who directed it?"
    Then the answer contains "1998"
    And the answer contains "Thomas Vinterberg"
    And the answer does not name "Lars von Trier"

  @todo
  Scenario Outline: A question of 1 to 500 characters is sent
    Given a logged-in user
    When the user asks a question of <length> characters
    Then the question is sent
    And an answer starts to appear

    Examples:
      | length |
      | 1      |
      | 500    |

  @todo
  Scenario: A question of 501 characters is rejected
    Given a logged-in user
    When the user asks a question of 501 characters
    Then the message "Question must contain 1-500 characters." is shown
    And no question is sent

  @todo
  Scenario: An empty question is rejected
    Given a logged-in user
    When the user asks a question of 0 characters
    Then the message "Please enter a question." is shown
    And no question is sent