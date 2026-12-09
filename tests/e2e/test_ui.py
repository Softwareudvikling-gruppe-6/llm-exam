from threading import Event
from unittest.mock import Mock

import pytest
from playwright.sync_api import expect


def test_page_loads(ui_page):
    expect(ui_page).to_have_title("Ask")

    expect(
        ui_page.get_by_label("Question")
    ).to_be_visible()

    expect(
        ui_page.get_by_role("button", name="Ask")
    ).to_be_visible()

    expect(
        ui_page.get_by_label("Use RAG")
    ).to_be_visible()


def test_rag_enabled_by_default(ui_page):
    expect(
        ui_page.get_by_label("Use RAG")
    ).to_be_checked()


# Negative UI testing
def test_empty_question(ui_page, ui_app):
    _, mock_llm, mock_search = ui_app

    ui_page.get_by_role("button", name="Ask").click()

    assert ui_page.locator("#question").evaluate(
        "(element) => element.validity.valueMissing"
    )

    expect(ui_page.locator("#answer")).to_be_empty()

    mock_llm.stream.assert_not_called()
    mock_search.assert_not_called()


def test_ask_without_rag(ui_page, ui_app):
    _, mock_llm, mock_search = ui_app

    ui_page.get_by_label("Use RAG").uncheck()

    ui_page.get_by_label("Question").fill(
        "Who directed Jagten?"
    )

    ui_page.get_by_role("button", name="Ask").click()

    expect(ui_page.locator("#answer")).to_have_text(
        "Thomas Vinterberg."
    )

    expect(
        ui_page.locator("#sources li")
    ).to_have_count(0)

    expect(ui_page.locator("#status")).to_be_empty()

    mock_llm.stream.assert_called_once()
    mock_search.assert_not_called()


def test_ask_with_rag(ui_page, ui_app):
    _, _, mock_search = ui_app

    mock_search.return_value = [{
        "text": "Jagten (2012). directed by Thomas Vinterberg.",
        "score": 0.95,
    }]

    ui_page.get_by_label("Question").fill(
        "Who directed Jagten?"
    )

    ui_page.get_by_role("button", name="Ask").click()

    expect(ui_page.locator("#answer")).to_have_text(
        "Thomas Vinterberg."
    )

    expect(
        ui_page.locator("#sources li")
    ).to_have_count(1)

    expect(
        ui_page.locator("#sources li")
    ).to_have_text(
        "0.950 Jagten (2012). directed by Thomas Vinterberg."
    )

    mock_search.assert_called_once()


def test_no_relevant_sources(ui_page, ui_app):
    _, mock_llm, mock_search = ui_app

    mock_search.return_value = []

    ui_page.get_by_label("Question").fill(
        "What is the capital of Mars?"
    )

    ui_page.get_by_role("button", name="Ask").click()

    expect(ui_page.locator("#answer")).to_have_text(
        "The notes do not cover it."
    )

    expect(
        ui_page.locator("#sources li")
    ).to_have_count(0)

    mock_llm.stream.assert_not_called()


def test_streamed_answer(ui_page, ui_app):
    _, mock_llm, _ = ui_app

    mock_llm.stream.return_value = [
        Mock(content="Thomas"),
        Mock(content=" "),
        Mock(content="Vinterberg"),
        Mock(content="."),
    ]

    ui_page.get_by_label("Use RAG").uncheck()

    ui_page.get_by_label("Question").fill(
        "Who directed Jagten?"
    )

    ui_page.get_by_role("button", name="Ask").click()

    expect(ui_page.locator("#answer")).to_have_text(
        "Thomas Vinterberg."
    )

    expect(ui_page.locator("#status")).to_be_empty()


# Negative UI testing
def test_api_error(ui_page):
    ui_page.route(
        "**/ask",
        lambda route: route.fulfill(
            status=500,
            content_type="text/plain",
            body="Internal Server Error",
        ),
    )

    ui_page.get_by_label("Question").fill(
        "Who directed Jagten?"
    )

    ui_page.get_by_role("button", name="Ask").click()

    expect(ui_page.locator("#answer")).to_have_text(
        "Internal Server Error"
    )

    expect(ui_page.locator("#status")).to_be_empty()


def test_multiple_questions(ui_page, ui_app):
    _, mock_llm, mock_search = ui_app

    mock_search.return_value = [{
        "text": "Jagten (2012).",
        "score": 0.95,
    }]

    ui_page.get_by_label("Question").fill(
        "What is Jagten?"
    )

    ui_page.get_by_role("button", name="Ask").click()

    expect(ui_page.locator("#answer")).to_have_text(
        "Thomas Vinterberg."
    )

    expect(
        ui_page.locator("#sources li")
    ).to_have_count(1)

    expect(ui_page.locator("#status")).to_be_empty()

    mock_llm.stream.return_value = [
        Mock(content="A Danish movie.")
    ]

    ui_page.get_by_label("Use RAG").uncheck()

    ui_page.get_by_label("Question").fill(
        "What is Festen?"
    )

    ui_page.get_by_role("button", name="Ask").click()

    expect(ui_page.locator("#answer")).to_have_text(
        "A Danish movie."
    )

    expect(
        ui_page.locator("#sources li")
    ).to_have_count(0)


