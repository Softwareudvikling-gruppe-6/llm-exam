"""What a correct /ask answer looks like for each use case (UC01-UC03).

The Locust user and warmup.py both import these checks, so they judge answers alike.
Each check gets the answer's JSON lines and returns None if it is right, or a short error text.
"""

# The app's fixed answer when no film note is similar enough to the question.
NOT_COVERED = "The notes do not cover it."


def sources_of(lines):
    """All film notes (sources) the app sent with the answer."""
    return [source for event in lines for source in event.get("sources", [])]


def delta_count(lines):
    """Number of text pieces ({"delta"} lines) the LLM streamed."""
    return sum(1 for event in lines if "delta" in event)


# UC01: a question about a film in the data, with RAG (retrieval: the app looks up film notes first).
def check_uc01(lines):
    if not sources_of(lines):
        return "UC01: expected at least one source"
    if delta_count(lines) == 0:
        return "UC01: expected at least one delta"
    return None


# UC02: a question sent straight to the LLM without looking up notes (notes=false).
def check_uc02(lines):
    if sources_of(lines):
        return "UC02: expected no sources"
    if delta_count(lines) == 0:
        return "UC02: expected at least one delta"
    return None


# UC03: a question no note covers. The app answers with a fixed text and never calls the LLM.
def check_uc03(lines):
    answers = [event["answer"] for event in lines if "answer" in event]
    if answers != [NOT_COVERED]:
        return f"UC03: expected answer {NOT_COVERED!r}, got {answers}"
    if sources_of(lines):
        return "UC03: expected no sources"
    if delta_count(lines) > 0:
        return "UC03: expected no delta"
    return None
