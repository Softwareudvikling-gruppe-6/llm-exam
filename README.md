# Danish film Q&A

A web app that answers questions about Danish films. It runs a local Gemma 3 4B instruct model through llama.cpp and, when Use RAG is on, retrieves short fact chunks stored in SQLite. The answer streams back with the retrieved sources and their similarity scores. The page has a Use RAG checkbox (on by default); turning it off sends the question to the model with no retrieved notes.

## Prerequisites

- Docker, with Compose
- For the default GPU setup in `docker-compose.yml`: an NVIDIA GPU and the NVIDIA Container Toolkit, so the `llama` service can use `runtime: nvidia` and `gpus: all`

## Installation

From the project directory:

```bash
docker compose up --build
```

This builds the `api` image from the `Dockerfile` and starts three services: `llama` (the answering model), `embed` (the embedding server), and `api` (the FastAPI app).

The first start needs access to Hugging Face so llama.cpp can download the model files listed under [Model setup](#model-setup). They are cached in `./models` on the host, which is mounted at `/root/.cache/huggingface` in the llama.cpp containers. Later starts reuse that cache. The `models/` directory is listed in `.gitignore` and `.dockerignore`.

## Configuration

There is no `.env` file. Service settings live in `docker-compose.yml`.

The `api` service receives:

- `LLAMA_BASE_URL=http://llama:8080/v1`
- `EMBED_BASE_URL=http://embed:8080/v1`

CUDA vs CPU: the `llama` service uses the `ghcr.io/ggml-org/llama.cpp:server-cuda` image with `runtime: nvidia`, `gpus: all`, and `LLAMA_ARG_N_GPU_LAYERS` / `LLAMA_ARG_N_GPU_LAYERS_DRAFT` set to `all`; for CPU-only inference, switch that service to the `server` image (the `embed` service already uses `ghcr.io/ggml-org/llama.cpp:server`) and drop the NVIDIA runtime, the `gpus` reservation, and those GPU-layer variables.

## Model setup

`docker-compose.yml` tells llama.cpp which Hugging Face files to load. No separate manual download step is required beyond starting Compose.

Answering model (`llama` service):

- `LLAMA_ARG_HF_REPO=ggml-org/gemma-3-4b-it-GGUF`
- `LLAMA_ARG_HF_FILE=gemma-3-4b-it-Q8_0.gguf`
- Speculative decoding: `LLAMA_ARG_SPEC_TYPE=draft-simple` with `LLAMA_ARG_SPEC_DRAFT_HF_REPO=ggml-org/gemma-3-1b-it-GGUF:Q4_K_M`
- Context size: 8192 (`LLAMA_ARG_CTX_SIZE`)
- `LLAMA_ARG_MMPROJ_AUTO=0`

Embedding model (`embed` service):

- `LLAMA_ARG_HF_REPO=nomic-ai/nomic-embed-text-v1.5-GGUF`
- `LLAMA_ARG_HF_FILE=nomic-embed-text-v1.5.Q4_K_M.gguf`
- `LLAMA_ARG_EMBEDDINGS=1`

## Loading RAG material

The source data is `data/danish_movies.csv`. The `Dockerfile` copies that file into the `api` image.

On the first request with Use RAG checked, the app reports "Loading the notes.", splits each film into short fact chunks (title and year, plus runtime, director, writers, each actor credit, genres, each plot sentence, and the IMDb rating when those fields are present), embeds them with the nomic model, and writes the text and vectors to `chunks.sqlite`. Later RAG requests in the same process reuse that store.

`chunks.sqlite` is created in the app working directory. It is not mounted as a volume in `docker-compose.yml`, so a new container starts with an empty store and will load the notes again on the first RAG request. The file is listed in `.gitignore`.

If you change `data/danish_movies.csv`, rebuild the `api` image so the new file is copied in.

## Starting the application

```bash
docker compose up --build
```

Open http://localhost:8000, enter a question, and submit. The `llama` server is also published at http://localhost:8080. Leave Use RAG checked to search the film notes, or uncheck it to send the question to the model without retrieval. Retrieved sources are listed under the answer with their scores. If no chunk reaches the similarity floor (0.63), the app replies "The notes do not cover it." and does not call the model.

## Testing

The tests are Python `unittest` modules in `tests/`. They are not copied into the Docker image, so run them on the host from the project root, with the packages in `requirements.txt` installed.

`tests/test_store.py` checks cosine similarity and the SQLite nearest-neighbour helper. It does not need the model servers:

```bash
python -m unittest tests.test_store
```

`tests/test_film_queries.py` loads `tests/fixtures/ten_films.csv` (ten rows copied from `data/danish_movies.csv`) through the app's chunking and search. Importing `app.main` requires the `LLAMA_BASE_URL` and `EMBED_BASE_URL` environment variables, and building the fixture embeddings needs a reachable embedding server. `docker-compose.yml` does not publish the `embed` service to a host port (only `llama` is published on port 8080), so point `EMBED_BASE_URL` at an embed server URL you can reach from the host.

You can also try the running app in the browser at http://localhost:8000, with Use RAG on or off.
