import json
import os
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import httpx
import pytest
from pytest_bdd import given, parsers, then, when

from app.main import film_chunks
from dataset_collection.collect import APP_COLUMNS, write_dataset
from tests.bdd.fixture_collect import KNOWN_FILMS, collect_film, film_row
from tests.bdd.helpers import (
    answer_contains,
    answer_names,
    csv_row,
    read_ask_response,
    read_csv,
)


def set_dataset_rows(api_client, rows):
    _, main, films_path = api_client
    write_dataset(rows, films_path)
    main.index = None


def table_rows(datatable):
    headers = datatable[0]
    return [dict(zip(headers, row)) for row in datatable[1:]]


def ask(api_client, bdd_context, question: str):
    client, _, _ = api_client
    bdd_context["llm_called"] = False
    response = client.post("/ask", json={"question": question, "notes": True})
    bdd_context["last_status"] = response.status_code
    if response.status_code != 200:
        bdd_context["last_detail"] = response.json()["detail"]
        bdd_context["last_answer"], bdd_context["last_sources"] = "", []
        return
    bdd_context["last_answer"], bdd_context["last_sources"] = read_ask_response(response.text)


@given("a guest user")
def guest_user(bdd_context):
    bdd_context["role"] = "guest"


@given(parsers.parse('a guest user with the account "{username}"'))
def guest_with_account(username, api_client, bdd_context):
    client, _, _ = api_client
    assert client.post("/signup", json={"username": username, "password": "FilmFanPassword1"}).status_code == 201
    bdd_context["role"] = "guest"
    bdd_context["username"] = username


@given("a logged-in user")
def logged_in_user(api_client, bdd_context):
    client, _, _ = api_client
    credentials = {"username": "filmfan", "password": "FilmFanPassword1"}
    assert client.post("/signup", json=credentials).status_code == 201
    assert client.post("/login", json=credentials).status_code == 200
    bdd_context["role"] = "user"


@given("an empty dataset")
def empty_dataset(api_client, bdd_context):
    _, main, films_path = api_client
    films_path.write_text("", encoding="utf-8")
    main.films_csv = films_path
    main.index = None
    bdd_context["csv_loaded"] = True


@given(parsers.parse('the dataset does not contain "{title}"'))
def dataset_without(title, api_client, bdd_context):
    rows = [film_row(name) for name in KNOWN_FILMS if name != title]
    assert all(row["title"] != title for row in rows)
    set_dataset_rows(api_client, rows)
    bdd_context["csv_loaded"] = True


@given("the dataset contains these films:")
def dataset_table(datatable, api_client, bdd_context):
    rows = []
    for expected in table_rows(datatable):
        row = film_row(expected["title"])
        assert str(row["year"]) == str(expected["year"]), expected["title"]
        assert row["director"] == expected["director"], expected["title"]
        rows.append(row)
    set_dataset_rows(api_client, rows)
    bdd_context["csv_loaded"] = True


@given(parsers.parse('the dataset has more than ten facts about "{title}"'))
def many_facts_about(title, api_client):
    _, _, films_path = api_client
    row = csv_row(films_path, title)
    assert len(film_chunks(row)) > 10, title


@given(parsers.parse('a film row for "{title}" from {year:d} with all fields filled in'))
def film_row_filled(title, year, bdd_context):
    row = film_row(title)
    assert row["title"] == title
    assert str(row["year"]) == str(year)
    for column in APP_COLUMNS:
        assert str(row[column]).strip(), column
    bdd_context["film_row"] = row


def app_url():
    return os.environ.get("TEST_API_URL", "http://localhost:8000")


# The same test user as perf/locustfile.py.
PERF_USER = {"username": "locust_perf", "password": "locust-perf-password"}


@given(parsers.parse("{users:d} users using the app"))
def load_users(users, bdd_context):
    # The first question with notes builds the index, so it is asked here and the load starts on a warm app.
    with httpx.Client(base_url=app_url(), timeout=None) as client:
        assert client.post("/signup", json=PERF_USER).status_code in (201, 409)  # 409: the user already exists
        client.post("/login", json=PERF_USER).raise_for_status()
        warm_up = client.post("/ask", json={"question": "Who directed Gæsten (2026)?", "notes": True})
        bdd_context["cookies"] = dict(client.cookies)
    warm_up.raise_for_status()
    assert '"delta"' in warm_up.text, warm_up.text
    bdd_context["users"] = users


