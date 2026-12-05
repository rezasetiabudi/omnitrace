# OmniTrace

Satu kode, satu unit, dari pabrik sampai konsumen.

Platform traceability dan omnichannel stock untuk consumer goods. Setiap unit produk punya kode unik pada hologram. Kode itu dipindai di setiap titik distribusi, sehingga sistem tahu posisi barang, stok yang bisa dijual, dan tanda-tanda pemalsuan.

## Dokumen

| Dokumen | Isi |
| --- | --- |
| [ARCHITECTURE.md](ARCHITECTURE.md) | Komponen, alur data, state machine, ERD, strategi konkurensi dan offline POS |
| [PRODUCT_DEFENSE.md](PRODUCT_DEFENSE.md) | Jawaban untuk 4 kasus operasional, batasan, dan pertanyaan presentasi |
| [DECISIONS.md](DECISIONS.md) | Log keputusan teknis (D-01 sampai D-23) dan daftar yang ditunda |
| [docs/PANDUAN_PENGGUNA.md](docs/PANDUAN_PENGGUNA.md) | Panduan memakai konsol untuk pengguna non-teknis |
| [docs/PRESENTATION_NOTES.md](docs/PRESENTATION_NOTES.md) | Alur demo 10 menit, keputusan utama, dan kelemahan yang diakui |

## Menjalankan (3 perintah)

