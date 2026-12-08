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