# Contributing

You need [uv](https://docs.astral.sh/uv/), Node 24 and a PostgreSQL to test against.

```sh
uv sync
docker run -d -p 5432:5432 -e POSTGRES_PASSWORD=dev postgres:18-alpine
export STEPWELL_TEST_DATABASE_URL=postgresql+asyncpg://postgres:dev@localhost/postgres
uv run pytest -n auto          # each test process uses its own schema and removes it
```

To work on the web app, start the server, then `npm install && npm run dev` in `web/`.

Before a pull request:

```sh
uv run ruff format . && uv run ruff check . && uv run mypy && uv run pytest -n auto
cd web && npm run check && npm test
```

| Folder | |
| --- | --- |
| `src/stepwell/engine` | What a run does next (`rules.py`) and the transactions around it (`service.py`) |
| `src/stepwell/accounts` | People, teams, keys and settings |
| `src/stepwell/api` | HTTP |
| `sdk` | The Python SDK that customers install |
| `web` | The web app |

To change a table, edit the model and add a migration. A migration must work
while the previous release is still running: add first, remove in a later release.

Changes to `engine/rules.py` need a test for the crash as well as for the
success. `tests/test_worker_crashes.py` kills real processes. If you break a
safety rule on purpose, it must fail.
