import csv
import json
from os import environ
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import StreamingResponse
from fastapi.templating import Jinja2Templates
from langchain_openai import ChatOpenAI, OpenAIEmbeddings
from pydantic import BaseModel

from app.store import nearest, open_db, replace_all

ROOT = Path(__file__).resolve().parents[1]
app = FastAPI()
llm = ChatOpenAI(model="local", api_key="local", base_url=environ["LLAMA_BASE_URL"])
embeddings = OpenAIEmbeddings(
    model="local",
    api_key="local",
    base_url=environ["EMBED_BASE_URL"],
    check_embedding_ctx_length=False,
)
db = open_db(ROOT / "chunks.sqlite")
templates = Jinja2Templates(directory="templates")
loaded = False


class Question(BaseModel):
    question: str
    notes: bool = True


@app.get("/")
def page(request: Request):
    return templates.TemplateResponse(request, "index.html")


def load_chunks():
    global loaded
    if loaded:
        return
    with (ROOT / "data" / "danish_movies.csv").open(encoding="utf-8", newline="") as handle:
        chunks = []
        for row in csv.DictReader(handle):
            bits = [f"{row['title']} ({row['year']}, {row['runtime']} min)" if row["runtime"] else f"{row['title']} ({row['year']})"]
            bits.append(f"directed by {row['director']}")
            if row["writers"]:
                bits.append(f"written by {row['writers']}")
            if row["actors"]:
                bits.append(f"Cast: {row['actors']}")
            if row["genres"]:
                bits.append(f"Genres: {row['genres']}")
            if row.get("plot"):
                bits.append(row["plot"])
            bits.append(f"IMDb rating {row['rating']} from {row['votes']} votes")
            chunks.append(". ".join(bits) + ".")
    replace_all(db, [(chunk, embeddings.embed_query("search_document: " + chunk)) for chunk in chunks])
    loaded = True


@app.post("/ask")
def ask(body: Question):
    def events():
        if not body.notes:
            yield json.dumps({"status": "Generating the answer."}) + "\n"
            yield json.dumps({"sources": []}) + "\n"
            for chunk in llm.stream(body.question):
                text = chunk.content if isinstance(chunk.content, str) else ""
                if text:
                    yield json.dumps({"delta": text}) + "\n"
            return
        if not loaded:
            yield json.dumps({"status": "Loading the notes."}) + "\n"
        load_chunks()
        yield json.dumps({"status": "Searching the notes."}) + "\n"
        found = nearest(db, embeddings.embed_query("search_query: " + body.question), min_score=0.63)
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
