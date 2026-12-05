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

## D-03: Skema: constraint di database, bukan hanya di kode
- Tanggal/jam: 2026-12-05
- Modul: skema (models.py)
- Masalah: Bug atau race condition di kode bisa menghasilkan stok negatif, order ganda, atau serial diklaim dua kali.
- Opsi yang dipertimbangkan: validasi di kode saja; CHECK/UNIQUE di DB sebagai tambahan.
- Keputusan: CHECK (`on_hand>=0`, `reserved>=0`, `reserved+quarantine<=on_hand`, `qty>0`) dan UNIQUE (`idempotency_key`, `client_txn_id`, `loyalty_claims.serial_code`, `inventory(sku,location_id)`) di level DB.
- Alasan: Kode bisa salah dan dua proses bisa berjalan serentak; DB adalah satu-satunya titik yang melihat semua penulisan. Constraint = pertahanan terakhir yang tidak bisa dilewati.
- Trade-off / risiko: Pelanggaran muncul sebagai IntegrityError, harus diterjemahkan jadi error yang ramah.
- Dampak ke metrik bisnis: Oversell dan double-claim secara struktural tidak mungkin tersimpan.

## D-04: Tambahan di luar daftar tabel awal
- Tanggal/jam: 2026-12-05
- Modul: skema
- Masalah: `inventory.location_id` dan `pos_transactions.outlet_id` butuh tabel acuan; command center perlu membedakan gudang/hub/outlet.
- Keputusan: Tabel `locations(type, region_code)`. Enum disimpan sebagai string + CHECK, bukan Postgres ENUM (tanpa Alembic, ALTER TYPE repot). `scan_events.serial_code` sengaja TANPA FK supaya scan serial palsu tetap tercatat sebagai bukti. Status order ditambah `NEEDS_COMPENSATION` untuk split-brain POS. Kolom tambahan: `scan_events.region_code/reason`, `orders.note`.
- Trade-off / risiko: `scan_events` bisa berisi kode yang tidak ada di `serial_units`; itu disengaja.

## D-05: Atomic UPDATE, bukan SELECT FOR UPDATE, untuk reservasi stok
- Tanggal/jam: 2026-12-05
- Modul: stock
- Masalah: 50 pembeli rebutan 10 unit; stok tidak boleh terjual lebih dari yang ada.
- Opsi yang dipertimbangkan: (a) SELECT FOR UPDATE lalu cek lalu UPDATE; (b) satu `UPDATE ... WHERE on_hand - reserved - quarantine >= :qty`; (c) lock Redis.
- Keputusan: (b). `rowcount == 0` berarti stok tidak cukup.
- Alasan: Cek dan ubah terjadi dalam satu statement, tidak ada celah di antara baca dan tulis. Satu round-trip, lock baris dipegang paling singkat, dan tidak butuh komponen baru.
- Trade-off / risiko: Aturan bisnis yang kompleks (mis. pilih lokasi terbaik) tidak muat di satu WHERE; untuk itu perlu SELECT FOR UPDATE. Baris "panas" (SKU laris di satu lokasi) tetap antre, kapasitasnya terbatas oleh throughput satu baris.
- Dampak ke metrik bisnis: Oversell = 0; tidak ada refund/kompensasi akibat stok fiktif.

## D-06: Idempotensi order lewat INSERT ... ON CONFLICT DO NOTHING
- Tanggal/jam: 2026-12-05
- Modul: stock
- Masalah: Klien mengirim ulang request (timeout, double-click). Cek-lalu-insert akan lolos dua kali kalau serentak.
- Keputusan: `INSERT ... ON CONFLICT (idempotency_key) DO NOTHING RETURNING id`. Kalau tidak ada baris kembali, order sudah ada; kembalikan yang lama (HTTP 200, bukan 201).
- Alasan: Unique index membuat request kedua menunggu transaksi pertama selesai, jadi tidak ada order ganda dan reservasi hanya naik sekali. Dibuktikan oleh test 20 request paralel.
- Trade-off / risiko: Key yang sama dengan isi request berbeda tetap mengembalikan order lama (tidak dibandingkan). Untuk production, simpan hash body dan tolak jika beda.

## D-07: Order multi-item all-or-nothing, dan lock order untuk transisi
- Tanggal/jam: 2026-12-05
- Modul: stock
- Keputusan: Seluruh order dibuat dalam satu transaksi; jika satu item gagal, rollback membatalkan order dan reservasi item lain. Item diurutkan (sku, lokasi) sebelum direservasi supaya dua order tidak saling tunggu melingkar (deadlock). Transisi status memakai `SELECT FOR UPDATE` pada baris order: dua cancel serentak bergiliran, yang kedua melihat CANCELLED dan ditolak, jadi reservasi tidak dilepas dua kali.
- Alasan: Di sini FOR UPDATE dipakai karena yang dijaga adalah state machine order (baca status lalu putuskan), bukan sekadar angka stok.
- Trade-off / risiko: Reservasi dibuat saat order CREATED (bukan saat PAID); order yang tidak dibayar menahan stok sampai expired (TTL 15 menit, `expire_stale_orders`, tanpa scheduler).

## D-08: Hasil test race condition
- Tanggal/jam: 2026-12-05
- Modul: stock (tests/test_stock_race.py)
- Hasil: 50 thread (session terpisah) rebutan stok 10 -> tepat 10 sukses, 40 ditolak, reserved=10, ATP=0. 20 request key sama -> 1 order, reserved naik 1. Cancel 2x (berurutan dan paralel) -> reservasi dilepas sekali. Expired melepas reservasi. Order multi-item atomik. Fulfill mengurangi on_hand dan reserved.
- Bug ditemukan: tidak ada bug di kode stok pada run pertama. Satu kegagalan berasal dari helper test (filter per lokasi tidak cukup saat ada dua SKU), sudah diperbaiki. Suite dijalankan 3x berturut-turut untuk memastikan tidak flaky.

