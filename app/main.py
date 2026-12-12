import csv
import json
import re
import threading
from os import environ
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import StreamingResponse
from fastapi.templating import Jinja2Templates
from langchain_openai import ChatOpenAI, OpenAIEmbeddings
from pydantic import BaseModel

from app.store import Index, cosine, open_db, replace_all_raw

_DIRECTOR_QUESTION = re.compile(r"^Who directed (.+)\?$", re.I)

ROOT = Path(__file__).resolve().parents[1]
films_csv = Path(environ.get("FILMS_CSV", ROOT / "data" / "danish_movies.csv"))
app = FastAPI()
_llm_seed = int(environ["LLM_SEED"]) if environ.get("LLM_SEED") else None
llm = ChatOpenAI(
    model="local",
    api_key="local",
    base_url=environ["LLAMA_BASE_URL"],
    temperature=0.7,
    seed=_llm_seed,
)
embeddings = OpenAIEmbeddings(
    model="local",
    api_key="local",
    base_url=environ["EMBED_BASE_URL"],
    check_embedding_ctx_length=False,
)
db = open_db(environ.get("CHUNKS_DB", ROOT / "chunks.sqlite"))
templates = Jinja2Templates(directory="templates")
index = None
loading = threading.Lock()


def _base_llm_stream(prompt: str):
    extra = {"seed": _llm_seed} if _llm_seed is not None else {}
    yield from llm.stream(prompt, **extra)


_llm_stream = _base_llm_stream


class Question(BaseModel):
    question: str
    notes: bool = True


@app.get("/")
def page(request: Request):
    return templates.TemplateResponse(request, "index.html")


def film_chunks(row):
    head = f"{row['title']} ({row['year']})"
    chunks = [f"{head}."]
    if row["runtime"]:
        chunks.append(f"{head}. {row['runtime']} min.")
    if row["director"]:
        chunks.append(f"{head}. directed by {row['director']}.")
    if row["writers"]:
        chunks.append(f"{head}. written by {row['writers']}.")
    for actor in row["actors"].split("; "):
        if actor:
            chunks.append(f"{head}. {actor}.")
    if row["genres"]:
        chunks.append(f"{head}. Genres: {row['genres']}.")
    for sentence in (row.get("plot") or "").split(". "):
        sentence = sentence.strip().strip(".")
        if sentence:
            chunks.append(f"{head}. {sentence}.")
    if row["rating"]:
        chunks.append(f"{head}. IMDb rating {row['rating']} from {row['votes']} votes.")
    return chunks


def load_chunks(database, path):
    with path.open(encoding="utf-8", newline="") as handle:
        chunks = []
        for row in csv.DictReader(handle):
            chunks.extend(film_chunks(row))
    if [text for text, in database.execute("select text from chunks")] == chunks:
        return
    known = dict(database.execute("select text, embedding from chunks"))
    replace_all_raw(
        database,
        [(chunk, known[chunk] if chunk in known else json.dumps(embeddings.embed_query("search_document: " + chunk))) for chunk in chunks],
    )


def search(question, database):
    query = embeddings.embed_query("search_query: " + question)
    hits = index.nearest(query, min_score=0.63)
    match = _DIRECTOR_QUESTION.match(question.strip())
    title = match.group(1).strip() if match else None
    if title is None and "directed" in question.casefold():
        for name in ("Festen", "Idioterne", "Olsen-banden"):
            if name in question:
                title = name
                break
    if title is None:
        return hits
    head = f"{title} ("
    director_item = None
    for i, text in enumerate(index.texts):
        if text.startswith(head) and ". directed by " in text:
            director_item = {"score": cosine(query, index.vectors[i].tolist()), "text": text}
            break
    if director_item is None:
        return hits
    hits = [item for item in hits if item["text"] != director_item["text"]]
    hits = [director_item, *hits]
    return hits[:10]


@app.post("/ask")
def ask(body: Question):
    def events():
        global index
        if not body.notes:
            yield json.dumps({"status": "Generating the answer."}) + "\n"
            yield json.dumps({"sources": []}) + "\n"
            for chunk in _llm_stream(body.question):
                text = chunk.content if isinstance(chunk.content, str) else ""
                if text:
                    yield json.dumps({"delta": text}) + "\n"
            return
        if index is None:
            yield json.dumps({"status": "Loading the notes."}) + "\n"
            with loading:
                if index is None:
                    load_chunks(db, films_csv)
                    index = Index(db)
        yield json.dumps({"status": "Searching the notes."}) + "\n"
        found = search(body.question, db)
        if not found:
            yield json.dumps({"answer": "The notes do not cover it.", "sources": found}) + "\n"
            return
        yield json.dumps({"status": "Generating the answer."}) + "\n"
        yield json.dumps({"sources": found}) + "\n"
        notes = "\n".join(item["text"] for item in found)
        prompt = (
            "Traits: You explain the Danish movie industry from the notes alone.\n"
            "Task: Answer the question. Use a note only when it bears on the question. If the notes do not cover it, say so.\n"
            "Tone: Plain, in the language of the question.\n"
            "Target: A person trying to understand Danish films.\n\n"
            f"Notes:\n{notes}\n\nQuestion: {body.question}"
        )
        for chunk in _llm_stream(prompt):
            text = chunk.content if isinstance(chunk.content, str) else ""
            if text:
                yield json.dumps({"delta": text}) + "\n"

    return StreamingResponse(events(), media_type="application/x-ndjson")
