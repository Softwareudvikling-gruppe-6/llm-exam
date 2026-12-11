Feature: Collecting and preparing film data
  Offline scenarios load saved API captures under tests/fixtures/ and exercise our parsing only (CI).
  Scenarios tagged @external call live Wikidata, Danish Wikipedia, and IMDb dataset endpoints (local only, not CI).

  Scenario Outline: Saved API captures for a film parse into one film row
    Given saved Wikidata and IMDb captures exist for "<film>"
    When the film row for "<film>" is assembled from those saved captures
    Then the film row field "title" is "<film>"
    And the film row field "year" is "<year>"
    And the film row field "runtime" is "<runtime>"
    And the film row field "director" is "<director>"
    And the film row field "writers" contains "<writer_fragment>"
    And the film row field "actors" contains "<actor_credit>"
    And the film row field "rating" is "<rating>"
    And the film row field "votes" is "<votes>"

    Examples:
      | film         | year | director          | runtime | writer_fragment | actor_credit                | rating | votes  |
      | Festen       | 1998 | Thomas Vinterberg | 101     | Mogens Rukov    | Ulrich Thomsen as Christian | 8.0    | 101559 |
      | Idioterne    | 1998 | Lars von Trier    | 117     | Lars von Trier  | Bodil Jørgensen as Karen    | 6.7    | 36612  |
      | Olsen-banden | 1968 | Erik Balling      | 77      | Henning Bahs    | Ove Sprogøe as Egon Olsen   | 6.6    | 2905   |

  @external
  Scenario Outline: Live APIs return stable facts for a film
    When the film row for "<film>" is fetched and assembled from the live APIs
    Then the film row field "title" is "<film>"
    And the film row field "year" is "<year>"
    And the film row field "director" is "<director>"
    And the film row field "writers" contains "<writer_fragment>"
    And the film row field "runtime" is between <runtime_min> and <runtime_max> minutes inclusive
    And the film row field "rating" is between 1.0 and 10.0 inclusive
    And the film row field "votes" is greater than 1000

    Examples:
      | film         | year | director          | writer_fragment | runtime_min | runtime_max |
      | Festen       | 1998 | Thomas Vinterberg | Mogens Rukov    | 90          | 120         |
      | Idioterne    | 1998 | Lars von Trier    | Lars von Trier  | 90          | 130         |
      | Olsen-banden | 1968 | Erik Balling      | Henning Bahs    | 70          | 90          |

  @external
  Scenario Outline: Live Danish Wikipedia yields a usable plot for a film
    When the plot for "<film>" is fetched from the live Danish Wikipedia API
    Then the plot field is not empty
    And the plot field has at most 600 characters after collection trimming
    And the plot field contains "<plot_keyword>"

    Examples:
      | film         | plot_keyword |
      | Festen       | dogmefilm    |
      | Idioterne    | dogme95      |
      | Olsen-banden | Egon Olsen   |

  Scenario: A full film row becomes fact chunks with title and year on every chunk
    Given a film row with title "Festen", year "1998", runtime "101", director "Thomas Vinterberg", writers "Thomas Vinterberg, Mogens Rukov", actors "Ulrich Thomsen as Christian", genres "dramafilm", plot "A family gathers for a birthday.", rating "8.0", votes "200"
    When the app builds fact chunks for that row
    Then there are 8 chunks
    And chunk texts include "Festen (1998)."
    And chunk texts include "Festen (1998). 101 min."
    And chunk texts include "Festen (1998). directed by Thomas Vinterberg."
    And chunk texts include "Festen (1998). written by Thomas Vinterberg, Mogens Rukov."
    And chunk texts include "Festen (1998). Ulrich Thomsen as Christian."
    And chunk texts include "Festen (1998). Genres: dramafilm."
    And chunk texts include "Festen (1998). A family gathers for a birthday."
    And chunk texts include "Festen (1998). IMDb rating 8.0 from 200 votes."