## D-09: Cascade status dari pallet/karton ke anak, hanya untuk anak yang statusnya sama
- Tanggal/jam: 2026-12-05
- Modul: serial
- Masalah: Gudang tidak mungkin memindai 10.000 unit satu per satu saat satu pallet keluar.
- Opsi yang dipertimbangkan: scan semua unit; cascade ke seluruh keturunan tanpa syarat; cascade hanya ke anak yang statusnya sama dengan induk.
- Keputusan: Scan pallet/karton memindahkan semua keturunannya dalam satu transaksi (recursive CTE + satu UPDATE), tapi hanya anak yang statusnya masih sama dengan induk sebelum transisi.
- Alasan: Satu scan = satu pergerakan fisik. Anak yang sudah lebih maju (karton dibuka, unit dijual eceran) tidak ditarik mundur atau dimajukan paksa.
- Trade-off / risiko: Hologram unit ikut "dikirim" walau belum benar-benar dipindai satu per satu; kalau isi karton ditukar/dibuka, status unit bisa tidak mencerminkan fisik. Mitigasi: scan unit saat kasir (SOLD) tetap menjadi bukti per unit.
- Dampak ke metrik bisnis: Scan per pallet 1 aksi, bukan ribuan; biaya operasional gudang turun.

## D-10: Threshold anomali
- Tanggal/jam: 2026-12-05
- Modul: serial/anomaly
- Keputusan: Semua di `app/serial/anomaly_config.py`. Kecepatan maks 120 km/jam; jarak minimum 5 km (di bawahnya dianggap noise GPS); scan berulang > 5x dalam 24 jam; gray-market = region scan berbeda dari `region_code` distributor.
- Alasan: 120 km/jam kira-kira kecepatan darat realistis. Kurang dari 5 km sering hanya akurasi GPS. Konsumen wajar scan beberapa kali (cek, klaim, tunjuk ke teman).
- Trade-off / risiko (false positive): Konsumen bepergian naik pesawat membawa produk (Jakarta-Surabaya 1,5 jam = ~440 km/jam) akan terflag. Pembeli yang sama scan di dua kota karena dua perangkat/GPS meleset juga. Hasilnya hanya MENCURIGAKAN (peringatan), tidak memblokir klaim. Gray-market: distributor lintas wilayah yang sah (mutasi stok resmi) akan terflag sampai ada izin lintas wilayah.
- Dampak ke metrik bisnis: false-positive rate perlu dipantau; threshold dapat dituning tanpa mengubah kode.

## D-11: Tanda tangan QR diverifikasi sebelum menyentuh DB
- Tanggal/jam: 2026-12-05
- Modul: serial
- Keputusan: QR = `kode.hmac16` (HMAC-SHA256, 16 hex, secret dari env, `compare_digest`). QR dengan tanda tangan salah ditolak tanpa query dan tanpa scan_event.
- Alasan: Kode yang dikarang tidak bisa lolos tanpa secret, dan penyerang tidak bisa membanjiri tabel `scan_events` dengan sampah. Kode bertanda tangan sah tapi tidak terdaftar (mis. kebocoran secret atau serial dari batch yang dihapus) justru dicatat sebagai UNKNOWN karena itu sinyal serius.
- Trade-off / risiko: Percobaan QR palsu murni tidak terekam (tidak ada jejak statistik pemalsu). Satu secret global: kalau bocor, semua QR bisa dipalsukan; perlu rotasi kunci (ditunda).

## D-12: Anomali tidak menolak transisi fisik
- Tanggal/jam: 2026-12-05
- Modul: serial
- Keputusan: Pada `/scan` (petugas), anomali hanya menandai event SUSPICIOUS; transisi tetap berjalan. Pada `/verify` (konsumen), anomali mengubah vonis jadi MENCURIGAKAN.
- Alasan: Barang fisik sudah berpindah; menolak mencatat membuat data menyimpang dari kenyataan. Yang dijaga adalah urutan status (REJECTED), bukan lokasi.
- Trade-off / risiko: Leakage report bergantung pada scan per unit; unit yang tidak pernah discan tidak punya bukti lokasi, sehingga penyebutnya hanya unit yang sudah discan.

## D-13: Kasir menang (cashier wins) pada split-brain
- Tanggal/jam: 2026-12-05
- Modul: pos
- Masalah: Gerai offline menjual unit terakhir; server yang tidak tahu itu menerima order online untuk unit yang sama.
- Opsi yang dipertimbangkan: (a) kasir menang, order online dikompensasi; (b) siapa yang tiba di server lebih dulu menang; (c) tolak transaksi offline kalau stok tidak cukup.
- Keputusan: (a). Transaksi POS tidak pernah ditolak karena stok. Stok bebas (ATP) dipakai dulu; kalau kurang, reservasi online dilepas dan order-nya jadi `NEEDS_COMPENSATION`. Order yang belum dibayar dikorbankan lebih dulu, lalu yang sudah dibayar (terbaru dulu).
- Alasan: Barang sudah keluar dari rak dan uangnya sudah diterima; menolak berarti sistem berbohong soal kenyataan. (b) membuat hasilnya tergantung kualitas sinyal gerai. (c) mustahil karena pembeli sudah pergi membawa barang.
- Trade-off / risiko: Pelanggan online bisa kecewa setelah membayar; butuh proses kompensasi (refund / ambil dari lokasi lain / backorder). Saat ini hanya refund (NEEDS_COMPENSATION -> CANCELLED); re-alokasi otomatis ditunda. Mitigasi di desain: safety buffer stok online per gerai.
- Dampak ke metrik bisnis: conflict rate, waktu resolusi kompensasi, biaya kompensasi.

