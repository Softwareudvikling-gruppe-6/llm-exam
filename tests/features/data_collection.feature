Feature: Collecting and preparing film data
  Offline scenarios load saved API captures under tests/fixtures/ and exercise our parsing only (CI).
  Scenarios tagged @external call live Wikidata, Danish Wikipedia, and IMDb dataset endpoints (local only, not CI).

  Scenario: A saved Wikidata and IMDb response for Festen parses into one film row
    Given the saved Wikidata entity file "tests/fixtures/wikidata/festen_Q841958_entity.json"
    And the saved Wikidata label entities file "tests/fixtures/wikidata/festen_label_entities.json"
    And the saved IMDb subset file "tests/fixtures/imdb/festen_tt0154420_subset.json"
    When a film row for Q841958 is assembled from those saved responses
    Then the film row field "title" is "Festen"
    And the film row field "year" is "1998"
    And the film row field "runtime" is "101"
    And the film row field "director" is "Thomas Vinterberg"
    And the film row field "writers" contains "Mogens Rukov"
    And the film row field "writers" contains "Thomas Vinterberg"
    And the film row field "actors" contains "Ulrich Thomsen as Christian"
    And the film row field "rating" is "8.0"
    And the film row field "votes" is "101559"

  Scenario: A saved Danish Wikipedia response for Festen parses into a plot field
    Given the saved Danish Wikipedia extracts file "tests/fixtures/dawiki/festen_extract_query.json"
    When the plot is parsed from the extract for article title "Festen"
    Then the plot field is not empty
    And the plot field has at most 600 characters
    And the plot field contains "1998"
    And the plot field contains "Thomas Vinterberg"
    And the plot field contains "dogmefilm"

  Scenario: A saved missing Wikipedia page yields a blank plot
    Given the saved Danish Wikipedia extracts file "tests/fixtures/dawiki/empty_extract_query.json"
    When the plot is parsed from the extract for article title "ThisArticleDoesNotExistOnDawiki12345"
    Then the plot field is ""

  Scenario: A saved missing Wikidata entity is excluded from the dataset
    Given the saved Wikidata entity file "tests/fixtures/wikidata/missing_entity_Q99999999.json"
    When the candidate Q99999999 is evaluated for the dataset index
    Then the exclusion reason is "entity missing or redirected"
    And no film row is written for Q99999999

  @external
  Scenario: Live Wikidata and IMDb data for Festen match stable facts
    Given the live APIs are used as in dataset collection
    When a film row for Wikidata item Q841958 is fetched and assembled
    Then the film row field "title" is "Festen"
    And the film row field "year" is "1998"
    And the film row field "director" is "Thomas Vinterberg"
    And the film row field "writers" contains "Mogens Rukov"
    And the film row field "runtime" is between 90 and 120 minutes inclusive
    And the film row field "rating" is between 1.0 and 10.0 inclusive
    And the film row field "votes" is greater than 1000

  @external
  Scenario: Live Danish Wikipedia article for Festen yields a usable plot
    When the plot for article title "Festen" is fetched from the live Danish Wikipedia API
    Then the plot field is not empty
    And the plot field has at most 600 characters after collection trimming
    And the plot field contains "dogmefilm"
    And the plot field contains "Thomas Vinterberg"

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

  Scenario: Each plot sentence becomes its own chunk
    Given a film row with title "Jagten", year "2012", and plot "A teacher is accused. His life changes."
    When the app builds fact chunks for that row
    Then chunk texts include "Jagten (2012). A teacher is accused."
    And chunk texts include "Jagten (2012). His life changes."

  Scenario: Empty optional fields yield only the title and year chunk
    Given a film row with title "Krybskytten", year "1907", and empty runtime, director, writers, actors, genres, plot, rating, and votes
    When the app builds fact chunks for that row
    Then chunk texts are exactly:
      | text                 |
      | Krybskytten (1907).  |