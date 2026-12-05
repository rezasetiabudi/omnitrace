# Aturan project
- Stack: Python 3.11, FastAPI, SQLAlchemy 2.x, PostgreSQL 16, pytest. Frontend di `frontend/` (Vue 3 + frappe-ui, Node 20, lihat D-22); demo juga lewat /docs dan scripts/demo.py.
- Prioritas: kejelasan > kepintaran. Fungsi kecil, nama deskriptif, tanpa abstraksi prematur.
- Komentar jelasin KENAPA sebuah keputusan diambil, bukan apa yang dilakukan baris itu.
- Setiap selesai modul: (1) jalankan semua test, (2) tambah entri ke DECISIONS.md, (3) commit dengan pesan jelas, (4) ringkas apa yang berubah dalam 5 baris dan tulis hal yang mungkin ditanyakan reviewer.
- Jangan menambah fitur di luar yang diminta. Kalau menemukan ide bagus, tulis di DECISIONS.md bagian "Ditunda".
- Konkurensi: semua perubahan stok lewat satu query atomic atau SELECT FOR UPDATE di dalam transaksi. Dilarang read-then-write tanpa lock.
- Semua endpoint yang mengubah data harus idempoten (idempotency key atau unique constraint).
- Dokumen (ARCHITECTURE.md, PRODUCT_DEFENSE.md) bahasa Indonesia, kalimat pendek, tanpa jargon yang nggak perlu.
