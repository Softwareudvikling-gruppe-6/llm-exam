Feature: Find the right film facts and handle missing coverage

  Background:
    Given the dataset contains these films:
      | title        | year | director          |
      | Festen       | 1998 | Thomas Vinterberg |
      | Idioterne    | 1998 | Lars von Trier    |
      | Olsen-banden | 1968 | Erik Balling      |
    And a logged-in user

  Scenario Outline: A question about a film returns that film's sources
    When the user asks "Who directed <film>?"
    Then the top source is "<film> (<year>). directed by <director>."
    And no source belongs to "<other_film>"

    Examples:
      | film         | year | director          | other_film   |
      | Festen       | 1998 | Thomas Vinterberg | Olsen-banden |
      | Idioterne    | 1998 | Lars von Trier    | Festen       |
      | Olsen-banden | 1968 | Erik Balling      | Idioterne    |

  Scenario Outline: A question that is only a name or a year returns the notes that say it
    When the user asks "<question>"
    Then every source belongs to "<film>"

    Examples:
      | question       | film         |
      | Lars von Trier | Idioterne    |
      | 1968           | Olsen-banden |

  Scenario: No more than ten sources are listed, most relevant first
    Given the dataset has more than ten facts about "Festen"
    When the user asks "Who directed Festen?"
    Then at most 10 sources are listed
    And the sources are ordered from most to least relevant

  Scenario: A film that is not in the dataset gets the no-facts answer
    Given the dataset does not contain "Jagten"
    When the user asks "Who directed Jagten?"
    Then the answer is "The notes do not cover it."
    And 0 sources are listed
    And the LLM is not called