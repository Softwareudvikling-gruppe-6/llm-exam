
import pytest
from hypothesis import given, strategies as st

from app.main import film_chunks

film_text = st.text(
    alphabet=st.characters(
        categories=("L", "N"),
        include_characters=" -'",
    ),
    min_size=1,
    max_size=50,
).map(str.strip).filter(bool)

film_year = st.integers(
    min_value=1900,
    max_value=2100,
).map(str)


def make_film(**fields):
    film = {
        "title": "Jagten",
        "year": "2012",
        "runtime": "",
        "director": "",
        "writers": "",
        "actors": "",
        "genres": "",
        "plot": "",
        "rating": "",
        "votes": "",
    }

    film.update(fields)
    return film


def test_complete_film():
    film = make_film(
        runtime="115",
        director="Thomas Vinterberg",
        writers="Tobias Lindholm",
        actors="Mads Mikkelsen; Thomas Bo Larsen",
        genres="Drama",
        plot="A teacher is accused. His life changes.",
        rating="8.3",
        votes="100000",
    )

    assert film_chunks(film) == [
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


@given(
    title=film_text,
    year=film_year,
)
def test_empty_optional_fields(title, year):
    film = make_film(
        title=title,
        year=year,
    )

    assert film_chunks(film) == [
        f"{title} ({year})."
    ]


@given(
    title=film_text,
    year=film_year,
    actors=st.lists(film_text, max_size=20),
    sentences=st.lists(film_text, max_size=20),
)
def test_all_chunks_preserve_film_identity(
    title, year, actors, sentences
):
    film = make_film(
        title=title,
        year=year,
        runtime="115",
        director="Thomas Vinterberg",
        writers="Tobias Lindholm",
        genres="Drama",
        actors="; ".join(actors),
        plot=". ".join(sentences),
        rating="8.3",
        votes="100000",
    )

    chunks = film_chunks(film)
    prefix = f"{title} ({year})."

    assert chunks
    assert all(
        chunk.startswith(prefix)
        for chunk in chunks
    )


@given(
    actors=st.lists(film_text, max_size=20),
)
def test_each_actor_has_its_own_chunk(actors):
    film = make_film(
        actors="; ".join(actors),
    )

    assert film_chunks(film) == [
        "Jagten (2012).",
        *[
            f"Jagten (2012). {actor}."
            for actor in actors
        ],
    ]


@given(
    sentences=st.lists(film_text, max_size=20),
)
def test_each_plot_sentence_has_its_own_chunk(sentences):
    film = make_film(
        plot=". ".join(sentences),
    )

    assert film_chunks(film) == [
        "Jagten (2012).",
        *[
            f"Jagten (2012). {sentence}."
            for sentence in sentences
        ],
    ]


@pytest.mark.parametrize(
    "plot",
    ["", " ", "\t", "\n", "   \t\n   "],
)
def test_blank_plot_creates_no_chunks(plot):
    film = make_film(plot=plot)

    assert film_chunks(film) == [
        "Jagten (2012)."
    ]