Butuh Docker Desktop yang sedang jalan dan [nvm](https://github.com/nvm-sh/nvm) (frontend butuh Node 20.19 ke atas, versinya dikunci di `frontend/.nvmrc`).

```bash
git clone <repo-url> omnitrace
cd omnitrace
scripts/dev.sh
```

Script ini, berurutan:

1. Build dan start database + API di Docker.
2. Menunggu `/health` sampai siap.
3. Mengisi data contoh. Kalau database sudah berisi, langkah ini dilewati.
4. Memakai Node dari `.nvmrc`, menjalankan `npm install` kalau perlu, lalu menjalankan UI.

Setelah siap:

| Apa | Alamat |
| --- | --- |
| UI | http://localhost:5173 |
| API + dokumentasi interaktif | http://localhost:8000/docs |

Perintah lain:

```bash
scripts/dev.sh stop     # matikan database + API (data tetap ada)
scripts/dev.sh reset    # hapus SEMUA data lalu isi ulang (minta konfirmasi dulu)
```

UI dimatikan dengan `Ctrl+C`.

## Menjalankan test (1 perintah)

```bash
docker compose up -d db && python3.12 -m venv .venv && .venv/bin/pip install -q -r requirements.txt && .venv/bin/pytest
```

Test memakai PostgreSQL asli (database `app_test`, dibuat otomatis oleh Docker), bukan SQLite. Kunci baris dan constraint harus berperilaku seperti di produksi. Test tidak menyentuh database `app`.

Frontend: `cd frontend && nvm use && npm run build` (typecheck lalu build produksi).

## Demo skenario lewat terminal

```bash
docker compose up -d
.venv/bin/python -m scripts.demo
```

Demo menjalankan 4 skenario berurutan: gray-market, fraud poin loyalty, 50 pembeli rebutan 10 unit, dan split-brain POS. Hasilnya diringkas dengan Command Center.

> **Awas:** demo **menghapus seluruh data di database `app`** lalu mengisi ulang dengan data dasar, supaya hasilnya selalu sama. Jangan jalankan sebelum presentasi kalau kamu sedang memakai data contoh di UI. Sesudahnya, jalankan `scripts/dev.sh reset` untuk mengembalikan data skenario lengkap.

Data contoh lengkap (scan mencurigakan, order di tiap status, konflik POS, akun loyalty) dibuat oleh `scripts/seed.py` dan `scripts/seed_scenarios.py`. Daftar kasusnya ada di [docs/PRESENTATION_NOTES.md](docs/PRESENTATION_NOTES.md).

## Endpoint utama

Dokumentasi lengkap dan bisa dicoba ada di http://localhost:8000/docs.

| Area | Endpoint |
| --- | --- |
| **Hologram dan serial** | `POST /batches`, `POST /batches/{id}/generate`, `GET /serials/{code}/qr`, `POST /scan`, `GET /verify/{qr}`, `GET /serials/{code}` |
| **Deteksi penyimpangan** | `GET /anomalies`, `GET /scan-events`, `GET /distributors/{id}/leakage-report` |
| **Stok dan order** | `GET /stock/{sku}`, `GET /inventory`, `POST /orders` (butuh header `Idempotency-Key`), `GET /orders/{id}`, `POST /orders/{id}/{pay\|allocate\|fulfill\|cancel}` |
| **Operasi stok** | `POST /admin/quarantine`, `POST /admin/release-quarantine`, `POST /admin/inventory/adjust`, `POST /admin/expire-stale-orders`, `GET /admin/orders/needs-compensation` |
| **POS offline** | `POST /pos/sync`, `GET /pos/transactions`, `GET /pos/transactions/{id}/orders`, `POST /pos/transactions/{id}/resolve` |
| **Loyalty** | `POST /loyalty/claim`, `GET /loyalty/accounts/{id}/points`, `GET /loyalty/claims` |
| **Command Center** | `GET /command-center/stock` |
| **Katalog** | `GET /locations`, `GET /distributors`, `GET /skus`, `GET /batches`, `GET /serials` |

## Isi repo

- `app/`: API (Python 3.12, FastAPI, SQLAlchemy 2.x, PostgreSQL 16). Tiap modul berlapis router, service, repository.
- `frontend/`: konsol operasional (Vue 3 + frappe-ui, lihat D-22).
- `scripts/`: `dev.sh` (jalankan semua), `seed.py` dan `seed_scenarios.py` (data contoh), `demo.py` (demo terminal).
- `tests/`: test di PostgreSQL asli, termasuk race condition, state hologram, dan idempotensi sync.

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

Contoh nilai ada di `.env.example`. Jangan commit file `.env` yang asli.

| Variabel | Dipakai oleh | Default |
| --- | --- | --- |
| `DATABASE_URL` | API | `postgresql+psycopg://omnitrace:omnitrace@localhost:5432/app` |
| `TEST_DATABASE_URL` | Test | `postgresql+psycopg://omnitrace:omnitrace@localhost:5432/app_test` |
| `HMAC_SECRET` | API (tanda tangan QR) | `dev-secret-change-me` |
| `CORS_ORIGINS` | API (daftar origin UI, dipisah koma, tanpa `*`) | `http://localhost:5173` |
| `VITE_API_URL` | UI (alamat API) | `http://localhost:8000` |

Port UI harus tetap `5173`, karena itu origin yang diizinkan CORS. Vite sengaja dikunci ke port itu (`strictPort`) dan akan error kalau port sedang dipakai.

Ganti `HMAC_SECRET` kalau sistem dibuka ke luar mesin lokal. Nilai default hanya untuk pengembangan.

## Batasan yang perlu diketahui

Ini prototipe. Tidak ada login, QR bersifat statis, dan aplikasi kasir offline belum dibuat (yang ada kontrak di sisi server). Daftar lengkap dan rencana perbaikannya ada di [PRODUCT_DEFENSE.md](PRODUCT_DEFENSE.md) dan [ARCHITECTURE.md](ARCHITECTURE.md).

## Masalah yang sering muncul

- **`Docker is not running`**: buka Docker Desktop, tunggu sampai siap, ulangi.
- **Port 5173 atau 8000 sudah dipakai**: matikan proses yang memakainya (`lsof -i :5173`).
- **UI kosong dengan pesan "Tidak bisa menghubungi server API"**: API belum jalan, atau `VITE_API_URL` salah.
- **Error CORS di console browser**: UI tidak berjalan di `http://localhost:5173`, atau `CORS_ORIGINS` tidak memuat alamat UI.
- **`npm install` gagal karena versi Node**: jalankan `nvm install` di folder `frontend/`.
- **Kolom atau tabel baru tidak ada setelah `git pull`**: skema dibuat dengan `create_all` (tanpa migrasi), jadi jalankan `scripts/dev.sh reset`.