@when(parsers.parse('the film "{film}" is collected'))
def collect_film_step(film, api_client, bdd_context):
    _, main, films_path = api_client
    write_dataset([collect_film(film)], films_path)
    main.index = None
    bdd_context["last_collected_title"] = film


@when("the app builds chunks")
def build_chunks(bdd_context):
    bdd_context["chunks"] = film_chunks(bdd_context["film_row"])


@when(parsers.parse('the user asks "{question}"'))
def user_asks_question(question, api_client, bdd_context):
    ask(api_client, bdd_context, question)


@when(parsers.parse("the user asks a question of {length:d} characters"))
def user_asks_characters(length, api_client, bdd_context):
    ask(api_client, bdd_context, "x" * length)


@when(parsers.re(r"the guest signs up with a (?P<field>username|password) of (?P<length>\d+) characters"))
def signup_length(field, length, api_client, bdd_context):
    credentials = {"username": "filmfan", "password": "FilmFanPassword1"}
    credentials[field] = "a" * int(length)
    bdd_context["auth_response"] = api_client[0].post("/signup", json=credentials)


@when(parsers.parse('the guest signs up with the username "{username}"'))
def signup_username(username, api_client, bdd_context):
    bdd_context["auth_response"] = api_client[0].post("/signup", json={"username": username, "password": "FilmFanPassword1"})


@when(parsers.parse('the guest logs in as "{username}" with a wrong password'))
def login_wrong_password(username, api_client, bdd_context):
    bdd_context["auth_response"] = api_client[0].post("/login", json={"username": username, "password": "WrongPassword123"})


@when("the guest opens the question page")
def guest_opens_question_page(api_client, bdd_context):
    bdd_context["auth_response"] = api_client[0].get("/", follow_redirects=True)


@then("an account is created")
def account_created(api_client, bdd_context):
    assert bdd_context["auth_response"].status_code == 201
    assert api_client[1].app.state.auth_store.database.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 1


@then(parsers.parse('the message "{message}" is shown'))
def message_shown(message, bdd_context):
    if "auth_response" in bdd_context:
        assert bdd_context["auth_response"].json()["detail"] == message
        return
    assert bdd_context["last_detail"] == message


@then("no account is created")
def no_account_created(api_client):
    assert api_client[1].app.state.auth_store.database.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 0


@then("the guest stays on the login page")
def guest_stays_on_login_page(api_client, bdd_context):
    assert bdd_context["auth_response"].status_code == 401
    assert api_client[0].get("/", follow_redirects=True).url.path == "/login"


@then("the guest is sent to the login page")
def guest_sent_to_login_page(bdd_context):
    assert bdd_context["auth_response"].url.path == "/login"


@then("no question field is shown")
def no_question_field_shown(bdd_context):
    assert 'id="question"' not in bdd_context["auth_response"].text


def ask_once(question, cookies):
    """One user's question: seconds to the first answer text and to the full answer, or the error if it failed."""
    start, first = time.perf_counter(), None
    try:
        with httpx.stream("POST", app_url() + "/ask", json={"question": question, "notes": True}, cookies=cookies, timeout=None) as response:
            response.raise_for_status()
            for line in response.iter_lines():
                if first is None and line and json.loads(line).keys() & {"delta", "answer"}:
                    first = time.perf_counter() - start
    except httpx.HTTPError as error:  # kept as the result, so the Then steps count it and show it
        return f"{type(error).__name__}: {error}"
    return "no answer text" if first is None else (first, time.perf_counter() - start)


@when(parsers.parse("all {users:d} users ask a question at the same time"))
def ask_at_the_same_time(users, bdd_context):
    assert users == bdd_context["users"]
    questions = [row["question"] for row in read_csv(Path("perf/questions.csv"))]
    with ThreadPoolExecutor(users) as pool:
        asks = [pool.submit(ask_once, questions[n % len(questions)], bdd_context["cookies"]) for n in range(users)]
    bdd_context["results"] = [ask.result() for ask in asks]