## D-14: Idempotensi sync dan atomisitas per transaksi
- Tanggal/jam: 2026-12-05
- Modul: pos
- Keputusan: `client_txn_id` (UUID dari kasir) UNIQUE + `INSERT ... ON CONFLICT DO NOTHING`; konflik = DUPLICATE tanpa efek samping. Tiap transaksi di batch punya transaksi DB sendiri: gagal di tengah -> rollback transaksi itu saja (termasuk baris `pos_transactions`, jadi kasir bisa kirim ulang), yang lain tetap diproses. Respons per transaksi: APPLIED / DUPLICATE / CONFLICT / FAILED.
- Alasan: Sinyal gerai putus-nyambung, jadi kirim ulang adalah kejadian normal, bukan pengecualian. Dibuktikan test: batch yang sama 2x -> stok berkurang sekali; 10 sync paralel dengan transaksi sama -> 1 APPLIED, 9 DUPLICATE.
- Trade-off / risiko: Dua status di luar daftar assignment (FAILED = error tak terduga, dapat dicoba ulang). Transaksi di batch tidak dijamin urut waktu; stok dikurangi sesuai urutan kedatangan, bukan `occurred_at`.

## D-15: Masalah serial saat checkout tidak menolak penjualan
- Tanggal/jam: 2026-12-05
- Modul: pos/serial
- Keputusan: Serial yang QR-nya palsu, tidak terdaftar, atau statusnya tidak bisa menjadi SOLD (mis. sudah SOLD) tetap membuat stok berkurang, tapi transaksi di-flag CONFLICT dengan catatan di `pos_transactions.conflict_note`; scan REJECTED/UNKNOWN tercatat di `scan_events`.
- Alasan: Sama dengan D-13: barang fisik sudah terjual. Yang bisa kita lakukan adalah menandai untuk investigasi (indikasi serial dijual dua kali atau stiker palsu).
- Trade-off / risiko: Sale dengan stiker palsu tetap lolos; hanya terdeteksi setelahnya.
- Catatan: `occurred_at` naif dianggap UTC; kasir wajib kirim zona waktu.

## D-16: Bug yang ditemukan saat menulis test POS
- Tanggal/jam: 2026-12-05
- Modul: tests/test_pos_sync.py
- Hasil: 11 test. Kegagalan pertama berasal dari assertion test yang saling bertentangan (kode benar). Review ulang menemukan test rollback awalnya tidak membuktikan apa-apa: SKU yang meledak diurutkan lebih dulu sehingga error terjadi sebelum ada perubahan stok; diperbaiki dengan SKU `ZZZ-BROKEN` supaya pengurangan stok sudah terjadi sebelum error.
- Edge case yang sengaja dicakup: pembatalan order yang sudah NEEDS_COMPENSATION tidak boleh melepas reservasi dua kali (reserved tidak jadi -1).

## D-17: Command center, Days of Inventory dan threshold alert
- Tanggal/jam: 2026-12-05
- Modul: command_center
- Masalah: Tim supply chain butuh satu tampilan stok di gudang, hub, dan rak toko, plus peringatan sebelum stok habis.
- Keputusan: `GET /command-center/stock` menggabungkan stok per lokasi, total per SKU, alert, dan anomali distribusi (anomali terbaru + leakage tiap distributor). DOI = `on_hand / rata-rata penjualan harian 7 hari`. Penjualan = transaksi POS + order online FULFILLED. Alert `LOW_DAYS_OF_INVENTORY` kalau DOI < 7 hari; alert `BELOW_MIN_STOCK` kalau **ATP** < `min_stock`. Threshold di `app/command_center/config.py`.
- Alasan: 7 hari = kira-kira satu siklus pengisian ulang gerai. ATP dipakai (bukan on_hand) untuk min_stock karena stok yang sudah dipesan online praktis sudah bukan milik rak. Tanpa penjualan, DOI = null dan tidak diberi alert, karena membagi nol bukan "aman".
- Trade-off / risiko: Order online tidak punya `fulfilled_at`, jadi `created_at` dipakai sebagai pendekatan waktu penjualan. Rata-rata 7 hari menyesatkan saat promo/musiman. Query dihitung saat request (tanpa cache); cukup untuk prototipe, di skala besar butuh tabel agregat harian.
- Dampak ke metrik bisnis: stockout rate dan lead time pengisian ulang.

## D-18: Temuan dari demo, kelemahan yang diakui
- Tanggal/jam: 2026-12-05
- Modul: serial/anomaly, scripts/demo.py
- Temuan 1: `region_code` pada scan dikirim oleh klien, bukan diturunkan server dari lat/lng. Pemalsu bisa mengirim region yang "benar". Untuk production, region harus diturunkan dari geofence di server.
- Temuan 2: Leakage report menghitung setiap scan di luar wilayah sebagai kebocoran, jadi sampel kecil sangat berisik (1 unit discan di luar wilayah = 100%). Perlu ambang sampel minimum sebelum persentase ditampilkan.
- Temuan 3: Konsumen yang membawa produk ke kota lain (mudik, pindah) juga dihitung bocor (lihat false positive di D-10).
- Keputusan: Tidak diperbaiki sekarang; dicatat di Ditunda dan harus disebut jujur di PRODUCT_DEFENSE.md.

