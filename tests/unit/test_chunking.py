import pytest


@pytest.fixture
def film_chunks(monkeypatch):
    monkeypatch.setenv("LLAMA_BASE_URL", "http://localhost:8080")
    monkeypatch.setenv("EMBED_BASE_URL", "http://localhost:8081")
    monkeypatch.setenv("CHUNKS_DB", ":memory:")

    from app.main import film_chunks

    return film_chunks


@pytest.fixture
def film():
    return {
        "title": "Jagten",
        "year": "2012",
        "runtime": "115",
        "director": "Thomas Vinterberg",
        "writers": "Tobias Lindholm",
        "actors": "Mads Mikkelsen; Thomas Bo Larsen",
        "genres": "Drama",
        "plot": "A teacher is accused. His life changes.",
        "rating": "8.3",
        "votes": "100000",
    }


def test_complete_film(film_chunks, film):
    expected = [
        "Jagten (2012).",
        "Jagten (2012). 115 min.",
        "Jagten (2012). directed by Thomas Vinterberg.",
        "Jagten (2012). written by Tobias Lindholm.",
        "Jagten (2012). Mads Mikkelsen.",
        "Jagten (2012). Thomas Bo Larsen.",
        "Jagten (2012). Genres: Drama.",
        "Jagten (2012). A teacher is accused.",
        "Jagten (2012). His life changes.",
        "Jagten (2012). IMDb rating 8.3 from 100000 votes.",
    ]

    assert film_chunks(film) == expected


# Equivalence Partitioning (EP)
@pytest.mark.parametrize("field, expected_removed", [
    ("runtime", 1),
    ("director", 1),
    ("writers", 1),
    ("actors", 2),
    ("genres", 1),
    ("plot", 2),
    ("rating", 1),
])
def test_empty_fields(
    film_chunks, film, field, expected_removed
):
    original_count = len(film_chunks(film))
    film[field] = ""

    assert len(film_chunks(film)) == (
        original_count - expected_removed
    )


# Equivalence Partitioning (EP)
@pytest.mark.parametrize("actors, expected", [
    ("", []),
    ("Mads Mikkelsen", [
        "Jagten (2012). Mads Mikkelsen."
    ]),
    ("Mads Mikkelsen; Thomas Bo Larsen", [
        "Jagten (2012). Mads Mikkelsen.",
        "Jagten (2012). Thomas Bo Larsen.",
    ]),
])
def test_actor_chunks(film_chunks, film, actors, expected):
    film["actors"] = ""
    base_chunks = film_chunks(film)

    film["actors"] = actors
    result = film_chunks(film)

    assert [chunk for chunk in result
            if chunk not in base_chunks] == expected


# Equivalence Partitioning (EP)
@pytest.mark.parametrize("plot, expected", [
    ("", []),
    ("First sentence.", [
        "Jagten (2012). First sentence."
    ]),
    ("First sentence. Second sentence.", [
        "Jagten (2012). First sentence.",
        "Jagten (2012). Second sentence.",
    ]),
])
def test_plot_chunks(film_chunks, film, plot, expected):
    film["plot"] = ""
    base_chunks = film_chunks(film)

    film["plot"] = plot
    result = film_chunks(film)

    assert [chunk for chunk in result
            if chunk not in base_chunks] == expected


def test_all_chunks_contain_title_and_year(film_chunks, film):
    result = film_chunks(film)

    assert all(
        chunk.startswith("Jagten (2012).")
        for chunk in result
    )


# Edge Case Testing
def test_empty_year(film_chunks, film):
    film["year"] = ""

    result = film_chunks(film)

    assert result[0] == "Jagten ()."

    assert all(
        chunk.startswith("Jagten ().")
        for chunk in result
    )


# Negative Testing
def test_missing_year(film_chunks, film):
    del film["year"]

    with pytest.raises(KeyError, match="year"):
        film_chunks(film)


# Special Character Testing
def test_special_characters(film_chunks, film):
    film["title"] = "Æblet, øen og åen"
    film["director"] = "Søren Kragh-Jacobsen"
    film["actors"] = "Nikolaj Lie Kaas; Sidse Babett Knudsen"
    film["plot"] = "En fortælling om kærlighed og håb."

    result = film_chunks(film)

    assert "Æblet, øen og åen (2012)." in result

    assert (
        "Æblet, øen og åen (2012). "
        "directed by Søren Kragh-Jacobsen."
    ) in result

    assert (
        "Æblet, øen og åen (2012). "
        "En fortælling om kærlighed og håb."
    ) in result

    assert all(
        chunk.startswith("Æblet, øen og åen (2012).")
        for chunk in result
    )


# Equivalence Partitioning (EP)
@pytest.mark.parametrize("plot, expected", [
    ("   ", []),
    ("\t\n", []),
    ("  First sentence.  ", [
        "Jagten (2012). First sentence.",
    ]),
    ("  First sentence.   Second sentence.  ", [
        "Jagten (2012). First sentence.",
        "Jagten (2012). Second sentence.",
    ]),
])
def test_plot_whitespace(film_chunks, film, plot, expected):
    film["plot"] = ""
    base_chunks = film_chunks(film)

    film["plot"] = plot
    result = film_chunks(film)

    assert [chunk for chunk in result
            if chunk not in base_chunks] == expected