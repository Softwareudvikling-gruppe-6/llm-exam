Feature: Collecting and preparing film data
  Film rows come from external APIs (Wikidata, Danish Wikipedia, IMDb dataset files), then fact chunks for RAG.
  API responses are mocked in CI and stated in each scenario.

  Scenario: Wikidata and IMDb responses parse into one film row
    Given the Wikidata entity API returns:
      """
      labels: da "Festen"
      P577: 1998-05-20
      P2047: 105 minute
      P57: director entity labelled "Thomas Vinterberg"
      P58: writer entity labelled "Mogens Rukov"
      P136: genre entity labelled "drama"
      P345: tt0120399
      """
    And the IMDb subset contains title.ratings tt0120399 with averageRating 8.0 and numVotes 200
    And the IMDb subset contains title.principals for tt0120399 with "Mads Mikkelsen as Christian"
    When a film row is assembled from those responses
    Then the film row is exactly:
      | field    | value                         |
      | title    | Festen                        |
      | year     | 1998                          |
      | runtime  | 105                           |
      | director | Thomas Vinterberg             |
      | writers  | Mogens Rukov                  |
      | genres   | drama                         |
      | actors   | Mads Mikkelsen as Christian   |
      | rating   | 8.0                           |
      | votes    | 200                           |

  Scenario: Danish Wikipedia intro parses into the plot field
    Given the Danish Wikipedia extracts API returns plain intro text:
      """
      Festen er en dansk film fra 1998. En familie samles til en fødselsdag.
      """
    When the plot is parsed from that extract
    Then the plot field is "Festen er en dansk film fra 1998. En familie samles til en fødselsdag."

  Scenario: Wikipedia Handling section is preferred over the intro
    Given the Danish Wikipedia extracts API returns text with a level-2 Handling section
    And the Handling body is "En familie samles. Der sker et opgør."
    When the plot is parsed from that extract
    Then the plot field is "En familie samles. Der sker et opgør."

  Scenario: Empty Wikipedia extract leaves plot blank
    Given the Danish Wikipedia extracts API returns an empty extract for the article title
    When a film row is assembled with that extract
    Then the plot field is ""

  Scenario: Missing Wikidata entity excludes the candidate
    Given the Wikidata entity API returns "missing" for Q999999
    When the candidate Q999999 is evaluated for the dataset index
    Then the exclusion reason is "entity missing or redirected"
    And no film row is written for Q999999

  Scenario: A full film row becomes fact chunks with title and year on every chunk
    Given a film row with title "Festen", year "1998", runtime "105", director "Thomas Vinterberg", writers "Mogens Rukov", actors "Mads Mikkelsen as Christian", genres "drama", plot "A family gathers for a birthday.", rating "8.0", votes "200"
    When the app builds fact chunks for that row
    Then there are 8 chunks
    And chunk texts include "Festen (1998)."
    And chunk texts include "Festen (1998). 105 min."
    And chunk texts include "Festen (1998). directed by Thomas Vinterberg."
    And chunk texts include "Festen (1998). written by Mogens Rukov."
    And chunk texts include "Festen (1998). Mads Mikkelsen as Christian."
    And chunk texts include "Festen (1998). Genres: drama."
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

  Scenario: Malformed IMDb character JSON still yields an actor credit
    Given the IMDb subset contains title.principals with characters value not valid JSON
    When a film row is assembled from Wikidata and that IMDb row
    Then the actors field is not empty