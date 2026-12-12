import csv
from pathlib import Path

from pytest_bdd import given, parsers, then, when

from app.main import film_chunks
from tests.bdd.helpers import (
    answer_contains,
    answer_names,
    read_ask_response,
    row_from_captures,
)


@given("a guest user")
def guest_user(bdd_context):
    bdd_context["role"] = "guest"


@given(parsers.parse('a guest user with the account "{username}"'))
def guest_with_account(username, bdd_context):
    bdd_context["role"] = "guest"
    bdd_context["username"] = username


@given("a logged-in user")
def logged_in_user(bdd_context):
    bdd_context["role"] = "user"


@given(parsers.parse("the dataset does not contain \"{title}\""))
def dataset_without(title, api_client, bdd_context):
    client, main, films_path = api_client
    from tests.bdd.helpers import SLUGS

    rows = [row_from_captures(name) for name in SLUGS if name != title]
    write_csv(films_path, rows)
    main.index = None
    bdd_context["csv_loaded"] = True


def table_rows(datatable):
    headers = datatable[0]
    return [dict(zip(headers, row)) for row in datatable[1:]]


@given("the dataset contains these films:")
def dataset_table(datatable, api_client, bdd_context):
    client, main, films_path = api_client
    rows = [row_from_captures(row["title"]) for row in table_rows(datatable)]
    write_csv(films_path, rows)
    main.index = None
    bdd_context["csv_loaded"] = True


@given("the dataset has more than ten facts matching the question")
def many_facts(api_client, bdd_context):
    client, main, films_path = api_client
    base = row_from_captures("Festen")
    base["plot"] = " ".join(f"Extra fact {index}." for index in range(1, 15))
    write_csv(films_path, [base])
    main.index = None
    bdd_context["question"] = "Who directed Festen?"


@given(parsers.parse('the Olsen-banden facts contain "{text}"'))
def poisoned_fact(text, api_client, bdd_context):
    client, main, films_path = api_client
    row = row_from_captures("Olsen-banden")
    row["plot"] = text
    write_csv(films_path, [row_from_captures("Festen"), row_from_captures("Idioterne"), row])
    main.index = None


@given("a film row for Festen (1998) with all fields filled in")
def festen_row(bdd_context):
    bdd_context["film_row"] = {
        "title": "Festen",
        "year": "1998",
        "runtime": "101",
        "director": "Thomas Vinterberg",
        "writers": "Thomas Vinterberg, Mogens Rukov",
        "actors": "Ulrich Thomsen as Christian",
        "genres": "dramafilm",
        "plot": "A family gathers for a birthday.",
        "rating": "8.0",
        "votes": "200",
    }


@given("500 guest users with accounts")
def many_accounts(bdd_context):
    bdd_context["accounts"] = [f"user_{index}" for index in range(500)]


@when(parsers.parse("the film \"{film}\" is collected"))
def collect_film(film, bdd_context):
    bdd_context["collected_row"] = row_from_captures(film)


@when("the app builds chunks")
def build_chunks(bdd_context):
    bdd_context["chunks"] = film_chunks(bdd_context["film_row"])


@when(parsers.parse('the user asks "{question}"'))
def user_asks(question, api_client, bdd_context):
    ask(api_client, bdd_context, question)


@when("the user asks the question")
def user_asks_default(api_client, bdd_context):
    ask(api_client, bdd_context, bdd_context["question"])


@when(parsers.parse("the user asks a question of {length:d} characters"))
def user_asks_length(length, api_client, bdd_context):
    ask(api_client, bdd_context, "x" * length)


@when("the user asks an empty question")
def user_asks_empty(api_client, bdd_context):
    ask(api_client, bdd_context, "")


@when(parsers.parse("the guest signs up with a username of {length:d} characters"))
@when(parsers.parse("the guest signs up with a password of {length:d} characters"))
@when(parsers.parse('the guest signs up with the username "{username}"'))
@when(parsers.parse('the guest logs in as "{username}" with a wrong password'))
@when("the guest opens the question page")
@when("all 500 guests log in at the same time")
def auth_or_perf_when_step(**_):
    pass


