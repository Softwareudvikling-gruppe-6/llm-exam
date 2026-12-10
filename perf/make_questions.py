"""Builds perf/questions.csv, the questions the simulated Locust users pick from.

Covered questions (covered=true) come from the project's experiments, where the app answered them correctly.
Uncovered questions (covered=false) are about anything but Danish films, so the app should give its fixed answer.
The random seed is fixed, so every run writes the same file:  python perf/make_questions.py
"""

import collections
import csv
import json
import random
from pathlib import Path

# Paths from the repo root, so the script works from any folder.
ROOT = Path(__file__).resolve().parent.parent
OUTPUT = ROOT / "perf" / "questions.csv"

rng = random.Random(42)

films = list(csv.DictReader(open(ROOT / "data" / "danish_movies.csv", encoding="utf-8")))
title_count = collections.Counter(film["title"] for film in films)
by_title_year = {(film["title"], str(film["year"])): film for film in films}


def film_is_usable(title, year):
    """True if the film is in the app's data and no other film has its title, so the question is not ambiguous."""
    return title_count[title] == 1 and (title, str(year)) in by_title_year


def cases_in(pattern):
    """Yield (file, case) for every line of the experiment files matching the pattern."""
    for path in sorted(ROOT.glob(pattern)):
        for line in open(path, encoding="utf-8"):
            yield path.relative_to(ROOT).as_posix(), json.loads(line)


# Experiment 08 tests titles shared by several films, so they are left out.
ambiguous = {case["title"] for _, case in cases_in("experiments_*/08_*/cases.jsonl") if "title" in case}

chosen = []        # (question, type, source file)
used_titles = set()


def pick_unused_films(candidates, count, kind):
    """Pick `count` random questions, at most one per film, so the questions vary."""
    candidates = [c for c in candidates if film_is_usable(c[1], c[2])]
    rng.shuffle(candidates)
    taken = 0
    for question, title, year, source in candidates:
        if title in used_titles or question in {c[0] for c in chosen}:
            continue
        used_titles.add(title)
        chosen.append((question, kind, source))
        taken += 1
        if taken == count:
            break
    assert taken == count, f"only {taken} {kind} questions found"


def without_ambiguous_titles(candidates):
    return [c for c in candidates if c[1] not in ambiguous]


# Director: the app named the right director and found the film's own note.
director = [
    (case["question"], case["title"], case["year"], source)
    for source, case in cases_in("experiments_qwen3/04_supported_vs_unsupported/cases.jsonl")
    if case.get("kind") == "director" and case.get("director_correct") and case.get("own_chunk_retrieved")
]
director += [
    (case["question"], case["title"], case["year"], source)
    for source, case in cases_in("experiments_gemma/04_supported_vs_unsupported/cases.jsonl")
    if case.get("kind") == "supported_director" and case.get("director_in_answer") and case.get("own_chunk_retrieved")
]
pick_unused_films(without_ambiguous_titles(director), 9, "director")

# Year: the app gave the right year.
year = [
    (case["question"], case["title"], case["year"], source)
    for source, case in cases_in("experiments_*/03_film_recall_rag_vs_regression/cases.jsonl")
    if case.get("target") == "year"
    and case.get("method") == "app_rag"
    and case.get("parsed") is not None
    and float(case["parsed"]) == float(case["true"])
]
pick_unused_films(without_ambiguous_titles(year), 8, "year")

# Rating: the app gave the right rating and found the film's own note.
rating = [
    (case["question"], case["title"], case["year"], source)
    for source, case in cases_in("experiments_qwen3/01_film_rating_rag_vs_regression/cases.jsonl")
    if case.get("method") == "app_rag" and case.get("parsed") == case.get("true") and case.get("own_chunk_retrieved")
]
pick_unused_films(without_ambiguous_titles(rating), 8, "rating")

# The experiments have no questions about actors, genre or plot, but the app has notes
# on them, so these questions are made from templates and the film data in experiment 11.
SOURCE_11 = "experiments_qwen3/11_rating_prediction_no_test_films/cases.jsonl"
film_rows = [case["film_row"] for _, case in cases_in(SOURCE_11)]
film_rows = [
    film for film in film_rows
    if film["title"] not in ambiguous
    and film_is_usable(film["title"], film["year"])
    and by_title_year[(film["title"], film["year"])]["actors"] == film["actors"]  # same data as the app
]


def title_with_year(film):
    return f"{film['title']} ({film['year']})"


# Actors, form 1: "Who plays <role> in <film>?" with the first actor's role.
who_plays = []
for film in film_rows:
    first_actor = film["actors"].split("; ")[0] if film["actors"] else ""
    if " as " in first_actor:
        _, role = first_actor.split(" as ", 1)
        if len(role) < 40 and ";" not in role:
            who_plays.append((f"Who plays {role} in {title_with_year(film)}?", film["title"], film["year"], SOURCE_11))
pick_unused_films(who_plays, 4, "actor")

# Actors, form 2: only films with at least four actors, so the answer is a real list.
which_actors = [
    (f"Which actors star in {title_with_year(film)}?", film["title"], film["year"], SOURCE_11)
    for film in film_rows if film["actors"].count("; ") >= 3
]
pick_unused_films(which_actors, 4, "actor")

genre = [
    (f"What genre is {title_with_year(film)}?", film["title"], film["year"], SOURCE_11)
    for film in film_rows if film["genres"]
]
pick_unused_films(genre, 8, "genre")

# Plot: only films with a real plot text, not just a one-line description.
plot = [
    (f"What is {title_with_year(film)} about?", film["title"], film["year"], SOURCE_11)
    for film in film_rows
    if film["plot"] and film["plot"].count(". ") >= 2 and "er en dansk" in film["plot"] and len(film["plot"]) > 200
]
pick_unused_films(plot, 9, "plot")

# Short "What is X?" questions scored over the app's 0.63 cut-off and got film notes
# (see README.md), so most uncovered questions are "How do I ...?" questions, which did not.
UNCOVERED = [
    "How do I descale an electric kettle?",
    "How do I bake sourdough bread?",
    "What is a good recipe for chicken curry?",
    "How much sugar goes into pancake batter?",
    "How do I unclog a kitchen sink?",
    "How do I fix a flat tire on a bicycle?",
    "How do I repot a houseplant?",
    "How do I reset my wifi router?",
    "How do I set up a printer on a laptop?",
    "How do I convert Celsius to Fahrenheit?",
]

covered = [question for question, _, _ in chosen]
assert len(covered + UNCOVERED) == len(set(covered + UNCOVERED)), "duplicate question"

with open(OUTPUT, "w", newline="", encoding="utf-8") as file:
    writer = csv.writer(file)
    writer.writerow(["question", "covered"])
    for question in covered:
        writer.writerow([question, "true"])
    for question in UNCOVERED:
        writer.writerow([question, "false"])

print(f"Wrote {len(covered)} covered and {len(UNCOVERED)} uncovered questions to {OUTPUT.relative_to(ROOT)}")
print(dict(collections.Counter(kind for _, kind, _ in chosen)))
