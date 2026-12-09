import pytest

from playwright.sync_api import expect


TIMEOUT = 300_000


def test_page_elements(ui_page):
    expect(ui_page).to_have_title("Ask")

    expect(
        ui_page.get_by_label("Question")
    ).to_be_visible()

    expect(
        ui_page.get_by_role("button", name="Ask")
    ).to_be_visible()

    expect(
        ui_page.get_by_label("Use RAG")
    ).to_be_checked()


@pytest.mark.parametrize(
    "notes, question, expected",
    [
        (
            True,
            "Who directed Jagten (2012)?",
            "Thomas Vinterberg",
        ),
        (
            False,
            "Reply with only the word OK.",
            "OK",
        ),
    ],
    ids=["with_rag", "without_rag"],
)
def test_ask(ui_page, notes, question, expected):
    ui_page.get_by_label("Use RAG").set_checked(notes)

    ui_page.get_by_label("Question").fill(question)

    with ui_page.expect_response(
        lambda response: (
            response.url.endswith("/ask")
            and response.request.method == "POST"
        ),
        timeout=TIMEOUT,
    ) as response_info:
        ui_page.get_by_role(
            "button",
            name="Ask",
        ).click()

    response = response_info.value

    assert response.status == 200
    assert response.finished() is None

    expect(
        ui_page.locator("#status")
    ).to_be_empty(timeout=TIMEOUT)

    expect(
        ui_page.locator("#answer")
    ).to_contain_text(
        expected,
        ignore_case=True,
        timeout=TIMEOUT,
    )

    sources = ui_page.locator("#sources li")

    if notes:
        expect(
            sources.filter(
                has_text="Thomas Vinterberg"
            ).first
        ).to_be_visible(timeout=TIMEOUT)
    else:
        expect(sources).to_have_count(0)


def test_empty_question(ui_page):
    question = ui_page.get_by_label("Question")

    expect(question).to_be_empty()

    ui_page.get_by_role(
        "button",
        name="Ask",
    ).click()

    assert question.evaluate(
        "(element) => element.validity.valueMissing"
    )

    expect(
        ui_page.locator("#answer")
    ).to_be_empty()

    expect(
        ui_page.locator("#sources li")
    ).to_have_count(0)