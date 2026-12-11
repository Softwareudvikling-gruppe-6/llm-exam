Feature: Danish film dataset collection
  Offline pipeline in dataset_collection/collect.py that builds data/danish_movies.csv from public sources.

  Scenario: Default run uses today's date and reuses cached downloads
    When I run "python collect.py" with no date flag
    Then downloads are stored under "raw/<today's date>/"
    And a later run on the same date reuses files already in that folder

  Scenario: Rebuild from a fixed date without new network when cache is complete
    When I run "python collect.py --date 2026-12-04"
    Then the pipeline reads only from "raw/2026-12-04/"
    And no new download is started when that folder is complete

  Scenario: Refresh deletes today's cache and downloads again
    When I run "python collect.py --refresh"
    Then the folder "raw/<today's date>/" is removed before downloading
    And every stage downloads its inputs again

  Scenario: Stage 1 indexes Danish films from Wikidata
    When stage 1 completes
    Then a SPARQL query selected Wikidata items that have Denmark as country of origin and are a film or subclass of film
    And each candidate entity was downloaded from the Wikidata API
    And "data/index_candidates.csv" lists every candidate with an exclusion reason or blank if kept
    And "data/index.csv" lists only kept films with QID, title, year, IMDb ID, and Danish Wikipedia title

  Scenario: Index excludes non-feature and not-yet-released titles
    When the index rule is applied to a candidate
    Then it is excluded if any instance-of type is a short film, TV film, TV series or episode, music video, advertisement, film project, abandoned project, Wikimedia duplicated page, or video album
    And it is excluded if IMDb title type is present and is not "movie" or "video"
    And it is excluded if known runtime is below 40 minutes
    And it is excluded if the earliest publication date is after the retrieval date
    And it is kept when Denmark is among countries of origin even for co-productions

  Scenario: Stage 2 fills Wikidata details for kept films
    When stage 2 completes
    Then runtime comes from Wikidata P2047 when present
    And genres come from Wikidata P136 with Danish labels when present
    And directors come from Wikidata P57 and writers from Wikidata P58 when present

  Scenario: Stage 3 fills plots from Danish Wikipedia
    When stage 3 completes
    Then plots were fetched from the Danish Wikipedia API with introductory extracts
    And requests respected rate limiting including pauses and HTTP 429 Retry-After
    And each plot in "data/danish_movies.csv" is at most 600 characters ending at a sentence boundary

  Scenario: Stage 4 joins official IMDb dataset files on Wikidata IMDb ID
    When stage 4 completes
    Then rating and votes come from IMDb title.ratings
    And runtime may fall back to IMDb title.basics runtimeMinutes when Wikidata has no runtime
    And actors come from IMDb title.principals billing order with character names when available
    And IMDb web pages were not scraped

  Scenario: Output CSV matches the app column schema
    When collection finishes successfully
    Then "data/danish_movies.csv" exists with columns "title,year,runtime,genres,director,writers,actors,rating,votes,plot"
    And "data/danish_movies_full.csv" exists with the same rows plus identifiers and uncut plots
    And "data/coverage_report.md" and "data/coverage_report.json" summarize counts and missing fields