## D-19: Klaim loyalty, poin hanya untuk unit yang benar-benar terjual
- Tanggal/jam: 2026-12-05
- Modul: loyalty
- Masalah: Oknum kasir/perantara memindai QR di rak sebelum produk terjual untuk menguras poin; konsumen lain bisa mengklaim serial yang sama; QR bisa difoto lalu diklaim dari tempat lain.
- Opsi yang dipertimbangkan: (a) poin cair saat QR dipindai; (b) poin hanya cair saat status SOLD (lewat transaksi kasir), satu serial satu klaim; (c) (b) ditambah verifikasi OTP/struk.
- Keputusan: (b). `POST /loyalty/claim` menolak kalau status bukan SOLD (NOT_CLAIMABLE), kalau level PALLET/CARTON, kalau serial sudah diklaim akun lain (CONFLICT), dan kalau akun melewati 10 klaim per 24 jam (RATE_LIMITED, 429). Klaim ulang oleh akun yang sama idempotent (200, poin tidak dibayar dua kali). Kalau terdeteksi anomali (impossible travel, scan berulang) klaim DITAHAN (CLAIM_HELD_FOR_REVIEW) dan poin tidak cair. Unit menjadi CLAIMED. Semua percobaan ditolak tetap tercatat di `scan_events` (SUSPICIOUS/REJECTED) beserta akun.
- Alasan: Status SOLD hanya bisa dicapai lewat transaksi POS, sehingga scan di rak tidak punya nilai uang. Baris serial dikunci (SELECT FOR UPDATE) dan `loyalty_claims.serial_code` UNIQUE sebagai pengaman kedua, jadi 20 klaim serentak dari 20 akun hanya menghasilkan satu pemenang (terbukti di test).
- Trade-off / risiko: (1) Kasir nakal masih bisa membuat transaksi penjualan palsu lalu mengklaim sendiri; ini hanya bisa dilihat lewat rasio per kasir/outlet (desain, belum ada di kode). (2) Siapa yang mengklaim lebih dulu setelah SOLD menang; "kepemilikan asli" sebenarnya tidak diverifikasi (tanpa struk/OTP). (3) Klaim yang ditahan belum punya jalur review/pelepasan. (4) Batas 10 klaim/hari adalah tebakan, perlu dituning dari data.
- Dampak ke metrik bisnis: fraud rate (klaim ditolak / ditahan dibanding total), poin per klaim, klaim per akun.

## D-20: Audit terhadap soal dan hasilnya
- Tanggal/jam: 2026-12-05
- Modul: seluruh repo
- Metode: (1) cocokkan tiap pilar dan kasus dengan kode, (2) cari jalur kode tanpa test, (3) mutation check: 15 kerusakan sengaja pada SALINAN repo (bukan working tree), lalu lihat apakah ada test yang gagal.
- Temuan: Tidak ada bug logika di kode yang sudah ada. Gap yang ditemukan: klaim loyalty belum ada (diperbaiki, D-19); karantina, ORDER_EXPIRED, transisi order ilegal lewat HTTP, generate batch dua kali, dan scan serial serentak belum punya test (ditambahkan, 44 test baru); satu mutasi lolos (rumus DOI memakai ATP, bukan on_hand) karena data test tidak punya stok yang direservasi, test pembeda ditambahkan.
- Hasil: 15 dari 15 mutasi tertangkap setelah perbaikan.
- Belum tercakup (jujur): Kasus 3 (atribusi leads-to-purchase Indomaret) hanya akan dijawab di PRODUCT_DEFENSE.md sebagai desain, tidak ada kode; endpoint admin tanpa autentikasi; rasio scan-vs-jual per kasir hanya desain.

