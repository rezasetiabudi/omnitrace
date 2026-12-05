# Decision Log
Format tiap entri:
## D-XX: Judul keputusan
- Tanggal/jam:
- Modul:
- Masalah:
- Opsi yang dipertimbangkan:
- Keputusan:
- Alasan:
- Trade-off / risiko:
- Dampak ke metrik bisnis (kalau ada):

## D-01: Test pakai PostgreSQL asli, bukan SQLite
- Tanggal/jam: 2026-12-05
- Modul: setup
- Masalah: Test konkurensi stok butuh perilaku locking dan constraint yang sama dengan production.
- Opsi yang dipertimbangkan: SQLite in-memory; PostgreSQL di Docker (database terpisah `app_test`).
- Keputusan: PostgreSQL 16 di Docker, database `app_test`.
- Alasan: SQLite mengunci seluruh file, bukan per baris, dan tidak mendukung SELECT FOR UPDATE. Test race condition di SQLite bisa lolos padahal di Postgres gagal (atau sebaliknya).
- Trade-off / risiko: Test butuh Docker jalan; sedikit lebih lambat.

## D-02: Skema dibangun dengan create_all, tanpa Alembic
- Tanggal/jam: 2026-12-05
- Modul: setup
- Masalah: Perlu skema database yang bisa dibangun ulang cepat.
- Opsi yang dipertimbangkan: Alembic migration; `Base.metadata.create_all()`.
- Keputusan: create_all saat startup app dan di setiap test.
- Alasan: Prototipe selalu mulai dari database kosong; migration menambah file dan langkah yang tidak memberi nilai di tahap ini.
- Trade-off / risiko: Perubahan skema di DB yang sudah berisi data tidak terkelola. Untuk production wajib pindah ke Alembic.

## Ditunda (ide bagus tapi di luar scope assignment)
- Alembic migration untuk perubahan skema di production.
