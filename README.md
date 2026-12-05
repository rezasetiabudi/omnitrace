# OmniTrace

Satu kode, satu unit, dari pabrik sampai konsumen.

## Menjalankan

```bash
git clone <repo-url> omnitrace && cd omnitrace
docker compose up -d --build
open http://localhost:8000/docs
```

## Menjalankan test

Test butuh Postgres dari docker compose (database `app_test`).

```bash
docker compose up -d db
python3.12 -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/pytest -v
```
