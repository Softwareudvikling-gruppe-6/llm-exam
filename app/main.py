import csv
import json
import re
import threading
from os import environ
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.responses import JSONResponse, RedirectResponse, StreamingResponse
from fastapi.templating import Jinja2Templates
from langchain_openai import ChatOpenAI, OpenAIEmbeddings
from pydantic import BaseModel

from app.auth import AuthStore, current_user, require_same_origin, require_user, router as auth_router
from app.store import Index, open_db, replace_all_raw

ROOT = Path(__file__).resolve().parents[1]
films_csv = Path(environ.get("FILMS_CSV", ROOT / "data" / "danish_movies.csv"))
app = FastAPI()
_llm_seed = int(environ["LLM_SEED"]) if environ.get("LLM_SEED") else None


def optional_number(name, kind):
    """Read a number from an environment variable, or None if it is not set."""
    value = environ.get(name, "").strip()
    return kind(value) if value else None


# Local llama.cpp by default. docker-compose.openrouter.yml sets LLM_MODEL and LLM_API_KEY to use OpenRouter instead.
llm_model = environ.get("LLM_MODEL") or "local"
llm_temperature = optional_number("LLM_TEMPERATURE", float)
llm = ChatOpenAI(
    model=llm_model,
    api_key=environ.get("LLM_API_KEY") or "local",
    base_url=environ["LLAMA_BASE_URL"],
    temperature=0.7 if llm_temperature is None else llm_temperature,
    seed=_llm_seed,
    max_tokens=optional_number("LLM_MAX_TOKENS", int),
    # Turn off thinking on OpenRouter. The local server already has it off.
    extra_body=None if llm_model == "local" else {"reasoning": {"effort": "none"}},
)
embeddings = OpenAIEmbeddings(
    model="local",
    api_key="local",
    base_url=environ["EMBED_BASE_URL"],
    check_embedding_ctx_length=False,
)
database_path = environ.get("CHUNKS_DB", ROOT / "chunks.sqlite")
db = open_db(database_path)
app.state.auth_store = AuthStore(database_path)
app.include_router(auth_router)
templates = Jinja2Templates(directory="templates")
index = None
loading = threading.Lock()


class Question(BaseModel):
    question: str
    notes: bool = True


@app.exception_handler(RequestValidationError)
async def validation_error(request: Request, exception: RequestValidationError):
    if request.url.path in ("/signup", "/login"):
        return JSONResponse(status_code=422, content={"detail": "Invalid credentials request."})
    return await request_validation_exception_handler(request, exception)


@app.get("/")
def page(request: Request):
    username = current_user(request)
    if username is None:
        return RedirectResponse("/login", status_code=303, headers={"Cache-Control": "no-store"})
    return templates.TemplateResponse(request, "index.html", {"username": username}, headers={"Cache-Control": "no-store"})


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


def film_title(text):
    head = text.split(".", 1)[0]
    title, sep, _year = head.rpartition(" (")
    return title if sep else ""


def notes_for(question, hits):
    """Notes whose own film is named in the question. A shorter title does not match inside a longer one."""
    kept = []
    for hit in hits:
        title = film_title(hit["text"])
        if title and re.search(rf"(?<!\w){re.escape(title)}(?!\w)", question, re.IGNORECASE):
            kept.append(hit)
    return kept


def states(question, text):
    """Whether the note says the question word for word. A year is the film's own year, not a year in its plot."""
    if re.fullmatch(r"\d{4}", question):
        return text.split(".", 1)[0].endswith(f"({question})")
    return re.search(rf"(?<!\w){re.escape(question)}(?!\w)", text, re.IGNORECASE) is not None


def search(question, database):
    query = embeddings.embed_query("search_query: " + question)
    stated = [i for i, text in enumerate(index.texts) if states(question, text)]
    if stated:
        return index.nearest(query, min_score=-1.0, among=stated)
    return notes_for(question, index.nearest(query, min_score=0.63))


@app.post("/ask", dependencies=[Depends(require_same_origin), Depends(require_user)])
def ask(body: Question):
    if not body.question:
        raise HTTPException(status_code=400, detail="Please enter a question.")
    if len(body.question) > 500:
        raise HTTPException(status_code=400, detail="Question must contain 1-500 characters.")

    def events():
        global index
        if not body.notes:
            yield json.dumps({"status": "Generating the answer."}) + "\n"
            yield json.dumps({"sources": []}) + "\n"
            for chunk in llm.stream(body.question):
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
        for chunk in llm.stream(prompt):
            text = chunk.content if isinstance(chunk.content, str) else ""
            if text:
                yield json.dumps({"delta": text}) + "\n"

    return StreamingResponse(events(), media_type="application/x-ndjson")