# Concurrency Testing
def test_overlapping_requests(ui_page, ui_app):
    _, mock_llm, _ = ui_app

    release_first = Event()

    def stream_answer(prompt):
        if prompt == "First question":
            yield Mock(content="First answer.")

            if not release_first.wait(timeout=30):
                raise TimeoutError(
                    "First request was not released"
                )

            yield Mock(content=" Outdated content.")
        else:
            yield Mock(content="Second answer.")

    mock_llm.stream.side_effect = stream_answer

    # Track completed submit handlers
    ui_page.evaluate("""
        () => {
            const form = document.forms[0]
            const original = form.onsubmit
            window.completedRequests = []

            form.onsubmit = async function(event) {
                const question = document
                    .getElementById("question").value

                try {
                    await original.call(this, event)
                } finally {
                    window.completedRequests.push(question)
                }
            }
        }
    """)

    ui_page.get_by_label("Use RAG").uncheck()

    try:
        # Start the first request
        ui_page.get_by_label("Question").fill(
            "First question"
        )

        ui_page.get_by_role("button", name="Ask").click()

        expect(ui_page.locator("#answer")).to_have_text(
            "First answer."
        )

        # Start the second request while the first is active
        ui_page.get_by_label("Question").fill(
            "Second question"
        )

        ui_page.get_by_role("button", name="Ask").click()

        expect(ui_page.locator("#answer")).to_have_text(
            "Second answer."
        )

        # Verify that the second request finishes first
        ui_page.wait_for_function("""
            () => window.completedRequests.includes(
                "Second question"
            )
        """)

        # Allow the outdated request to continue
        release_first.set()

        ui_page.wait_for_function("""
            () => window.completedRequests.includes(
                "First question"
            )
        """)

        # The outdated response must not overwrite the latest
        expect(ui_page.locator("#answer")).to_have_text(
            "Second answer."
        )

        expect(ui_page.locator("#status")).to_be_empty()

        assert mock_llm.stream.call_count == 2

    finally:
        release_first.set()


# Progressive Streaming Testing
def test_progressive_streaming(ui_page, ui_app):
    _, mock_llm, _ = ui_app

    release_remaining = Event()

    def stream_answer(prompt):
        yield Mock(content="Thomas")

        if not release_remaining.wait(timeout=30):
            raise TimeoutError("Stream was not released")

        yield Mock(content=" Vinterberg.")

    mock_llm.stream.side_effect = stream_answer

    ui_page.get_by_label("Use RAG").uncheck()

    ui_page.get_by_label("Question").fill(
        "Who directed Jagten?"
    )

    try:
        ui_page.get_by_role("button", name="Ask").click()

        # Verify that the partial answer is visible
        expect(ui_page.locator("#answer")).to_have_text(
            "Thomas"
        )

        # Generation must still be in progress
        expect(ui_page.locator("#status")).to_have_text(
            "Generating the answer."
        )

        # Release the remaining content
        release_remaining.set()

        expect(ui_page.locator("#answer")).to_have_text(
            "Thomas Vinterberg."
        )

        expect(ui_page.locator("#status")).to_be_empty()

        mock_llm.stream.assert_called_once()

    finally:
        release_remaining.set()


# Full System End-to-End Testing
@pytest.mark.parametrize(
    "notes",
    [False, True],
    ids=["rag_disabled", "rag_enabled"],
)
def test_full_user_journey_without_mocks(page, notes):
    page.goto("http://localhost:8000")

    expect(page).to_have_title("Ask")

    if notes:
        page.get_by_label("Use RAG").check()

        question = "Who directed Jagten (2012)?"
    else:
        page.get_by_label("Use RAG").uncheck()

        question = "Reply with only the word OK."

    page.get_by_label("Question").fill(question)

    with page.expect_response(
        lambda response: (
            response.url.endswith("/ask")
            and response.request.method == "POST"
        ),
        timeout=300_000,
    ) as response_info:
        page.get_by_role("button", name="Ask").click()

    assert response_info.value.status == 200

    expect(page.locator("#answer")).not_to_be_empty(
        timeout=300_000
    )

    expect(page.locator("#status")).to_be_empty(
        timeout=300_000
    )

    answer = page.locator("#answer").inner_text().strip()

    if notes:
        assert "thomas vinterberg" in answer.casefold(), (
            f"Unexpected answer: {answer!r}"
        )

        sources = page.locator("#sources li")

        assert 1 <= sources.count() <= 10

        assert any(
            "Jagten (2012)." in source
            and "Thomas Vinterberg" in source
            for source in sources.all_text_contents()
        )

    else:
        assert answer.rstrip(".").casefold() == "ok", (
            f"Unexpected answer: {answer!r}"
        )

        expect(
            page.locator("#sources li")
        ).to_have_count(0)