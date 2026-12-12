Feature: Collecting and preparing film data

  Scenario Outline: Collecting a film stores its facts
    Given the dataset does not contain "<film>"
    When the film "<film>" is collected
    Then the dataset contains "<film>" from <year>, directed by "<director>"
    And its runtime is <runtime> minutes
    And its cast includes "<actor>"

    Examples:
      | film         | year | director          | runtime | actor                       |
      | Festen       | 1998 | Thomas Vinterberg | 101     | Ulrich Thomsen as Christian |
      | Idioterne    | 1998 | Lars von Trier    | 117     | Bodil Jørgensen as Karen    |
      | Olsen-banden | 1968 | Erik Balling      | 77      | Ove Sprogøe as Egon Olsen   |

  @todo
  Scenario Outline: A collected film has a usable plot
    Given the dataset does not contain "<film>"
    When the film "<film>" is collected
    Then its plot is not empty
    And its plot mentions "<keyword>"

    Examples:
      | film         | keyword    |
      | Festen       | dogme95    |
      | Idioterne    | dogmefilm  |
      | Olsen-banden | Egon Olsen |

  Scenario: A full film row is split into chunks that each name the film
    Given a film row for "Festen" from 1998 with all fields filled in
    When the app builds chunks
    Then every filled-in field of the row appears in a chunk
    And every chunk starts with "Festen (1998)."