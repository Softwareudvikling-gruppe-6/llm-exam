from os import environ

from fastapi import FastAPI
from fastapi.responses import HTMLResponse
from langchain_openai import ChatOpenAI
from pydantic import BaseModel

app = FastAPI()
llm = ChatOpenAI(model="local", api_key="local", base_url=environ["LLAMA_BASE_URL"])

PAGE = """<!doctype html>
<meta charset="utf-8">
<title>Ask</title>
<body style="background:white;color:black">
<form>
<input name="question" required>
<button>Ask</button>
</form>
<p id="answer"></p>
<script>
document.forms[0].onsubmit = async (event) => {
  event.preventDefault()
  const question = new FormData(event.target).get("question")
  const response = await fetch("/ask", {
    method: "POST",
    headers: {"Content-Type": "application/json"},
    body: JSON.stringify({question})
  })
  document.getElementById("answer").textContent = await response.text()
}
</script>
"""


class Question(BaseModel):
    question: str


@app.get("/", response_class=HTMLResponse)
def page():
    return PAGE


@app.post("/ask")
def ask(body: Question):
    return {"answer": llm.invoke(body.question).content}
