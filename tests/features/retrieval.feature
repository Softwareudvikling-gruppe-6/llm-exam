Feature: Retrieve embedded film chunks
  Deterministic with fake embeddings in CI.

  Background:
    Given fake embeddings are enabled

  Scenario Outline: Sources are returned only at or above the 0.63 score
    Given fake embeddings assign score <score> to chunk "Test (2000). fact."
    When the app searches for "Test fact"
    Then <source_count> sources are returned
    And every returned source has score greater than or equal to 0.63

    Examples:
      | score | source_count |
      | 0.62  | 0            |
      | 0.63  | 1            |
      | 0.64  | 1            |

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