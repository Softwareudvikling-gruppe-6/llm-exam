
def test_llm_stream():
    from app import main

    chunks = []

    for chunk in main.llm.stream(
        "Reply with a short greeting."
    ):
        if isinstance(chunk.content, str) and chunk.content:
            chunks.append(chunk.content)

    assert chunks
    assert "".join(chunks).strip()
