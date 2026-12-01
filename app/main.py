import csv
from os import environ
from pathlib import Path

from fastapi import FastAPI, Request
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


@app.get("/")
def page(request: Request):
    return templates.TemplateResponse(request, "index.html")


def load_chunks():
    global loaded
    if loaded:
        return
    with (ROOT / "data" / "danish_movies.csv").open(encoding="utf-8", newline="") as handle:
        chunks = [
            f"{row['title']} ({row['year']}), directed by {row['director']}. Genres: {row['genres']}. IMDb rating {row['rating']} from {row['votes']} votes."
            for row in csv.DictReader(handle)
        ]
    replace_all(db, [(chunk, embeddings.embed_query("search_document: " + chunk)) for chunk in chunks])
    loaded = True


@app.post("/ask")
def ask(body: Question):
    load_chunks()
    found = nearest(db, embeddings.embed_query("search_query: " + body.question), min_score=0.7)
    notes = "\n".join(item["text"] for item in found)
    prompt = (
        "Traits: You answer only from the notes.\n"
        "Task: Answer the question. If the notes do not cover it, say so.\n"
        "Tone: Brief.\n"
        "Target: A person asking about a Danish movie.\n\n"
        f"Notes:\n{notes}\n\nQuestion: {body.question}"
    )
    return {"answer": llm.invoke(prompt).content, "sources": found}
