# Weather-GPT

A multilingual weather and disaster alert assistant for India. Ask about the weather in plain language and get
answers grounded in forecast data and official alerts.

## Features

- **LangGraph agent** that calls tools for weather and alert data; it cannot supply coordinates or weather values itself.
- **Grounding check:** each sentence is compared with the tool data before it is sent. Unsupported numbers, units or
  alert colours are replaced by an answer written directly from the data.
- **Official alerts** from NDMA SACHET, matched to the user's place.
- **Mobile and web client** built with Expo.
- **Local or hosted models:** Ollama or Claude.

## Stack

FastAPI · LangGraph · PostgreSQL (PostGIS, pgvector) · Redis · Expo (React Native) · Docker Compose

## Run

```bash
cp .env.example .env
docker compose up -d --build
curl localhost:8000/ready
```

The default model is local, so [Ollama](https://ollama.com) must be running with `ollama pull qwen3:4b`.

Client:

```bash
cd client
npm install
npm start
```

See [server/README.md](server/README.md) for development, tests, settings and the agent design, and
[docs/PROBLEM.md](docs/PROBLEM.md) for the problem statement.

## Data credits

- Weather: [Open-Meteo](https://open-meteo.com/), CC BY 4.0 (free service is non-commercial only).
- Alerts: NDMA SACHET.
- Boundaries: LGD/BharatMaps through [DataMeet and ramSeraph](https://github.com/ramSeraph/indian_admin_boundaries), CC0 1.0.