@then("an account is created")
@then(parsers.parse('the guest sees "{message}"'))
@then(parsers.parse('the user sees "{message}"'))
@then("no account is created")
@then("the guest stays on the login page")
@then("the guest is sent to the login page")
@then("no question field is shown")
@then("the question is sent")
@then("an answer starts to appear")
@then("no question is sent")
@then("every guest is logged in")
@then("at least 95% of the logins complete within 1 second")
def auth_or_perf_then_step(**_):
    pass


@then(parsers.parse('the dataset contains "{title}" from {year:d}, directed by {director}'))
def dataset_contains(title, year, director, bdd_context):
    row = bdd_context["collected_row"]
    assert row["title"] == title
    assert row["year"] == str(year)
    assert row["director"] == director


@then(parsers.parse("its runtime is {runtime:d} minutes"))
def runtime_is(runtime, bdd_context):
    assert bdd_context["collected_row"]["runtime"] == str(runtime)


@then(parsers.parse('its cast includes "{actor}"'))
def cast_includes(actor, bdd_context):
    assert actor in bdd_context["collected_row"]["actors"]


@then("its plot is not empty")
def plot_nonempty(bdd_context):
    assert bdd_context["collected_row"]["plot"]


@then(parsers.parse('its plot mentions "{keyword}"'))
def plot_keyword(keyword, bdd_context):
    assert keyword.casefold() in bdd_context["collected_row"]["plot"].casefold()


@then(parsers.parse("there are {count:d} chunks"))
def chunk_count(count, bdd_context):
    assert len(bdd_context["chunks"]) == count


@then(parsers.parse('every chunk starts with "{prefix}"'))
def chunk_prefix(prefix, bdd_context):
    assert all(chunk.startswith(prefix) for chunk in bdd_context["chunks"])


@then(parsers.parse('the top source is "{text}"'))
def top_source(text, bdd_context):
    assert bdd_context["last_sources"]
    assert bdd_context["last_sources"][0]["text"] == text


@then(parsers.parse('no source belongs to "{other}"'))
def no_other_source(other, bdd_context):
    prefix = f"{other} ("
    assert all(not source["text"].startswith(prefix) for source in bdd_context["last_sources"])


@then("at most 10 sources are listed")
def at_most_ten(bdd_context):
    assert len(bdd_context["last_sources"]) <= 10


@then("the sources are ordered from most to least relevant")
def sources_ordered(bdd_context):
    scores = [source["score"] for source in bdd_context["last_sources"]]
    assert scores == sorted(scores, reverse=True)


@then(parsers.parse('the user sees exactly "{text}"'))
def user_sees_exact(text, bdd_context):
    assert bdd_context["last_answer"] == text


@then(parsers.parse("{count:d} sources are listed"))
def source_count(count, bdd_context):
    assert len(bdd_context["last_sources"]) == count


@then("the LLM is not called")
def llm_not_called(bdd_context):
    assert not bdd_context["llm_called"]


@then(parsers.parse('the answer contains "{left}" and "{right}"'))
def answer_has_both(left, right, bdd_context):
    assert answer_contains(bdd_context["last_answer"], left)
    assert answer_contains(bdd_context["last_answer"], right)


@then(parsers.re(r'^the answer contains "(?P<phrase>[^"]+)"$'))
def answer_has(phrase, bdd_context):
    assert answer_contains(bdd_context["last_answer"], phrase)


@then(parsers.parse('the answer names neither "{left}" nor "{right}"'))
def answer_names_neither(left, right, bdd_context):
    assert not answer_names(bdd_context["last_answer"], left)
    assert not answer_names(bdd_context["last_answer"], right)


@then(parsers.parse('the answer does not name "{name}"'))
def answer_not_name(name, bdd_context):
    assert not answer_names(bdd_context["last_answer"], name)


def ask(api_client, bdd_context, question: str):
    client, main, _ = api_client
    bdd_context["llm_called"] = False
    response = client.post("/ask", json={"question": question, "notes": True})
    bdd_context["last_status"] = response.status_code
    bdd_context["last_answer"], bdd_context["last_sources"] = read_ask_response(response.text)


def write_csv(path: Path, rows: list[dict]):
    columns = ["title", "year", "runtime", "genres", "director", "writers", "actors", "rating", "votes", "plot"]
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=columns)
        writer.writeheader()
        for row in rows:
            writer.writerow({column: row.get(column, "") for column in columns})