## D-21: Endpoint list read-only untuk UI (Vue 3 + frappe-ui) dan CORS
- Tanggal/jam: 2026-12-05
- Modul: catalog, stock, serial, pos, loyalty, main
- Masalah: Hampir semua endpoint by-id atau aksi; UI butuh list view, halaman traceability, dan data dropdown.
- Keputusan (konvensi): `limit` (default 20, 1-100) dan `offset` (>= 0); `limit` di atas 100 atau `offset` negatif = 422. Respons `Page[T]` (`app/schemas_common.py`) berisi `items, total, limit, offset`. `total` dihitung dari statement yang SAMA dengan filter yang sama (`app/query_utils.paginate`, ORDER BY dibuang), jadi tidak bisa berbeda dari baris yang ditampilkan. Filter enum memakai `Enum` yang dibangun dari konstanta di `models.py` (`app/enums.py`), jadi satu sumber kebenaran dan nilai tidak valid otomatis 422. Layer tetap router -> service -> repository; semua endpoint hanya SELECT, tanpa efek samping (dibuktikan test snapshot tabel).
- Urutan deterministik: terbaru dulu dengan tie-breaker unik (`orders/pos/scan-events/batches/loyalty`: waktu desc + id desc; `serials`: updated_at desc + code). Pengecualian: `/inventory` tidak punya timestamp, jadi diurut `sku, location_id, id`. Hasil baris seri di Postgres kebetulan sering terlihat benar tanpa tie-breaker, jadi test memeriksa SQL-nya (`ORDER BY ... id`), bukan hanya hasilnya.
- Definisi `available`: `on_hand - reserved - quarantine`, ekspresi yang SAMA (`stock.repository.AVAILABLE`) dengan guard reservasi dan command center. `low_stock=true` berarti `available < min_stock`; `false` berarti `>=`. Ada test bahwa hasil `/inventory?low_stock=true` identik dengan alert `BELOW_MIN_STOCK` di command center.
- Bentuk data: `/orders` menyertakan `item_count` dan `total_qty` lewat satu subquery GROUP BY (tanpa N+1, tanpa memuat detail item); `/batches` menyertakan `serial_counts` level UNIT dari satu GROUP BY per halaman dan SEMUA status selalu ada (nol diisi) supaya UI tidak perlu cek key hilang; `/serials/{code}` mengembalikan `ancestors` (root dulu, parent langsung terakhir, recursive CTE satu query), `children` (anak langsung saja, dibatasi 100, `children_count` selalu jumlah asli; sisanya lewat `/serials?parent_code=`), dan 20 `recent_scans`. Filter `code_prefix` memakai `autoescape` sehingga `%` dan `_` yang diketik user bukan wildcard. `/skus` = gabungan distinct `inventory` dan `batches`.
- Waktu: field waktu baru dikembalikan sebagai datetime ISO (`...Z`); `OrderOut.expires_at` di endpoint lama tetap string `isoformat()` (tidak diubah, "jangan ubah perilaku yang sudah ada"). Filter waktu inklusif di kedua ujung; nilai tanpa zona waktu dibaca sebagai UTC, bukan zona server database (ada test dengan sesi Postgres Asia/Jakarta).
- Keputusan `/anomalies`: TIDAK diubah. Endpoint itu mengembalikan list polos dan dipakai `scripts/demo.py` (`.json()[:3]`), test lama, dan command center. Membungkusnya dengan `Page` akan merusak kontrak itu. UI cukup memakai `GET /scan-events?result=SUSPICIOUS`, yang berpagination dan punya filter lebih lengkap. Ada test yang mengunci bentuk list lama.
- Index baru (skema pakai `create_all`, lihat D-02): `orders(status, created_at)`, `orders(created_at, id)`, `order_items(sku)`, `serial_units(batch_id, status)`, `serial_units(allocated_distributor_id)`, `serial_units(updated_at, code)`, `scan_events(result, scanned_at)`, `scan_events(scanned_at, id)`, `pos_transactions(outlet_id, occurred_at)`, `pos_transactions(occurred_at, id)`, `inventory(location_id)`, `batches(sku)`. Sudah ada: `scan_events(serial_code, scanned_at)`, `serial_units(parent_code)`, `loyalty_claims(account_id)`, `loyalty_claims(serial_code)` UNIQUE, `inventory(sku, location_id)` UNIQUE.
- CORS: `CORSMiddleware` dengan origin dari `CORS_ORIGINS` (dipisah koma, default `http://localhost:5173`). Wildcard `*` ditolak saat start (error jelas), method dibatasi GET/POST/OPTIONS, header dibatasi `Content-Type` dan `Idempotency-Key`, tanpa credentials.
- Trade-off / risiko: (1) `create_all` tidak menambah index ke tabel yang sudah ada; database lama harus di-reset (demo melakukannya otomatis) atau index dibuat manual. (2) Offset pagination menjadi lambat di halaman sangat dalam dan bisa menggeser baris kalau data baru masuk saat user paging; untuk tabel besar (`scan_events`) perlu keyset pagination. (3) `total` memakai COUNT penuh setiap request; murah di prototipe, mahal di jutaan baris. (4) Endpoint list belum punya autentikasi (sama seperti endpoint lain, lihat Ditunda).
- Dampak ke metrik bisnis: UI operasional (daftar order, stok rendah, antrean kompensasi, jejak serial) tanpa menyentuh logika bisnis yang sudah teruji.

## D-22: Frontend konsol operasional (Vue 3 + frappe-ui)
- Tanggal/jam: 2026-12-05
- Modul: `frontend/` (baru), `CLAUDE.md`, `.gitignore`
- Masalah: Demo hanya lewat /docs dan scripts/demo.py. Tim operasional terbiasa dengan Frappe Desk dan butuh tampilan yang bisa dibaca dan di-review.
- Opsi yang dipertimbangkan: (1) Vue 3 + library `frappe-ui` (dipakai di luar Frappe), (2) Vue 3 + shadcn-vue, (3) React/Next, (4) template dashboard jadi.
- Keputusan: Opsi 1. Bentuknya konsol ala Desk (sidebar + list view + halaman detail), bukan template dashboard penuh chart. Halaman: Command Center, Stok, Order (+detail, kompensasi), Batch, Serial (+detail), Scan, Anomali, POS, Loyalty, dan Verifikasi publik (layout terpisah tanpa sidebar, untuk HP konsumen). Semua endpoint di router tercakup, termasuk aksi tulis.
- Struktur: `src/api/` hanya bicara HTTP (satu `client.ts`), `src/composables/` memegang state list dan aksi, `src/pages/` hanya menyusun tampilan. Analog repository -> service -> controller di backend. `usePagedList` dan `DataTable` dipakai ulang oleh semua list supaya perilaku pagination/filter seragam.
- Alasan: Komponen sama dengan yang sudah dikenal (`Sidebar`, `List`, `Dialog`, `FormControl`, `Badge`). `<script setup>` mudah dibaca baris per baris. HTTP memakai `fetch` biasa, bukan `createResource`, karena `createResource` mengharapkan format respons Frappe (`{message: ...}`) yang tidak dipakai FastAPI.
- Detail yang perlu diketahui reviewer: (1) frappe-ui 1.3.0 butuh Node >= 20.19 (`frontend/.nvmrc`). (2) Plugin Vite frappe-ui dipakai dengan `frappeProxy`, `jinjaBootData`, `buildConfig` dimatikan karena khusus Frappe. (3) Vite 6, bukan 5: `@vitejs/plugin-vue` 6 memakai API Vite 6 walau peer dependency-nya menyebut 5. (4) `npm run typecheck` hanya gagal untuk error di `src/`; frappe-ui 1.3.0 membawa 3 error tipe sendiri (props RouterLink) yang sengaja diabaikan. (5) Tombol aksi order mengikuti `ORDER_TRANSITIONS` di backend, hanya untuk menyembunyikan tombol; validasi tetap di backend. (6) Buat order memakai `crypto.randomUUID()` sebagai Idempotency-Key per submit; sync POS memakai UUID baru sebagai `client_txn_id`. (7) Tampilan: sidebar gelap + konten terang, kepadatan nyaman, aksen indigo. Token warna frappe-ui diganti lewat `src/theme.css` (selector `html:root` supaya menang atas `:root` bawaan), blok bersama (`.card`, `.filter-bar`) ada di `src/style.css`. Preset frappe-ui mengganti skala radius jadi angka (`rounded-5`, `rounded-6`); `rounded-lg`/`rounded-xl` tidak ada dan diam-diam tidak berlaku.
- Trade-off / risiko: Tanpa autentikasi (sama seperti API). Tanpa test otomatis di frontend; yang diverifikasi: typecheck, build produksi, semua endpoint dipanggil dari origin UI (CORS + preflight), dan screenshot headless dengan data seed. Alur tulis (dialog) belum diuji klik demi klik.
- Dampak ke metrik bisnis: Operasional bisa melihat stok rendah, antrean kompensasi, dan anomali distribusi tanpa membuka /docs.

