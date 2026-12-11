Feature: Retrieve embedded film chunks
  Deterministic with fake embeddings in CI.

  Background:
    Given fake embeddings are enabled
    And the chunks database is empty

  Scenario: New chunk texts are embedded with search_document and stored
    Given a films CSV with one row for "Festen" from 1998 producing 3 chunk texts
    When the app loads chunks from that CSV into the database
    Then the chunks table has 3 rows
    And each chunk embedding was requested with the prefix "search_document: "
    And each stored embedding is non-empty JSON

  Scenario: Unchanged chunk texts reuse stored embeddings
    Given the chunks database already holds embeddings for every chunk text in the films CSV
    When the app loads chunks from the same films CSV again
    Then 0 chunk texts trigger a new embedding request
    And each chunk text keeps its previous embedding JSON

  Scenario: Search embeds the question with search_query
    Given stored chunks with known vectors
    When the app searches for "Who directed Festen?"
    Then the embedding request for the question used the prefix "search_query: "

  Scenario: Only sources with score at or above 0.63 are returned
    Given fake embeddings assign these cosine scores for question "Who directed Festen?":
      | chunk_text                              | score |
      | Festen (1998). directed by Thomas Vinterberg. | 0.90 |
      | Idioterne (1998). directed by Lars von Trier.   | 0.50 |
    When the app searches for "Who directed Festen?"
    Then 1 source is returned
    And every returned source has score greater than or equal to 0.63
    And the returned source text is "Festen (1998). directed by Thomas Vinterberg."

  Scenario Outline: Scores below 0.63 are excluded
    Given fake embeddings assign score <score> to chunk "Test (2000). fact."
    When the app searches for "Test fact"
    Then <source_count> sources are returned

    Examples:
      | score | source_count |
      | 0.63  | 1            |
      | 0.629 | 0            |

  Scenario: At most ten highest-scoring sources are returned
    Given fake embeddings assign score 0.99 to 12 distinct chunk texts for the same question
    When the app searches for that question
    Then exactly 10 sources are returned
    And the sources are ordered by descending score

  Scenario: No match returns fixed text without calling the LLM
    Given fake embeddings assign score below 0.63 to every stored chunk for question "Who directed Jagten?"
    And RAG is enabled
    When I ask "Who directed Jagten?"
    Then the answer is exactly "The notes do not cover it."
    And the response has 0 sources
    And the LLM is not called