# multi-arch base; postgis/postgis has no arm64 build
FROM imresamu/postgis:17-3.5
RUN apt-get update && apt-get install -y --no-install-recommends postgresql-17-pgvector && rm -rf /var/lib/apt/lists/*
