Feature: Film fact chunking, embedding and retrieval
  RAG stores fact chunks in SQLite and retrieves them by embedding similarity before answering.

  Scenario: A film row becomes multiple fact chunks that repeat title and year
    Given a film row with title "Festen", year "1998", runtime "105", director "Thomas Vinterberg", writers "Mogens Rukov", actors "Mads Mikkelsen as Christian", genres "drama", plot "A family gathers for a birthday.", rating "8.0", votes "200"
    When the app builds chunks for that row
    Then there is a chunk with text "Festen (1998)."
    And there is a chunk with text "Festen (1998). 105 min."
    And there is a chunk with text "Festen (1998). directed by Thomas Vinterberg."
    And there is a chunk with text "Festen (1998). written by Mogens Rukov."
    And there is a chunk with text "Festen (1998). Mads Mikkelsen as Christian."
    And there is a chunk with text "Festen (1998). Genres: drama."
    And there is a chunk with text "Festen (1998). A family gathers for a birthday."
    And there is a chunk with text "Festen (1998). IMDb rating 8.0 from 200 votes."

  Scenario: Empty optional fields do not create extra chunks
    Given a film row with title "Krybskytten", year "1907", and empty runtime, director, writers, actors, genres, plot, rating, and votes
    When the app builds chunks for that row
    Then the only chunk text is "Krybskytten (1907)."

  Scenario: New chunks are embedded and stored in SQLite
    Given an empty chunks database
    And a films CSV with one row for "Festen" from 1998
    When the app loads chunks from that CSV into the database
  Then the database table "chunks" has 1 row per built chunk text
    And each row has a non-empty JSON embedding for its chunk text
    And each new chunk was embedded with the prefix "search_document: "

  Scenario: Unchanged chunk texts reuse existing embeddings
    Given the chunks database already holds embeddings for every chunk text in the films CSV
    When the app loads chunks from the same films CSV again
    Then no embedding API call is made for chunk texts that already exist
    And the stored embedding for each chunk text is unchanged

  Scenario: Search returns only chunks at or above the similarity threshold
    Given stored chunks with known embedding vectors
    When the app searches with a question embedded using the prefix "search_query: "
    Then every returned source has score greater than or equal to 0.63
    And no returned source has score less than 0.63

  Scenario: Search returns at most ten sources ordered by score
    Given more than ten stored chunks all match the question above the threshold
    When the app searches for that question
    Then exactly 10 sources are returned
    And the sources are ordered by descending score with ties keeping stable order

  Scenario: No matching chunks ends RAG without calling the LLM
    Given stored chunks where no chunk scores at or above 0.63 for the question
    And RAG is enabled for the question
    When I ask "Who directed Jagten?"
    Then the response answer is exactly "The notes do not cover it."
    And the response has 0 sources
    And the LLM is not called