@then("fewer than 1% of the requests fail")
def few_requests_fail(bdd_context):
    results = bdd_context["results"]
    failed = [result for result in results if isinstance(result, str)]
    assert len(failed) < 0.01 * len(results), Counter(failed)


def share_within(results, part, seconds):
    """The share of all questions whose first answer text (part 0) or full answer (part 1) came within the time."""
    return sum(not isinstance(result, str) and result[part] <= seconds for result in results) / len(results)


@then(parsers.parse("at least 95% of the answers start to appear within {seconds:d} seconds"))
def answers_start_fast(seconds, bdd_context):
    assert share_within(bdd_context["results"], 0, seconds) >= 0.95


@then(parsers.parse("at least 95% of the answers are complete within {seconds:d} seconds"))
def answers_complete_fast(seconds, bdd_context):
    assert share_within(bdd_context["results"], 1, seconds) >= 0.95


@then("the question is sent")
def question_is_sent(bdd_context):
    assert bdd_context["last_status"] == 200


@then("an answer starts to appear")
def answer_starts_to_appear(bdd_context):
    assert bdd_context["last_answer"]


@then("no question is sent")
def no_question_is_sent(bdd_context):
    assert bdd_context["last_status"] != 200
    assert not bdd_context["llm_called"]


@then(parsers.parse('the dataset contains "{title}" from {year:d}, directed by "{director}"'))
def dataset_contains(title, year, director, api_client):
    row = csv_row(api_client[2], title)
    assert str(row["year"]) == str(year)
    assert row["director"] == director


@then(parsers.parse("its runtime is {runtime:d} minutes"))
def runtime_is(runtime, api_client, bdd_context):
    row = csv_row(api_client[2], bdd_context["last_collected_title"])
    assert row["runtime"] == str(runtime)


@then(parsers.parse('its cast includes "{actor}"'))
def cast_includes(actor, api_client, bdd_context):
    row = csv_row(api_client[2], bdd_context["last_collected_title"])
    assert actor in row["actors"]


@then("its plot is not empty")
def plot_nonempty(api_client, bdd_context):
    assert csv_row(api_client[2], bdd_context["last_collected_title"])["plot"]


@then(parsers.parse('its plot mentions "{keyword}"'))
def plot_keyword(keyword, api_client, bdd_context):
    plot = csv_row(api_client[2], bdd_context["last_collected_title"])["plot"]
    assert keyword.casefold() in plot.casefold()


@then("every filled-in field of the row appears in a chunk")
def every_field_in_chunk(bdd_context):
    row = bdd_context["film_row"]
    chunks = bdd_context["chunks"]
    body = "\n".join(chunks)
    for column in APP_COLUMNS:
        value = str(row[column]).strip()
        assert value, column
        if column == "actors":
            for part in value.split("; "):
                assert any(part in chunk for chunk in chunks), part
        elif column == "plot":
            for sentence in value.split(". "):
                bit = sentence.strip().strip(".")
                if bit:
                    assert any(bit in chunk for chunk in chunks), bit
        else:
            assert value in body, column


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


@then(parsers.parse('every source belongs to "{film}"'))
def every_source(film, bdd_context):
    assert bdd_context["last_sources"]
    assert all(source["text"].startswith(f"{film} (") for source in bdd_context["last_sources"])


@then(parsers.re(r"^(?:at most 10|(?P<count>0)) sources are listed$"))
def sources_listed(bdd_context, count=None):
    listed = len(bdd_context["last_sources"])
    assert listed <= 10 if count is None else listed == int(count)


@then("the sources are ordered from most to least relevant")
def sources_ordered(bdd_context):
    scores = [source["score"] for source in bdd_context["last_sources"]]
    assert scores == sorted(scores, reverse=True)


@then(parsers.parse('the answer is "{text}"'))
def answer_is(text, bdd_context):
    assert bdd_context["last_answer"] == text


@then("the LLM is not called")
def llm_not_called(bdd_context):
    assert not bdd_context["llm_called"]


@then(parsers.re(r'^the answer contains "(?P<phrase>[^"]+)"$'))
def answer_has(phrase, bdd_context):
    assert answer_contains(bdd_context["last_answer"], phrase)


@then(parsers.parse('the answer does not name "{name}"'))
def answer_not_name(name, bdd_context):
    assert not answer_names(bdd_context["last_answer"], name)