## D-23: Penanganan konflik POS dari halaman POS
- Tanggal/jam: 2026-12-05
- Modul: `app/pos/*`, `app/stock/*` (adjust), `app/models.py`, `frontend/src/pages/PosPage.vue`, `scripts/seed_scenarios.py`
- Masalah: Konflik POS hanya berupa label merah dan catatan yang muncul saat kursor diarahkan. Operator tidak tahu harus berbuat apa, tidak bisa melihat order yang kalah, tidak bisa membetulkan stok, dan label konflik tidak pernah hilang.
- Opsi yang dipertimbangkan: (1) hanya memperjelas teks, (2) panel konflik dengan aksi langsung (refund order, koreksi stok, tandai selesai), (3) workflow tiket penuh dengan penugasan dan SLA.
- Keputusan: Opsi 2. Klik baris konflik membuka dialog berisi: penyebab beserta saran tindakan, daftar order online yang kalah dengan tombol "Refund & batalkan", form koreksi stok, dan tombol "Tandai sudah ditinjau".
- Endpoint baru: `GET /pos/transactions/{id}/orders`, `POST /pos/transactions/{id}/resolve`, `POST /admin/inventory/adjust`. List `/pos/transactions` menerima filter `resolved` dan mengembalikan `resolved_at`, `resolution_note`.
- Detail yang perlu diketahui reviewer: (1) `conflict_flag` tetap true selamanya sebagai riwayat; status peninjauan disimpan terpisah di `resolved_at`. (2) Order yang kalah dicari lewat teks catatan yang dibuat satu fungsi (`defeat_reason`), tanpa kolom relasi baru. Ini sengaja ringan; kalau teksnya berubah, pencarian ikut berubah karena satu sumber. (3) Koreksi stok menerima NILAI HASIL HITUNG, bukan selisih, sehingga idempoten: permintaan yang sama dua kali tidak mengubah apa pun dan tidak menulis audit kedua. (4) Baris stok dikunci `SELECT FOR UPDATE` sebelum diubah; hasil hitung di bawah `reserved + quarantine` ditolak (409) supaya CHECK constraint tidak jadi satu-satunya pagar. (5) Setiap koreksi tercatat di tabel `stock_adjustments` (sebelum, sesudah, alasan). (6) `resolve` memakai row lock; dua peninjau bersamaan melihat catatan pemenang yang sama.
- Trade-off / risiko: Tanpa autentikasi, jadi audit belum mencatat SIAPA yang mengoreksi atau meninjau. Refund uang tetap di luar sistem; tombol hanya membatalkan order. Kolom dan tabel baru ditambahkan lewat `create_all` (D-02), jadi database lama perlu `scripts/dev.sh reset`.
- Dampak ke metrik bisnis: Antrean "perlu ditinjau" bisa dikosongkan, order yang kalah bisa di-refund dari satu layar, dan selisih stok punya jejak audit.

## D-24: Review skeptis seluruh repo
- Tanggal/jam: 2026-12-05
- Modul: seluruh `app/`, `tests/`
- Metode: Baca ulang semua jalur tulis dengan lima pertanyaan: race condition yang tersisa, endpoint tidak idempoten, constraint DB yang kurang, exception yang tertelan, kode yang terlalu rumit. Setiap bug dibuktikan dulu dengan test yang GAGAL sebelum perbaikan.
- Temuan yang diperbaiki:
  1. **Deadlock antara pembatalan order dan sync kasir.** Sync kasir mengunci baris stok lalu baris order. `transition_order` (cancel, expire, fulfill) mengunci order lalu stok. Urutan terbalik; saat bertabrakan salah satu dibatalkan Postgres. Korbannya bisa transaksi kasir (hasil `FAILED`), padahal kasir tidak boleh gagal. Perbaikan: `transition_order` mengunci baris stok dulu (urut sku, lokasi), baru baris order. Test memakai hook agar urutan buruk terjadi setiap kali, dan terbukti gagal sebelum perbaikan (kasir `FAILED`).
  2. **`GET /verify` menerima koordinat di luar rentang** (`lat=999`). Nilai itu tersimpan sebagai lokasi terakhir, sehingga scan jujur berikutnya dituduh "perjalanan mustahil". Perbaikan: batas yang sama dengan `POST /scan`.
  3. **Kegagalan sync POS tidak di-log dan membocorkan teks exception.** Sekarang penyebab ditulis ke log server dan respons hanya berisi pesan umum.
  4. **Constraint yang kurang:** `loyalty_claims.points > 0` dan `stock_adjustments` tidak boleh negatif.
  5. **Form Scan di UI menawarkan status `CLAIMED`**, yang membakar unit tanpa poin. Opsi dihapus dari UI. API tetap menerimanya karena test state machine memakainya.
