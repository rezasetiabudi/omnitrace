# OmniTrace

Satu kode, satu unit, dari pabrik sampai konsumen.

Isi repo:

- `app/`: API (Python 3.12, FastAPI, SQLAlchemy 2.x, PostgreSQL 16)
- `frontend/`: konsol operasional (Vue 3 + frappe-ui, lihat D-22 di `DECISIONS.md`)
- `scripts/`: `dev.sh` (jalankan semua), `seed.py` (data contoh), `demo.py` (demo lewat terminal)

## Kebutuhan

- Docker (Docker Desktop harus sedang jalan)
- [nvm](https://github.com/nvm-sh/nvm). Frontend butuh Node 20.19 ke atas, versinya dikunci di `frontend/.nvmrc`.

## Menjalankan semuanya (cara cepat)

```bash
git clone <repo-url> omnitrace && cd omnitrace
scripts/dev.sh
```

Script ini melakukan, berurutan:

1. Build dan start database + API di Docker.
2. Menunggu `/health` sampai siap.
3. Mengisi data contoh. Kalau database sudah berisi, langkah ini dilewati.
4. Memakai Node dari `.nvmrc`, menjalankan `npm install` kalau perlu, lalu menjalankan UI.

Setelah siap:

| Apa | Alamat |
| --- | --- |
| UI | http://localhost:5173 |
| API + dokumentasi | http://localhost:8000/docs |

Perintah lain:

```bash
scripts/dev.sh stop     # matikan database + API (data tetap ada)
scripts/dev.sh reset    # hapus SEMUA data lalu isi ulang (minta konfirmasi dulu)
```

UI dimatikan dengan `Ctrl+C`.

## Menjalankan manual

Pakai ini kalau ingin menjalankan tiap bagian sendiri.

**Database + API (Docker):**

```bash
docker compose up -d --build
docker compose exec app python -m scripts.seed      # data contoh
```

Seed menolak jalan kalau database sudah berisi. Tambahkan `--reset` hanya kalau memang mau menghapus semua data.

**Atau API jalan lokal, database di Docker** (enak untuk debugging):

```bash
docker compose up -d db
python3.12 -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/python -m scripts.seed
.venv/bin/uvicorn app.main:app --reload --port 8000
```

**Frontend:**

```bash
cd frontend
nvm use
npm install
npm run dev
```

## Konfigurasi

| Variabel | Dipakai oleh | Default |
| --- | --- | --- |
| `DATABASE_URL` | API | `postgresql+psycopg://omnitrace:omnitrace@localhost:5432/app` |
| `HMAC_SECRET` | API (tanda tangan QR) | `dev-secret-change-me` |
| `CORS_ORIGINS` | API (daftar origin UI, dipisah koma, tanpa `*`) | `http://localhost:5173` |
| `VITE_API_URL` | UI (alamat API) | `http://localhost:8000` |

Port UI harus tetap `5173`, karena itu origin yang diizinkan CORS. Vite sengaja dikunci ke port itu (`strictPort`) dan akan error kalau port sedang dipakai.

## Menjalankan test

Test butuh Postgres dari docker compose (database `app_test`).

```bash
docker compose up -d db
python3.12 -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/pytest -v
```

Frontend: `cd frontend && npm run build` (typecheck lalu build produksi).

## Demo lewat terminal

```bash
.venv/bin/python -m scripts.demo
```

## Masalah yang sering muncul

- **`Docker is not running`**: buka Docker Desktop, tunggu sampai siap, ulangi.
- **Port 5173 atau 8000 sudah dipakai**: matikan proses yang memakainya (`lsof -i :5173`).
- **UI kosong dengan pesan "Tidak bisa menghubungi server API"**: API belum jalan, atau `VITE_API_URL` salah.
- **Error CORS di console browser**: UI tidak berjalan di `http://localhost:5173`, atau `CORS_ORIGINS` tidak memuat alamat UI.
- **`npm install` gagal karena versi Node**: jalankan `nvm install` di folder `frontend/`.
