# Weather-GPT server

FastAPI service and alert worker. Requires Docker, and [uv](https://docs.astral.sh/uv/) for local development.

## Run everything

```bash
cp .env.example .env          # from the repository root
docker compose up -d --build
curl localhost:8000/ready
```

This starts PostGIS (host port 55432), Redis (56379), the API (8000) and one alert worker, applies migrations and loads
district boundaries.

## Develop

```bash
docker compose up -d db redis
cd server
uv sync
uv run alembic upgrade head && uv run python -m app.services.conversations && uv run python -m app.seed
uv run uvicorn app.main:app --reload
uv run python -m app.worker    # in another terminal; run only one
```

| Task | Command |
|---|---|
| Tests (use a separate `weather_test` database) | `uv run pytest` |
| Lint and format | `uv run ruff check . && uv run ruff format .` |
| New migration | `uv run alembic revision --autogenerate -m "message"` |
| Score the chat model | `uv run python evals/run.py [--engine graph\|classic]` |

## Settings

Environment variables with the prefix `WG_`; see `app/config.py`.

- **Chat model:** `WG_LLM_PROVIDER=ollama` runs locally. For Claude, set `anthropic` and `WG_ANTHROPIC_API_KEY`.
- **Agent engine:** `WG_AGENT_ENGINE=graph` is the LangGraph agent. `classic` is the original hand-written loop, kept for
  comparison; it has no saved chats.
- **Saved chats:** deleted `WG_CONVERSATION_DAYS` (30) days after their last use.
- **Push:** off by default. Matches are recorded as `dry_run` until `WG_PUSH_ENABLED=true`.

## How a chat answer is made

1. Official alerts for the user's place are sent first, straight from the database.
2. The model calls tools for data. It cannot supply coordinates or weather values itself.
3. Each sentence is checked against the tool data before it is sent. If a number, unit or alert colour is not in the
   data, the answer is replaced by one written directly from the data.

### The LangGraph agent

`app/agent/graph.py`; models are LangChain's `ChatOllama` or `ChatAnthropic` (`app/providers/chat_models.py`).

```
prepare -> model <-> tools
             |  \
             |   fallback   (failed check, model error, timeout, too many rounds)
             |  /
           finish
```

- **Saved:** the question, answer and time of the last 20 turns, in PostgreSQL (schema `agent`), written once per
  finished turn. Tool data and coordinates are not stored.
- **Old answers are not facts.** Earlier turns help the model understand a follow-up, but the checker accepts only
  figures from the current turn's data.
- **Access:** `POST /v1/conversations` returns a random token, sent back in the `X-Conversation` header. The server keeps
  only its hash. `GET` and `DELETE /v1/conversations/current` read and delete the chat. The worker removes expired ones.
- **Tracing:** LangChain can send prompts to LangSmith. That is off unless `LANGSMITH_TRACING` is set; leave it off for
  real users' chats.

## Data credits

- Weather: [Open-Meteo](https://open-meteo.com/), CC BY 4.0. The free service is for non-commercial use only.
- Alerts: NDMA SACHET. Confirm reuse terms before public release.
- Boundaries: LGD/BharatMaps through [DataMeet and ramSeraph](https://github.com/ramSeraph/indian_admin_boundaries),
  CC0 1.0, simplified. Two areas with no LGD code are not included. Check boundary-depiction rules before
  publishing a map.