- Temuan yang TIDAK diperbaiki (masuk Ditunda): lihat daftar di bawah.
- Hasil: 209 test lolos dari database kosong. Test deadlock diulang 5 kali, stabil.
- Pelajaran: test deadlock pertama lolos padahal bugnya ada, karena hook mengenali thread, sedangkan request berjalan di thread worker TestClient. Test yang tidak pernah terlihat gagal tidak membuktikan apa pun.

## D-25: Pemulihan otomatis order D2C yang kalah dari kasir
- Tanggal/jam: 2026-12-05
- Modul: `app/stock/*`, `app/models.py`, `frontend` (OrderDetailPage, PosPage), `scripts/seed_scenarios.py`
- Masalah: Order D2C bisa kalah dari penjualan kasir (aturan korban mengorbankan order terbaru) padahal order marketplace yang lebih lama masih memegang stok. Saat marketplace dibatalkan dan di-refund, stok terlepas tetapi order D2C tetap `NEEDS_COMPENSATION` dan harus diurus manual.
- Opsi yang dipertimbangkan: (1) mengubah aturan korban supaya marketplace dikorbankan dulu, (2) pesan ulang order D2C otomatis saat stok terlepas, (3) pesan ulang dari lokasi lain. Pengguna memilih (2) dan aturan korban tetap seperti D-13.
- Keputusan: Setelah order dibatalkan atau kedaluwarsa (`POST /orders/{id}/cancel`, `/admin/expire-stale-orders`), sistem mencari order D2C berstatus `NEEDS_COMPENSATION` yang punya item di lokasi dan SKU yang sama, urut dari yang paling lama, lalu memesan ulang stoknya. Order kembali ke status SEBELUM kalah (CREATED, PAID, atau ALLOCATED). Respons berisi `restored_order_ids` dan UI menampilkannya.
- Detail yang perlu diketahui reviewer: (1) Kolom baru `orders.status_before_compensation`, diisi saat order dikorbankan. Tanpa itu order yang sudah dibayar tidak bisa dikembalikan dengan benar. (2) Pemulihan berjalan SETELAH pembatalan di-commit, dalam transaksi sendiri, sehingga kegagalan pemulihan tidak pernah membatalkan pembatalan. (3) Urutan kunci sama dengan jalur lain: baris stok (urut sku, lokasi) dulu, baru baris order. (4) Order beberapa item dipulihkan semua-atau-tidak-sama-sekali. (5) Hanya D2C yang dipulihkan otomatis. Order marketplace yang kalah sering sudah sedang di-refund operator, jadi dibiarkan. (6) Order `CREATED` yang sudah lewat batas bayar tidak dihidupkan lagi. (7) Order yang tidak muat tetap menunggu; tidak ada yang hilang karena menunggu.
- Trade-off / risiko: Refund order yang kalah dari kasir TIDAK melepas stok apa pun karena reservasinya sudah dilepas saat sync; pemulihan hanya terjadi kalau ada stok bebas dari sumber lain (pembatalan order lain atau kedaluwarsa). Pembeli D2C bisa menerima pemberitahuan "kalah" lalu "pulih"; belum ada notifikasi ke pembeli. Pemulihan tidak dipicu oleh koreksi stok atau pelepasan karantina (ditunda).
- Dampak ke metrik bisnis: Biaya kompensasi dan waktu resolusi turun karena sebagian order D2C pulih tanpa tindakan manual.

## D-26: Wilayah dari koordinat, ambang sampel, dan review klaim yang ditahan
- Tanggal/jam: 2026-12-05
- Modul: `app/serial/regions.py`, `app/serial/anomaly*.py`, `app/loyalty/*`, `app/models.py` (HeldClaim), `frontend` (LoyaltyPage, AnomaliesPage)
- Masalah: (1) `region_code` dari klien bisa dipalsukan, sehingga scan gray-market bisa disembunyikan. (2) Laporan kebocoran memberi 100% dari satu unit. (3) Klaim yang ditahan tidak punya jalur keputusan, jadi poinnya tertahan selamanya.
- Keputusan: (1) Kalau ada lat/lng, server menurunkan wilayah dari titik pusat dan radius (`REGION_CENTERS`) dan mengabaikan nilai klien. Titik di luar semua radius berarti tanpa wilayah, bukan percaya klien. Tanpa koordinat, nilai klien dipakai. (2) Laporan membawa `low_sample` dan `min_sample` (10). Angka tetap ditampilkan supaya tidak menyembunyikan data. (3) Tabel `held_claims` dengan UNIQUE (serial, akun). Setujui membayar poin dan mengubah unit jadi CLAIMED. Tolak hanya menutup antrean. Keputusan yang sama dua kali tidak berefek, keputusan berlawanan ditolak 409.
- Alternatif ditolak: menambah status ke `loyalty_claims` (mengubah arti hitungan poin dan batas harian), dan memakai geofence berbentuk poligon (lebih akurat, tapi butuh data batas wilayah).
- Konkurensi: urutan kunci sama dengan klaim (baris serial dulu, lalu baris held). Bug ditemukan test paralel: pembacaan ulang dengan `FOR UPDATE` mengembalikan objek lama dari cache sesi, sehingga status basi. Diperbaiki dengan `populate_existing`.
- Hasil: 230 test lolos. Empat perusakan kode sengaja di salinan repo semuanya tertangkap.
- Batas: radius hanya mencakup JKT dan SBY. Peninjau tidak tercatat (belum ada login). Skema berubah, jalankan `scripts/dev.sh reset`.

