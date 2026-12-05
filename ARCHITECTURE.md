# ARCHITECTURE: OmniTrace

Satu kode, satu unit, dari pabrik sampai konsumen.

Dokumen ini menjelaskan bagaimana sistem disusun dan kenapa. Semua yang ada di sini sesuai kode. Hal yang belum dibangun diberi label **[rencana]**.

## Daftar isi

1. [Gambaran sistem](#1-gambaran-sistem)
2. [Alur data: pabrik sampai konsumen](#2-alur-data-pabrik-sampai-konsumen)
3. [State machine](#3-state-machine)
4. [Model data (ERD)](#4-model-data-erd)
5. [Strategi konkurensi](#5-strategi-konkurensi)
6. [Strategi offline POS dan rekonsiliasi](#6-strategi-offline-pos-dan-rekonsiliasi)
7. [Pilihan teknologi](#7-pilihan-teknologi)
8. [Batasan prototipe dan cara scale](#8-batasan-prototipe-dan-cara-scale)

---

## 1. Gambaran sistem

OmniTrace adalah satu API (FastAPI) di atas satu database PostgreSQL. API ini melayani empat hal: pelacakan hologram per unit, stok dan order tanpa oversell, sinkronisasi kasir offline, dan Command Center. Konsol operasional (Vue 3) dan halaman verifikasi untuk konsumen memanggil API yang sama.

Kode API disusun dalam tiga lapis, sama di setiap modul:

- **Router** menerima request dan mengubah hasil menjadi respons. Tidak ada aturan bisnis di sini.
- **Service** memegang aturan bisnis dan batas transaksi (commit dan rollback). Tidak tahu soal HTTP.
- **Repository** hanya bicara dengan database.

```mermaid
flowchart LR
    subgraph Klien
        UI["Konsol operasional<br/>Vue 3 + frappe-ui"]
        HP["HP konsumen<br/>halaman verifikasi"]
        KASIR["Simulator kasir offline<br/>(halaman /kasir, IndexedDB)"]
    end

    subgraph API["FastAPI (satu proses)"]
        direction TB
        R["Router<br/>serial, stock, pos, loyalty,<br/>command_center, catalog"]
        S["Service<br/>aturan bisnis dan transaksi"]
        P["Repository<br/>SQL"]
        R --> S --> P
    end

    DB[("PostgreSQL 16<br/>constraint dan row lock")]

    UI -->|HTTPS + CORS| R
    HP -->|"GET /verify/{qr}"| R
    KASIR -.->|"POST /pos/sync"| R
    P --> DB
```

Catatan penempatan:

- API dan database berjalan di Docker (`docker-compose.yml`). UI berjalan di mesin pengembang lewat Vite.
- Untuk demo publik, UI dan API dapat dibuka lewat Cloudflare Tunnel. Itu pengaturan lokal, bukan bagian aplikasi.
- Tidak ada Redis, antrean, atau layanan lain. Semua koordinasi dilakukan oleh PostgreSQL (lihat bagian 5).

Modul di `app/`:

| Modul | Tanggung jawab |
|---|---|
| `serial/` | Batch, pembuatan serial, scan, verifikasi, deteksi anomali, laporan kebocoran |
| `stock/` | Stok, reservasi, order, karantina, koreksi stok |
| `pos/` | Sinkronisasi kasir, penanganan konflik |
| `loyalty/` | Klaim poin |
| `command_center/` | Ringkasan stok, DOI, alert |
| `catalog/` | Daftar lokasi, distributor, SKU untuk UI |

---

## 2. Alur data: pabrik sampai konsumen

```mermaid
sequenceDiagram
    autonumber
    participant Pabrik
    participant Gudang
    participant Distributor
    participant Kasir
    participant Konsumen
    participant API as OmniTrace API
    participant DB as PostgreSQL

    Pabrik->>API: POST /batches lalu /batches/{id}/generate
    API->>DB: simpan pallet, karton, unit (PRODUCED)

    Gudang->>API: POST /scan pallet (IN_WAREHOUSE)
    API->>API: verifikasi tanda tangan QR
    API->>DB: kunci baris, ubah status pallet dan isinya, catat scan

    Distributor->>API: POST /scan pallet (DISTRIBUTED + distributor)
    API->>DB: ubah status, simpan distributor, hitung anomali

    Kasir->>API: POST /pos/sync (transaksi, QR serial)
    API->>DB: kurangi stok, ubah serial ke SOLD, tandai konflik bila ada

    Konsumen->>API: GET /verify/{qr}
    API->>DB: baca status, catat scan, hitung anomali
    API-->>Konsumen: ASLI, MENCURIGAKAN, atau TIDAK DIKENAL

    Konsumen->>API: POST /loyalty/claim
    API->>DB: kunci serial, cek SOLD dan batas, simpan klaim, status CLAIMED
```

Hal penting dari alur ini:

- Tanda tangan QR diperiksa **sebelum** menyentuh database. Kode karangan langsung ditolak (D-11).
- Scan pallet atau karton memindahkan seluruh isinya lewat satu query rekursif. Hanya isi yang statusnya sama dengan induknya yang ikut (D-09).
- Setiap scan dicatat di `scan_events`, termasuk yang ditolak. Ini jejak audit.
- Anomali **tidak memblokir** perpindahan fisik. Scan ditandai `SUSPICIOUS` untuk diselidiki (D-12).
- Kalau scan membawa lat/lng, wilayah ditentukan **server** dari titik pusat dan radius (`app/serial/regions.py`). `region_code` dari klien diabaikan. Tanpa koordinat, nilai klien dipakai apa adanya (D-26).
- Klaim loyalty yang kena anomali tidak dibayar. Klaim itu masuk `held_claims` dan diputuskan operator lewat `POST /loyalty/held-claims/{id}/approve` atau `/reject`. Keputusan yang sama dua kali tidak berefek, keputusan berlawanan ditolak 409 (D-26).
- Laporan kebocoran membawa `low_sample` bila unit yang di-scan kurang dari 10, supaya persentase dari sampel kecil tidak dibaca sebagai bukti.

Format QR: `kode.hmac16`. Bagian `hmac16` adalah 16 karakter heksadesimal (64 bit) dari HMAC-SHA256 atas kode, dengan satu kunci (`HMAC_SECRET`).

---

## 3. State machine

### Hologram (serial)

Hanya maju satu langkah. Tidak ada lompatan dan tidak ada mundur (`SERIAL_TRANSITIONS` di `app/serial/service.py`).

```mermaid
stateDiagram-v2
    [*] --> PRODUCED: generate batch
    PRODUCED --> IN_WAREHOUSE: scan gudang
    IN_WAREHOUSE --> DISTRIBUTED: scan distributor
    DISTRIBUTED --> SOLD: transaksi kasir
    SOLD --> CLAIMED: klaim poin
    CLAIMED --> [*]
```

Percobaan yang melanggar urutan ditolak (409) dan dicatat sebagai `REJECTED`. Hanya level unit yang bisa `CLAIMED` lewat klaim poin.

### Order

(`ORDER_TRANSITIONS` di `app/stock/service.py`)

```mermaid
stateDiagram-v2
    [*] --> CREATED: POST /orders
    CREATED --> PAID: bayar
    CREATED --> CANCELLED: batal
    CREATED --> EXPIRED: lewat 15 menit
    PAID --> ALLOCATED: alokasi
    PAID --> CANCELLED: batal
    ALLOCATED --> FULFILLED: selesai
    ALLOCATED --> CANCELLED: batal
    CREATED --> NEEDS_COMPENSATION: kalah dari kasir
    PAID --> NEEDS_COMPENSATION: kalah dari kasir
    ALLOCATED --> NEEDS_COMPENSATION: kalah dari kasir
    NEEDS_COMPENSATION --> CANCELLED: refund
    NEEDS_COMPENSATION --> PAID: stok terlepas (D2C, pulih otomatis)
    FULFILLED --> [*]
    CANCELLED --> [*]
    EXPIRED --> [*]
```

Catatan:

- Transisi ke `NEEDS_COMPENSATION` tidak lewat API order. Itu dilakukan sinkronisasi POS saat kasir mengalahkan reservasi online (bagian 6).
- Batal dan expire melepas stok yang dikunci. Fulfill mengurangi stok fisik dan reservasi.
- Order yang tidak dibayar dalam 15 menit tidak dapat dibayar lagi. Pelepasan stoknya dijalankan lewat `POST /admin/expire-stale-orders`. Penjadwal otomatis adalah **[rencana]**.

---

## 4. Model data (ERD)

Sepuluh tabel dari sistem inti dan satu tabel audit koreksi stok (`app/models.py`).

```mermaid
erDiagram
    batches ||--o{ serial_units : "berisi"
    serial_units ||--o{ serial_units : "induk dari"
    distributors |o--o{ serial_units : "dialokasikan ke"
    serial_units ||--o| loyalty_claims : "diklaim sekali"
    serial_units ||--o{ held_claims : "klaim ditahan"
    serial_units ||..o{ scan_events : "tanpa FK"
    locations ||--o{ inventory : "menyimpan"
    locations ||--o{ order_items : "sumber barang"
    orders ||--|{ order_items : "berisi"
    locations ||--o{ pos_transactions : "outlet"
    locations ||--o{ stock_adjustments : "dikoreksi"

    batches {
        string id PK
        string sku
        datetime produced_at
        string mfg_location
    }
    serial_units {
        string code PK
        string level "UNIT CARTON PALLET"
        string parent_code FK
        string batch_id FK
        string status
        int allocated_distributor_id FK
        datetime updated_at
    }
    distributors {
        int id PK
        string name
        string region_code
    }
    scan_events {
        int id PK
        string serial_code "tanpa FK"
        datetime scanned_at
        float lat
        float lng
        string region_code
        string source
        string actor
        string result
        string reason
    }
    locations {
        int id PK
        string name
        string type "WAREHOUSE HUB OUTLET"
        string region_code
    }
    inventory {
        int id PK
        string sku
        int location_id FK
        int on_hand
        int reserved
        int quarantine
        int min_stock
        int online_buffer
    }
    orders {
        int id PK
        string channel
        string status
        string idempotency_key UK
        datetime created_at
        datetime expires_at
        string note
    }
    order_items {
        int id PK
        int order_id FK
        string sku
        int location_id FK
        int qty
    }
    pos_transactions {
        int id PK
        string client_txn_id UK
        int outlet_id FK
        json items
        datetime occurred_at
        datetime synced_at
        boolean conflict_flag
        string conflict_note
        datetime resolved_at
        string resolution_note
    }
    loyalty_claims {
        int id PK
        string serial_code FK, UK
        string account_id
        int points
        datetime claimed_at
    }
    held_claims {
        int id PK
        string serial_code FK
        string account_id
        string reason
        string status
        datetime created_at
        datetime resolved_at
        string resolution_note
    }
    stock_adjustments {
        int id PK
        string sku
        int location_id FK
        int previous_on_hand
        int new_on_hand
        string reason
        datetime created_at
    }
```

Pilihan desain yang perlu diketahui:

- **Constraint di database, bukan hanya di kode** (D-03). `inventory` memiliki CHECK `on_hand >= 0` dan `reserved + quarantine <= on_hand`. Kalau aplikasi salah, database menolak.
- **Enum disimpan sebagai teks dengan CHECK**, bukan tipe ENUM Postgres. Menambah nilai cukup mengubah CHECK.
- **`scan_events.serial_code` tanpa foreign key** dengan sengaja. Sistem harus bisa mencatat scan atas kode yang valid tanda tangannya tetapi tidak terdaftar. Ini bukti percobaan pemalsuan.
- **`sku` tidak punya tabel produk.** Ini penyederhanaan prototipe. SKU hanya teks di `batches`, `inventory`, dan `order_items`.
- **Tiga UNIQUE menjadi kunci idempotensi:** `orders.idempotency_key`, `pos_transactions.client_txn_id`, dan `loyalty_claims.serial_code`.
- **Indeks** untuk pembacaan UI dan Command Center ada di `models.py` (misalnya `ix_serial_batch_status`, `ix_orders_status_created`, `ix_pos_outlet_occurred`).
- **Skema dibuat dengan `create_all`**, tanpa migrasi (D-02). Perubahan skema di produksi memerlukan Alembic **[rencana]**.

---

## 5. Strategi konkurensi

Prinsip: **database yang menjaga kebenaran, bukan aplikasi.** Ada tiga alat, dipakai sesuai kebutuhan.

| Alat | Dipakai untuk | Lokasi |
|---|---|---|
| **Satu `UPDATE` atomik dengan syarat di `WHERE`** | Reservasi stok, karantina, pelepasan reservasi, pengurangan stok kasir | `app/stock/repository.py` (`try_reserve`, `add_quarantine`, `apply_physical_sale`) |
| **`SELECT ... FOR UPDATE` di dalam transaksi** | Logika beberapa langkah: transisi order, transisi serial, klaim loyalty, koreksi stok, peninjauan konflik, stok saat sync kasir | `get_order`, `get_serial`, `lock_inventory`, `get_transaction` |
| **UNIQUE constraint + `INSERT ... ON CONFLICT DO NOTHING`** | Idempotensi order, sync kasir, klaim poin | `insert_order_if_new`, `insert_txn_if_new`, `insert_claim` |

### Reservasi stok

```sql
UPDATE inventory
SET reserved = reserved + :qty
WHERE sku = :sku AND location_id = :loc
  AND on_hand - reserved - quarantine >= :qty
```

Kalau tidak ada baris yang berubah, stok tidak cukup. Cek dan ubah terjadi dalam satu perintah, jadi tidak ada celah di antara membaca dan menulis (D-05). Order beberapa item bersifat semua-atau-tidak-sama-sekali: kalau satu item gagal, seluruh transaksi di-rollback (D-07).

### Kenapa `SELECT FOR UPDATE` tidak dipakai untuk reservasi

Pola baca-lalu-tulis memegang kunci lebih lama dan butuh dua round-trip. Untuk satu syarat sederhana, satu `UPDATE` lebih singkat dan lebih mudah dijamin benar. `SELECT FOR UPDATE` dipakai hanya bila ada logika di antara baca dan tulis, misalnya memeriksa state machine.

### Pencegahan deadlock

Sinkronisasi kasir mengurutkan item per SKU sebelum mengunci baris stok, sehingga dua transaksi serentak mengunci baris dengan urutan yang sama (`app/pos/service.py`).

Aturan urutan kunci: **baris stok dulu, baru baris order.** Sinkronisasi kasir dan `transition_order` (batal, expire, fulfill) sama-sama mengikutinya. Urutan terbalik pernah menyebabkan deadlock dan ditemukan lewat review (D-24).

### Kenapa tidak memakai Redis lock atau antrean

- Kunci Redis harus tetap sinkron dengan database, dan menambah satu titik gagal.
- Kunci yang kedaluwarsa atau hilang saat proses mati dapat menyebabkan oversell. Constraint database tidak punya mode gagal itu.
- Antrean menambah komponen dan latensi tanpa menyelesaikan masalah kebenaran. Antrean berguna untuk volume, bukan untuk kebenaran.

Batas yang diakui: satu SKU yang sangat laris di satu lokasi akan antre di satu baris. Kapasitasnya dibatasi throughput satu baris (D-05).

### Bukti

`tests/test_stock_race.py` menjalankan 50 thread (sesi database terpisah) berebut 10 unit: tepat 10 berhasil, 40 ditolak, `reserved = 10`. Ada juga test klaim serentak, sync ganda, scan serial serentak, peninjauan konflik serentak, dan koreksi stok serentak. Semua berjalan di PostgreSQL asli (D-01).

---

## 6. Strategi offline POS dan rekonsiliasi

Prinsip: **penjualan di kasir adalah kenyataan fisik** (D-13). Sistem tidak pernah menolak transaksi kasir karena stok.

### Kontrak sinkronisasi

- Perangkat kasir membuat `client_txn_id` (UUID) untuk setiap transaksi dan menyimpannya saat offline.
- Saat koneksi pulih, perangkat mengirim batch ke `POST /pos/sync`.
- Setiap transaksi diproses dalam transaksi database sendiri. Satu yang rusak tidak menggagalkan yang lain.
- Hasil per transaksi: `APPLIED`, `CONFLICT`, `DUPLICATE`, atau `FAILED`.
- `client_txn_id` bersifat UNIQUE. Kiriman ulang menghasilkan `DUPLICATE` dan stok tidak berkurang dua kali. `FAILED` di-rollback penuh, jadi aman dikirim ulang (D-14).

### Rekonsiliasi saat stok kalah

```mermaid
sequenceDiagram
    autonumber
    participant K as Kasir offline
    participant O as Pembeli online
    participant API as OmniTrace API
    participant DB as PostgreSQL

    Note over K,API: Gerai punya 1 unit. Koneksi gerai putus.
    O->>API: POST /orders (1 unit)
    API->>DB: reserved naik 1, order CREATED
    K->>K: jual unit terakhir (disimpan lokal)
    Note over K,API: Koneksi pulih
    K->>API: POST /pos/sync
    API->>DB: kunci baris stok
    API->>DB: stok bebas dipakai dulu
    API->>DB: kalau kurang, lepas reservasi online
    API->>DB: order jadi NEEDS_COMPENSATION
    API->>DB: stok jadi 0, transaksi ditandai CONFLICT
    API-->>K: status CONFLICT
    Note over API,DB: Operator menangani dari menu POS: refund order, koreksi stok, tandai ditinjau
```

Urutan pengorbanan: stok bebas (ATP) dipakai dulu. Kalau kurang, reservasi online dilepas. Order yang **belum dibayar** dikorbankan lebih dulu, lalu yang sudah dibayar (terbaru dulu). Order `CREATED`, `PAID`, dan `ALLOCATED` bisa menjadi korban. Stok tidak pernah negatif (`apply_physical_sale` memotong di 0, dan CHECK menjaga sisanya).

### Penanganan konflik oleh operator (D-23)

Dari menu POS, klik transaksi berkonflik untuk:

1. membaca penyebab dan saran tindakan,
2. melihat order online yang kalah dan membatalkannya (`NEEDS_COMPENSATION` ke `CANCELLED`),
3. mengoreksi stok dengan nilai hasil hitung fisik (idempoten, tercatat di `stock_adjustments`),
4. menandai sudah ditinjau (`resolved_at`). Tanda `conflict_flag` tetap sebagai riwayat.

### Yang belum ada

- **Simulator kasir offline** (D-27): halaman `/kasir` menyimpan transaksi di IndexedDB, punya saklar offline, dan mengirim ulang otomatis dengan `client_txn_id` yang sama. **[rencana]** service worker dan aplikasi terpasang.
- **Safety buffer stok online** (D-27): `inventory.online_buffer`. Reservasi online memakai `on_hand - reserved - quarantine - online_buffer >= qty`, penjualan kasir tidak dibatasi.
- **Pemulihan otomatis order D2C** (D-25): saat stok terlepas (order dibatalkan atau kedaluwarsa), order D2C berstatus `NEEDS_COMPENSATION` di lokasi dan SKU yang sama dipesan ulang, urut dari yang paling lama, dan kembali ke status sebelum kalah (`orders.status_before_compensation`). Berjalan setelah pembatalan di-commit, dalam transaksi sendiri.
- **[rencana]** Alokasi ulang order yang kalah dari lokasi lain.
- **[rencana]** Pemrosesan sync berdasarkan `occurred_at`. Saat ini berdasarkan urutan kedatangan.
- Refund uang terjadi di luar sistem.

---

## 7. Pilihan teknologi

| Area | Dipilih | Alasan | Alternatif yang ditolak |
|---|---|---|---|
| Database | PostgreSQL 16 | Row lock, CHECK dan UNIQUE, recursive CTE, JSONB | SQLite (locking beda, test race tidak berarti), MongoDB (tanpa constraint relasional) |
| Bahasa dan framework | Python 3.12, FastAPI | Cepat dibangun, validasi lewat Pydantic, dokumentasi `/docs` otomatis | Django (lebih berat untuk API tipis) |
| Akses data | SQLAlchemy 2.x | Bisa mencampur ORM dan SQL mentah di titik yang butuh kontrol | ORM murni (reservasi atomik butuh SQL yang eksplisit) |
| Koordinasi stok | `UPDATE` atomik dan row lock | Tanpa komponen baru, kebenaran dijaga database | Redis lock, antrean pesan |
| Idempotensi | UNIQUE + `ON CONFLICT DO NOTHING` | Aman terhadap request serentak | Cek-lalu-simpan di kode (ada celah waktu) |
| Tanda tangan QR | HMAC-SHA256 | Murah, cukup mencegah kode karangan, tanpa lookup database | Tanda tangan asimetris (QR lebih panjang), UUID polos (mudah ditebak) |
| Skema | `create_all` | Cukup untuk prototipe (D-02) | Alembic (ditunda) |
| Test | pytest di Postgres asli | Perilaku lock dan constraint sama dengan produksi (D-01) | SQLite, mock database |
| Frontend | Vue 3 + frappe-ui | Mirip Frappe Desk yang dikenal tim operasional (D-22) | React atau template dashboard jadi |
| Runtime | Docker Compose untuk API dan database | Satu perintah, hasil sama di tiap mesin | Instalasi manual |

Dependency backend ada lima: `fastapi`, `uvicorn`, `sqlalchemy`, `psycopg`, dan `pydantic`. `pytest` dan `httpx` hanya untuk test.

---

## 8. Batasan prototipe dan cara scale

### Batasan saat ini

| Batasan | Dampak |
|---|---|
| Tanpa autentikasi dan otorisasi | Siapa pun bisa mengubah data. Audit tidak mencatat siapa yang bertindak. |
| QR statis | QR yang difoto bisa dipakai ulang. Hanya ada deteksi heuristik. |
| Satu kunci HMAC, tanda tangan 64 bit | Belum ada rotasi kunci. |
| Koordinat scan dikirim klien | Wilayah diturunkan server dari koordinat (D-26), tapi koordinat palsu yang konsisten masih lolos. |
| Pagination offset dan `COUNT` penuh | Lambat pada tabel sangat besar. |
| `/verify` publik tanpa batas per IP | Bisa dibanjiri sampai klaim sah ditahan (D-24). |
| Tanpa penjadwal | Order kedaluwarsa dibersihkan lewat endpoint admin. |
| Tanpa migrasi skema | Perubahan skema butuh reset atau Alembic. |

### Cara scale **[rencana, belum dibangun]**

| Titik tekanan | Langkah |
|---|---|
| `scan_events` tumbuh paling cepat | Partisi tabel per waktu, arsipkan data lama |
| Baca Command Center dan daftar mengganggu tulis | Read replica untuk query baca, tabel agregat penjualan harian |
| SKU laris mengantre di satu baris stok | Pecah stok per lokasi atau per slot, atau antrean untuk lonjakan |
| Volume sync kasir besar | Antrean (event queue) di depan `POST /pos/sync`, proses per outlet |
| Kunci tanda tangan bocor atau perlu diganti | Versi kunci di dalam QR, verifikasi dengan beberapa kunci aktif |
| Pagination lambat | Pagination berbasis kursor |
| Pemalsuan QR yang disalin | QR dinamis atau tanda tangan di tingkat kemasan |
| Akses tidak terkontrol | Autentikasi, peran (gudang, kasir, admin), dan audit siapa yang bertindak |

Daftar lengkap ide yang ditunda ada di bagian "Ditunda" pada [DECISIONS.md](DECISIONS.md). Alasan di balik tiap keputusan ada di D-01 sampai D-23.
