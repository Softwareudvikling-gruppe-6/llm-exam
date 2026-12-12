Feature: Answering questions from film notes

  Background:
    Given the dataset contains these films:
      | title        | year | director          |
      | Festen       | 1998 | Thomas Vinterberg |
      | Idioterne    | 1998 | Lars von Trier    |
      | Olsen-banden | 1968 | Erik Balling      |
    And a logged-in user

  @todo
  @llm
  Scenario: The answer names the director of the film asked about
    When the user asks "Who directed Festen?"
    Then the answer contains "Thomas Vinterberg"
    And the answer does not name "Lars von Trier"
    And the answer does not name "Erik Balling"

  @todo
  @llm
  Scenario: A film from the same year as another film gets only its own director
    When the user asks "What year was Festen made, and who directed it?"
    Then the answer contains "1998"
    And the answer contains "Thomas Vinterberg"
    And the answer does not name "Lars von Trier"

  @todo
  Scenario Outline: A question of 1 to 500 characters is sent
    When the user asks a question of <length> characters
    Then the question is sent
    And an answer starts to appear

    Examples:
      | length |
      | 1      |
      | 500    |

  @todo
  Scenario: A question of 501 characters is rejected
    When the user asks a question of 501 characters
    Then the message "Question must contain 1-500 characters." is shown
    And no question is sent

  @todo
  Scenario: An empty question is rejected
    When the user asks a question of 0 characters
    Then the message "Please enter a question." is shown
    And no question is sent