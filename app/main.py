from fastapi import FastAPI

app = FastAPI()


@app.get("/")
def ready():
    return {"status": "ok"}
