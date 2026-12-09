import json
import re

from playwright.sync_api import expect


TIMEOUT = 300_000


def is_ask_request(request):
    return (
        request.url.endswith("/ask")
        and request.method == "POST"
    )


def submit_question(page, question):
    page.get_by_label("Question").fill(question)

    with page.expect_response(
        lambda response: is_ask_request(response.request),
        timeout=TIMEOUT,
    ) as response_info:
        page.get_by_role(
            "button",
            name="Ask",
        ).click()

    response = response_info.value

    assert response.status == 200
    assert response.finished() is None

    expect(
        page.locator("#status")
    ).to_be_empty(timeout=TIMEOUT)

    return [
        json.loads(line)
        for line in response.text().splitlines()
        if line.strip()
    ]


def generated_answer(events):
    return "".join(
        event["delta"]
        for event in events
        if "delta" in event
    )


def test_ask_with_rag(ui_page):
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

    events = submit_question(
        ui_page,
        "Who directed Jagten (2012)?",
    )

    expected_answer = generated_answer(events)

    assert expected_answer.strip()

    expect(
        ui_page.locator("#answer")
    ).to_have_text(expected_answer)

    returned_sources = [
        source
        for event in events
        for source in event.get("sources", [])
    ]

    assert 1 <= len(returned_sources) <= 10

    assert any(
        "Jagten (2012)." in source["text"]
        and "Thomas Vinterberg" in source["text"]
        for source in returned_sources
    )

    sources = ui_page.locator("#sources li")

    expect(sources).to_have_count(
        len(returned_sources)
    )

    for position, source in enumerate(returned_sources):
        expect(
            sources.nth(position)
        ).to_have_text(
            f"{source['score']:.3f} {source['text']}"
        )


def test_ask_without_rag(ui_page):
    ui_page.get_by_label("Use RAG").uncheck()

    events = submit_question(
        ui_page,
        "Reply with a short greeting.",
    )

    expected_answer = generated_answer(events)

    assert expected_answer.strip()

    expect(
        ui_page.locator("#answer")
    ).to_have_text(expected_answer)

    expect(
        ui_page.locator("#sources li")
    ).to_have_count(0)


def test_multiple_questions(ui_page):
    first_events = submit_question(
        ui_page,
        "Who directed Jagten (2012)?",
    )

    first_answer = generated_answer(first_events)

    assert first_answer.strip()

    expect(
        ui_page.locator("#answer")
    ).to_have_text(first_answer)

    assert ui_page.locator("#sources li").count() > 0

    ui_page.get_by_label("Use RAG").uncheck()

    second_events = submit_question(
        ui_page,
        "Write a short greeting.",
    )

    second_answer = generated_answer(second_events)

    assert second_answer.strip()

    expect(
        ui_page.locator("#answer")
    ).to_have_text(second_answer)

    expect(
        ui_page.locator("#sources li")
    ).to_have_count(0)


def test_empty_question(ui_page):
    question = ui_page.get_by_label("Question")
    ask = ui_page.get_by_role("button", name="Ask")

    requests = []

    def record_request(request):
        if is_ask_request(request):
            requests.append(request)

    ui_page.on("request", record_request)

    try:
        expect(question).to_be_empty()

        ask.click()

        assert question.evaluate(
            "(element) => element.validity.valueMissing"
        )

        expect(
            ui_page.locator("#answer")
        ).to_be_empty()

        expect(
            ui_page.locator("#sources li")
        ).to_have_count(0)

        assert not requests

    finally:
        ui_page.remove_listener(
            "request",
            record_request,
        )


def test_no_relevant_sources(empty_ui_page):
    expect(
        empty_ui_page.get_by_label("Use RAG")
    ).to_be_checked()

    submit_question(
        empty_ui_page,
        "Who directed Jagten?",
    )

    expect(
        empty_ui_page.locator("#answer")
    ).to_have_text(
        "The notes do not cover it."
    )

    expect(
        empty_ui_page.locator("#sources li")
    ).to_have_count(0)

    expect(
        empty_ui_page.locator("#status")
    ).to_be_empty()


def test_progressive_streaming(ui_page):
    ui_page.get_by_label("Use RAG").uncheck()

    answer = ui_page.locator("#answer")
    status = ui_page.locator("#status")

    ui_page.get_by_label("Question").fill(
        "Write a detailed explanation of filmmaking "
        "in at least ten sentences."
    )

    with ui_page.expect_response(
        lambda response: is_ask_request(response.request),
        timeout=TIMEOUT,
    ) as response_info:
        ui_page.get_by_role(
            "button",
            name="Ask",
        ).click()

    response = response_info.value

    assert response.status == 200

    expect(answer).to_contain_text(
        re.compile(r"\S"),
        timeout=TIMEOUT,
    )

    expect(status).to_have_text(
        "Generating the answer.",
        timeout=TIMEOUT,
    )

    partial_answer = answer.inner_text()

    assert response.finished() is None

    expect(status).to_be_empty(timeout=TIMEOUT)

    final_answer = answer.inner_text()

    events = [
        json.loads(line)
        for line in response.text().splitlines()
        if line.strip()
    ]

    assert final_answer == generated_answer(events)
    assert final_answer.startswith(partial_answer)
    assert len(final_answer) > len(partial_answer)