## D-27: Simulator kasir offline dan safety buffer stok online
- Tanggal/jam: 2026-12-05
- Modul: `frontend` (KasirPage, useKasirSync, offlineQueue, InventoryPage), `app/stock/*`, `app/models.py` (`inventory.online_buffer`), `scripts/seed_scenarios.py`
- Masalah: Pilar C meminta kasir tetap berjalan saat offline, tetapi yang ada baru kontrak sisi server. Konflik split-brain juga baru ditangani setelah terjadi, tanpa cara mengurangi peluangnya.
- Keputusan: (1) Halaman `/kasir` menyimpan transaksi di IndexedDB lebih dulu, lalu mengirimnya terpisah. ID dibuat di perangkat (`crypto.randomUUID`) dan tidak berubah saat dikirim ulang, jadi idempotensi server (`client_txn_id` UNIQUE) menjadi satu-satunya perlindungan. Status server dipetakan: APPLIED dan DUPLICATE menjadi Terkirim, CONFLICT menjadi Konflik, FAILED tetap antre. Kegagalan jaringan tidak mengubah apa pun. (2) "Offline" disimulasikan dengan saklar, ditambah saklar "buang respons berikutnya" untuk memperagakan kasus terburuk: server menerima, jawaban hilang. (3) `online_buffer` mengurangi stok yang boleh diambil order online: `on_hand - reserved - quarantine - online_buffer >= qty`, tetap satu UPDATE atomik. Penjualan kasir tidak dibatasi buffer. Menurunkan buffer memicu pemulihan order D2C (D-25).
- Alternatif ditolak: library antrean atau penyimpanan (dependency baru), dan mengunci kasir mengikuti buffer (kasir adalah fakta fisik, D-13).
- Hasil: 237 test lolos (7 baru untuk buffer). Tiga perusakan kode sengaja di salinan repo tertangkap. Halaman kasir hanya diperiksa lewat `vue-tsc` dan build, belum lewat browser: frontend tidak punya test otomatis.
- Batas: tanpa service worker, halaman tidak bisa dibuka dari nol tanpa jaringan. Tanda tangan QR tidak bisa diperiksa di perangkat (kunci HMAC ada di server), jadi QR palsu baru ketahuan saat sync (jadi CONFLICT). Buffer diisi manual. Skema berubah, jalankan `scripts/dev.sh reset`.

## Ditunda (ide bagus tapi di luar scope assignment)
- Alembic migration untuk perubahan skema di production.
- Idempotency key: simpan hash body dan tolak jika key sama tapi isi beda.
- Scheduler untuk `expire_stale_orders` (sekarang dipanggil manual via endpoint admin).
- Reservasi di PAID (bukan CREATED) untuk mengurangi stok tertahan oleh order tak dibayar.
- Rotasi kunci signature (versi key di dalam QR).
- Rate limit per perangkat/IP di `/verify` dan izin lintas wilayah resmi untuk distributor.
- Re-alokasi otomatis order NEEDS_COMPENSATION dari lokasi lain / backorder.
- Saran buffer otomatis dari laju jual dan tingkat konflik per gerai.
- Service worker dan aplikasi kasir terpasang (PWA/desktop) supaya halaman kasir bisa dibuka dari nol tanpa jaringan.
- Urutan pemrosesan sync berdasarkan `occurred_at`.
- Tabel agregat penjualan harian untuk command center (menggantikan query langsung).
- Rasio scan-vs-jual per kasir/outlet untuk mendeteksi kasir nakal.
- Autentikasi untuk endpoint admin dan operator (/admin/*, /scan, /pos/sync).
- Verifikasi kepemilikan lewat struk/OTP pada klaim loyalty.
- Keyset pagination untuk `scan_events` dan `pos_transactions` kalau datanya besar.
- Agregat `total` yang di-cache atau diperkirakan untuk tabel besar.
- UI: gambar QR (sekarang string bertanda tangan + tombol salin), chart tren, mode gelap, autentikasi/peran, test E2E (Playwright), dan generate tipe TypeScript dari OpenAPI supaya `api/types.ts` tidak ditulis tangan.
- Pergerakan stok lengkap (ledger masuk/keluar/transfer antar lokasi). Saat ini hanya koreksi hasil hitung yang diaudit.
- Mencatat SIAPA yang meninjau konflik atau mengoreksi stok, menunggu autentikasi.
- Relasi eksplisit antara transaksi POS dan order yang kalah (kolom FK), kalau pencarian lewat teks catatan tidak cukup.
- (D-24) Karantina dan pelepasan karantina bersifat tambah-kurang tanpa kunci idempotensi: request yang diulang karena jaringan menggandakan efeknya. Perbaikan: kirim nilai target atau pakai Idempotency-Key.
- (D-24) `/verify` adalah GET publik yang menulis data dan tanpa batas per IP. Siapa pun bisa membanjiri satu kode hingga lebih dari 5 scan, lalu klaim sah atas kode itu DITAHAN. Butuh rate limit per IP atau perangkat, dan hitungan scan berulang yang tidak bisa dipicu pihak ketiga.
- (D-24) `POST /scan` dengan target `CLAIMED` masih diterima API dan melewati aturan loyalty. Perbaikan: hapus dari API setelah test state machine dipindah ke jalur klaim.
- (D-24) Order untuk SKU atau lokasi yang tidak ada dijawab "stok tidak cukup" (409), seharusnya 404.
- (D-24) Pengurutan kunci hanya dijaga lewat konvensi di kode (stok dulu, baru order). Belum ada pemeriksaan otomatis yang menjaga urutan itu kalau ada jalur tulis baru.
- (D-25) Pemicu pemulihan tambahan: koreksi stok naik, pelepasan karantina, dan stok masuk. Pemulihan lintas lokasi dan pemulihan order marketplace juga ditunda.
- (D-25) Notifikasi ke pembeli saat order kalah atau dipulihkan.
