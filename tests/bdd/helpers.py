import json
import re
from pathlib import Path

from dataset_collection import collect as col

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"
SLUGS = {"Festen": "festen", "Idioterne": "idioterne", "Olsen-banden": "olsen-banden"}


def row_from_captures(title: str) -> dict:
    slug = SLUGS[title]
    ent = json.loads((FIXTURES / "wikidata" / f"{slug}_entity.json").read_text(encoding="utf-8"))
    qid = next(key for key in ent["entities"] if key != "-")
    film = ent["entities"][qid]
    labs = json.loads(
        (FIXTURES / "wikidata" / f"{slug}_label_entities.json").read_text(encoding="utf-8")
    )["entities"]
    imdb = json.loads((FIXTURES / "imdb" / f"{slug}_subset.json").read_text(encoding="utf-8"))
    wiki = json.loads((FIXTURES / "dawiki" / f"{slug}_extract_query.json").read_text(encoding="utf-8"))
    extract = next(iter(wiki["query"]["pages"].values())).get("extract", "")
    tc = imdb["requested"][0]

    def lab(q):
        return col.label_of(labs.get(q, {}))

    princ = sorted(imdb["principals"][tc], key=lambda p: p["ordering"])
    names = imdb["names"]
    actors = []
    for p in princ:
        if p["category"] not in ("actor", "actress", "self"):
            continue
        name = names.get(p["nconst"], "")
        if not name:
            continue
        ch = p["characters"]
        if ch not in ("\\N", ""):
            try:
                role = json.loads(ch)[0]
            except json.JSONDecodeError:
                role = ch
            actors.append(f"{name} as {role}")
        else:
            actors.append(name)
    date = col.earliest_date(film)
    runtime = col.runtime_minutes(film)
    if runtime is None:
        basic = imdb["basics"][tc]
        runtime = int(basic["runtimeMinutes"]) if basic["runtimeMinutes"].isdigit() else ""
    plot_full, _ = col.plot_from_extract(extract)
    return {
        "title": col.label_of(film, ["da"]) or title,
        "year": str(date[0]) if date else "",
        "runtime": str(runtime),
        "director": ", ".join(lab(q) for q in col.item_ids(film, "P57") if lab(q)),
        "writers": ", ".join(lab(q) for q in col.item_ids(film, "P58") if lab(q)),
        "genres": ", ".join(lab(q) for q in col.item_ids(film, "P136") if lab(q)),
        "actors": "; ".join(actors),
        "rating": imdb["ratings"][tc]["rating"],
        "votes": imdb["ratings"][tc]["votes"],
        "plot": col.cut_at_sentence(plot_full),
    }


def fake_embedding(text: str) -> list[float]:
    payload = text.split(":", 1)[1].strip() if ":" in text[:20] else text
    films = ["Festen", "Idioterne", "Olsen-banden", "Jagten"]
    film = next((name for name in films if name in payload), None)
    vec = [0.0] * 8
    if film:
        index = films.index(film)
        vec[index] = 1.0
        if "directed by" in payload or "Who directed" in payload:
            vec[index + 4] = 1.0
    return vec


def read_ask_response(payload: str):
    import json

    answer = ""
    sources = []
    for line in payload.splitlines():
        if not line.strip():
            continue
        event = json.loads(line)
        if event.get("answer"):
            answer = event["answer"]
        if "sources" in event:
            sources = event["sources"]
        answer += event.get("delta", "")
    return answer.strip(), sources


def answer_contains(answer: str, phrase: str) -> bool:
    return phrase.casefold() in answer.casefold()


def answer_names(answer: str, phrase: str) -> bool:
  words = re.findall(r"[A-Za-zÀ-ÿ]+", phrase)
  return all(answer_contains(answer, word) for word in words)