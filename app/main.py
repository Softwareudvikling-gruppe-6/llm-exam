from os import environ

from fastapi import FastAPI, Request
from fastapi.templating import Jinja2Templates
from langchain_openai import ChatOpenAI
from pydantic import BaseModel

app = FastAPI()
llm = ChatOpenAI(model="local", api_key="local", base_url=environ["LLAMA_BASE_URL"])
templates = Jinja2Templates(directory="templates")


class Question(BaseModel):
    question: str


@app.get("/")
def page(request: Request):
    return templates.TemplateResponse(request, "index.html")


@app.post("/ask")
def ask(body: Question):
    return {"answer": llm.invoke(body.question).content}
