import asyncio
import json
from unittest.mock import Mock

import pytest


@pytest.fixture
def rag_app(monkeypatch):
    monkeypatch.setenv("LLAMA_BASE_URL", "http://localhost:8080")
    monkeypatch.setenv("EMBED_BASE_URL", "http://localhost:8081")
    monkeypatch.setenv("CHUNKS_DB", ":memory:")

    from app import main

    mock_llm = Mock()
    mock_llm.stream.return_value = [
        Mock(content="Generated answer.")
    ]

    mock_search = Mock()

    monkeypatch.setattr(main, "llm", mock_llm)
    monkeypatch.setattr(main, "search", mock_search)
    monkeypatch.setattr(main, "index", Mock())

    return main, mock_llm, mock_search


async def collect_events(response):
    return [
        json.loads(chunk)
        async for chunk in response.body_iterator
    ]


# Decision Table Testing (DTT)
@pytest.mark.parametrize(
    "notes, sources, expected_search, expected_llm",
    [
        (False, [], False, True),
        (True, [], True, False),
        (True, [{"text": "Jagten (2012).", "score": 0.95}], True, True),
    ],
    ids=[
        "rag_disabled",
        "rag_enabled_no_sources",
        "rag_enabled_with_sources",
    ],
)
def test_ask_decision_table(
    rag_app, notes, sources, expected_search, expected_llm
):
    main, mock_llm, mock_search = rag_app

    question = "When was Jagten released?"
    mock_search.return_value = sources

    response = main.ask(
        main.Question(question=question, notes=notes)
    )

    events = asyncio.run(collect_events(response))

    assert mock_search.called == expected_search
    assert mock_llm.stream.called == expected_llm

    if not notes:
        mock_search.assert_not_called()
        mock_llm.stream.assert_called_once_with(question)

        assert {"sources": []} in events

    elif not sources:
        mock_search.assert_called_once_with(question, main.db)
        mock_llm.stream.assert_not_called()

        assert {
            "answer": "The notes do not cover it.",
            "sources": [],
        } in events

    else:
        mock_search.assert_called_once_with(question, main.db)
        mock_llm.stream.assert_called_once()

        prompt = mock_llm.stream.call_args.args[0]

        assert question in prompt
        for source in sources:
            assert source["text"] in prompt

        assert {"sources": sources} in events

    if expected_llm:
        assert {"delta": "Generated answer."} in events


# State Transition Testing
def test_rag_index_initialization_and_reuse(rag_app, monkeypatch):
    main, mock_llm, mock_search = rag_app

    mock_load_chunks = Mock()
    mock_index = Mock()
    mock_index_constructor = Mock(return_value=mock_index)

    monkeypatch.setattr(main, "index", None)
    monkeypatch.setattr(main, "load_chunks", mock_load_chunks)
    monkeypatch.setattr(main, "Index", mock_index_constructor)

    mock_search.return_value = [
        {"text": "Jagten (2012).", "score": 0.95}
    ]

    # First request initializes the index
    first_response = main.ask(
        main.Question(
            question="When was Jagten released?",
            notes=True,
        )
    )

    first_events = asyncio.run(collect_events(first_response))

    mock_load_chunks.assert_called_once_with(
        main.db, main.films_csv
    )
    mock_index_constructor.assert_called_once_with(main.db)

    assert main.index is mock_index
    assert {"status": "Loading the notes."} in first_events

    # Second request reuses the existing index
    second_response = main.ask(
        main.Question(
            question="Who directed Jagten?",
            notes=True,
        )
    )

    second_events = asyncio.run(collect_events(second_response))

    mock_load_chunks.assert_called_once_with(
        main.db, main.films_csv
    )
    mock_index_constructor.assert_called_once_with(main.db)

    assert main.index is mock_index
    assert {"status": "Loading the notes."} not in second_events

    assert mock_search.call_count == 2
    assert mock_llm.stream.call_count == 2

    assert {"delta": "Generated answer."} in first_events
    assert {"delta": "Generated answer."} in second_events


# Prompt Construction Testing
def test_rag_4t_prompt(rag_app):
    main, mock_llm, mock_search = rag_app

    question = "When was Jagten released?"

    sources = [
        {"text": "Jagten (2012).", "score": 0.95},
        {
            "text": "Jagten (2012). directed by Thomas Vinterberg.",
            "score": 0.90,
        },
    ]

    mock_search.return_value = sources

    response = main.ask(
        main.Question(question=question, notes=True)
    )

    events = asyncio.run(collect_events(response))

    expected_prompt = (
        "Traits: You explain the Danish movie industry "
        "from the notes alone.\n"
        "Task: Answer the question. Use a note only when it "
        "bears on the question. If the notes do not cover it, "
        "say so.\n"
        "Tone: Plain, in the language of the question.\n"
        "Target: A person trying to understand Danish films.\n\n"
        "Notes:\n"
        "Jagten (2012).\n"
        "Jagten (2012). directed by Thomas Vinterberg.\n\n"
        "Question: When was Jagten released?"
    )

    mock_llm.stream.assert_called_once_with(expected_prompt)

    assert {"sources": sources} in events
    assert {"delta": "Generated answer."} in events