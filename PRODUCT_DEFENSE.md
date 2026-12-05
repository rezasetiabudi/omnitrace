# PRODUCT DEFENSE: OmniTrace

Satu kode, satu unit, dari pabrik sampai konsumen.

Dokumen ini menjawab empat kasus operasional di assignment. Setiap kasus ditulis dengan urutan yang sama: masalah, pendekatan, dukungan di kode, batasan, metrik, dan rencana berikutnya.

## Cara membaca dokumen ini

Setiap klaim diberi tanda:

- **[SUDAH]** ada di kode dan ada test-nya.
- **[SEBAGIAN]** ada, tapi dengan batasan yang disebutkan.
- **[DESAIN]** belum ada kode. Ini rencana, bukan fitur.

Ringkasan per kasus:

| Kasus | Status | Catatan singkat |
|---|---|---|
| 1. Gray-market | [SUDAH] dengan batasan | Deteksi dan laporan kebocoran jalan. Wilayah scan diturunkan server dari koordinat. |
| 2. Fraud poin | [SEBAGIAN] | Aturan klaim jalan. Deteksi kasir nakal baru desain. |
| 3. Leads-to-purchase Indomaret | [DESAIN] | Tidak ada kode. Jawabannya pendekatan dan eksperimen. |
| 4. Split-brain POS | [SUDAH] dengan batasan | Kasir menang, order kalah dikompensasi, ada layar penanganan. Perangkat kasir berupa simulator di browser (D-27), bukan aplikasi terpasang. |

Angka demo (misalnya "4 dari 12 unit bocor") berasal dari data contoh di `scripts/seed_scenarios.py`. Itu bukan data nyata.

---

## Pemetaan ke pilar di assignment (Bagian 2)

Assignment meminta empat pilar fungsional. Tabel ini menunjukkan di mana setiap kapabilitas dijawab.

### Pilar A: Produksi sampai konsumen dan track hologram

| Kapabilitas di assignment | Cara sistem menjawab | Status |
|---|---|---|
| Serialisasi dan agregasi unit, karton, pallet | Kode unit `BATCH-PALLET-CARTON-UNIT`, ditandatangani HMAC-SHA256 menjadi QR `kode.hmac16`. Pallet, karton, dan unit adalah tabel yang saling merujuk. Satu scan di pallet menggerakkan seluruh isinya lewat recursive CTE. | [SUDAH] |
| Siklus hidup serial | State machine `PRODUCED`, `IN_WAREHOUSE`, `DISTRIBUTED`, `SOLD`, `CLAIMED`. Transisi di luar urutan ditolak. Ada test siklus status. | [SUDAH] |
| Verifikasi keaslian dan radar anti-counterfeit | `/verify` memeriksa tanda tangan sebelum menyentuh database. Anomali: perjalanan mustahil (di atas 120 km/jam dan di atas 5 km, dihitung haversine), scan berulang (lebih dari 5 kali per 24 jam), region tidak cocok. Anomali hanya menandai, tidak memblokir. | [SUDAH] dengan batasan |

Batasan: QR statis bisa difoto. Tanda tangan mencegah kode karangan, bukan kode salinan.

### Pilar B: Sales, order, dan stok

| Kapabilitas di assignment | Cara sistem menjawab | Status |
|---|---|---|
| ATP (fisik, dialokasikan, karantina) | Inventory punya `on_hand`, `reserved`, `quarantine`. ATP = `on_hand - reserved - quarantine`. CHECK di database melarang nilai negatif. | [SUDAH] |
| Pencegahan overselling | Satu `UPDATE ... WHERE on_hand - reserved - quarantine >= qty`. Cek dan kurangi dalam satu perintah, jadi tidak ada celah baca lalu tulis. Order multi-item dikunci berurutan `(sku, lokasi)` supaya tidak deadlock. Test: 50 thread rebutan 10 unit, tepat 10 berhasil. | [SUDAH] |
| Siklus hidup pesanan | `CREATED`, `PAID`, `ALLOCATED`, `FULFILLED`, atau `CANCELLED` dan `EXPIRED` yang melepas reservasi. TTL 15 menit dengan sweep order kedaluwarsa. Cancel ganda tidak melepas dua kali karena baris order dikunci. Pembuatan order idempoten lewat `idempotency_key`. | [SUDAH] |

### Pilar C: POS ownstore offline-first

| Kapabilitas di assignment | Cara sistem menjawab | Status |
|---|---|---|
| Resiliensi operasi kasir | Kontrak sisi server ada: tiap transaksi membawa `client_txn_id` buatan perangkat, jadi boleh dikirim kapan saja. Halaman **Kasir Offline** (D-27) menyimpan transaksi di IndexedDB perangkat, punya saklar offline, dan mengirim ulang otomatis dengan ID yang sama saat online. Ini simulator di browser: belum ada service worker, jadi halaman tidak bisa dibuka dari nol tanpa jaringan. | [SEBAGIAN] |
| Validasi unit checkout | Sync memeriksa tiap serial: tanda tangan, status belum terjual, dan serial yang sama tidak bisa dijual dua kali. Serial palsu atau terjual ulang ditandai di transaksi. | [SUDAH] |
| Rekonsiliasi dan anti-duplikasi | `client_txn_id` UNIQUE dengan `INSERT ... ON CONFLICT DO NOTHING`. Kirim ulang menghasilkan status DUPLICATE dan stok tidak berkurang dua kali. Ada test idempotensi sync. | [SUDAH] |

### Pilar D: Supply chain command center

| Kapabilitas di assignment | Cara sistem menjawab | Status |
|---|---|---|
| Visibilitas stok terpusat | Inventory per lokasi (gudang, hub distributor, gerai) dengan filter dan paginasi, ditampilkan di Command Center. | [SUDAH] |
| Telemetri runout (Days of Inventory) | DOI = stok dibagi laju jual harian. Alert muncul kalau di bawah ambang aman. Contoh di data seed: Gerai Darmo sekitar 6 hari. | [SUDAH] |
| Peringatan dini anomali distribusi | Scan di luar region alokasi ditandai gray-market. Wilayah diturunkan server dari koordinat. Laporan kebocoran per distributor menampilkan persentase, jumlah unit yang di-scan, dan penanda sampel kecil. | [SUDAH] dengan batasan |

Batasan: wilayah diturunkan server hanya kalau scan membawa koordinat, dan koordinat itu sendiri dikirim klien. Laporan kebocoran menandai sampel kecil (`low_sample`), tapi persentasenya tetap berisik.

### Deliverables (Bagian 4) dan rubrik (Bagian 5)

| Deliverable | Status |
|---|---|
| Prototype: verifikasi serial dengan anti-fraud, alokasi stok dengan proteksi konkurensi, mock endpoint rekonsiliasi POS | Ada, ketiganya |
| ARCHITECTURE.md | Ada, dengan diagram Mermaid |
| PRODUCT_DEFENSE.md | Dokumen ini |
| Test suite: race condition stok, siklus status hologram, idempotensi sync offline | 237 test di PostgreSQL asli, ketiganya tercakup |

Rubrik: Data Integrity dan Concurrency 25%, Serialisasi dan Anti-Counterfeit 15%, Offline POS dan Sync 10%, Product Thinking 50%. Bagian terkuat ada di integritas data dan serialisasi. Bagian Offline POS kuat di sisi server saja.

### Celah terhadap assignment

1. Kasir offline berupa simulator di browser, bukan aplikasi terpasang. Tidak ada service worker, jadi halaman tidak terbuka dari nol tanpa jaringan.
2. Kasus 3 hanya desain. Itu sesuai assignment ("rancangan solusi data hibrida"), tapi tidak ada prototipe.
3. Tidak ada autentikasi. Assignment tidak memintanya, tapi pasti ditanyakan.
4. Refund order yang kalah dari kasir belum otomatis. Operator masih menekan tombol.

---

## Kasus 1: Gray-market (barang bocor ke luar wilayah)

### Masalah
Barang yang dijatah untuk satu wilayah muncul dijual di wilayah lain. Perusahaan tidak tahu distributor mana yang bocor dan seberapa parah.

### Pendekatan
Setiap pallet, karton, dan unit punya kode sendiri. Setiap kode dipindai di setiap pemberhentian. Kalau satu unit dipindai di wilayah yang bukan wilayah distributornya, itu tanda kebocoran. Persentase kebocoran dihitung per distributor.

### Dukungan di kode
- **[SUDAH]** Kode bertingkat pallet → karton → unit: `POST /batches/{id}/generate` (`app/serial/service.py`).
- **[SUDAH]** Scan satu pallet atau karton memindahkan seluruh isinya dalam satu langkah (recursive CTE di `app/serial/repository.py`, keputusan D-09). Gudang tidak perlu memindai ribuan unit satu per satu.
- **[SUDAH]** Deteksi gray-market: wilayah scan berbeda dari wilayah distributor (`app/serial/anomaly.py`, batas di `anomaly_config.py`).
- **[SUDAH]** Laporan per distributor: `GET /distributors/{id}/leakage-report`. Ringkasan semua distributor ada di `GET /command-center/stock`.
- **[SUDAH]** Layar di UI: menu Scan Mencurigakan, tab Laporan kebocoran.
- Test: `tests/test_serial.py`, `tests/test_command_center.py`, `tests/test_seed.py`.

### Trade-off dan batasan (jujur)
1. **Wilayah diturunkan dari koordinat, bukan dari klien (D-26).** Kalau scan membawa lat/lng, server menentukan wilayah dan mengabaikan `region_code` dari klien. Tanpa koordinat, nilai klien dipakai apa adanya. Pemalsu masih bisa mengirim koordinat palsu, tapi harus konsisten dengan aturan perjalanan mustahil. Wilayah dikenali lewat titik pusat dan radius di `anomaly_config.py`, bukan batas administratif.
2. **Persentase bergejolak di sampel kecil.** Satu unit di luar wilayah dari satu unit yang dipindai menghasilkan 100%. Laporan kini membawa `low_sample` dan `min_sample` (10 unit), dan UI tidak mewarnainya sebagai bahaya. Angka 10 adalah tebakan yang perlu dituning.
3. **Konsumen yang membawa produk ke kota lain ikut terhitung bocor.** Distributor yang sah memindahkan stok antar wilayah juga ikut terflag, karena belum ada izin lintas wilayah.
4. Unit yang tidak pernah dipindai tidak terlihat sama sekali. Sistem hanya melihat apa yang dipindai.

### Metrik bisnis
- Persen unit di luar wilayah alokasi per distributor (sudah dihitung).
- Jumlah unit yang dipindai per distributor, sebagai tanda apakah persennya bisa dipercaya.
- Tren per bulan per distributor (belum ada, desain).

### Yang akan dibangun kalau ada waktu
- Wilayah diturunkan dari koordinat di server.
- Ambang sampel minimum (misalnya 30 unit) sebelum persen ditampilkan.
- Daftar izin lintas wilayah untuk mutasi stok resmi.

---

## Kasus 2: Fraud poin loyalty

### Masalah
Oknum memindai QR di rak sebelum produk terjual untuk menguras poin. Orang lain mengklaim kode yang sama. QR difoto lalu diklaim dari tempat lain.

### Pendekatan
Poin hanya cair kalau produk sudah **terjual lewat kasir**. Satu kode hanya bisa diklaim sekali. Klaim yang janggal ditahan, bukan dibayar.

### Dukungan di kode
`POST /loyalty/claim` (`app/loyalty/service.py`, keputusan D-19):

- **[SUDAH]** Status harus `SOLD`. Status itu hanya bisa dicapai lewat transaksi kasir. Scan di rak tidak bernilai uang.
- **[SUDAH]** Satu kode, satu klaim. Baris serial dikunci, dan kolom `serial_code` di `loyalty_claims` dibuat UNIQUE sebagai pengaman kedua. Test: 20 akun mengklaim bersamaan, hanya satu menang.
- **[SUDAH]** Hanya level unit yang punya poin. Pallet dan karton ditolak.
- **[SUDAH]** Batas 10 klaim per akun per 24 jam (`app/loyalty/config.py`).
- **[SUDAH]** Klaim ulang oleh akun yang sama tidak membayar dua kali.
- **[SUDAH]** Klaim ditahan kalau ada anomali (perjalanan mustahil, scan berulang). Poin tidak cair.
- **[SUDAH]** Setiap percobaan yang ditolak tetap tercatat di `scan_events` beserta akunnya.
- Test: `tests/test_loyalty.py`.

### Yang masih desain
- **[DESAIN]** Tanda kasir nakal: rasio scan terhadap penjualan per kasir atau outlet. Banyak scan dengan sedikit penjualan adalah tandanya. Data dasarnya sudah ada (`scan_events` dan `pos_transactions`), tapi hitungan dan layarnya belum dibuat.
- **[DESAIN]** Batas per perangkat. Saat ini hanya per akun.

### Trade-off dan batasan (jujur)
1. Kasir nakal masih bisa membuat transaksi penjualan palsu lalu mengklaim sendiri. Hanya rasio per kasir yang bisa menangkapnya, dan itu belum ada.
2. Siapa yang mengklaim lebih dulu setelah status `SOLD` yang menang. Kepemilikan asli tidak diverifikasi (tanpa struk atau OTP).
3. Klaim yang ditahan punya jalur review (D-26): `GET /loyalty/held-claims`, `POST .../approve` dan `.../reject`, dan bagian "Klaim menunggu peninjauan" di menu Loyalty. Yang belum ada: pencatatan siapa yang memutuskan, karena belum ada login.
4. Batas 10 klaim per hari adalah tebakan. Harus dituning dari data nyata.
5. Tidak ada login, jadi "akun" hanyalah teks yang dikirim pemanggil.

### Metrik bisnis
- Fraud rate: klaim ditolak atau ditahan dibanding total klaim (data tersedia di `scan_events`).
- Klaim per akun.
- Klaim per kasir (desain).

### Yang akan dibangun kalau ada waktu
- Rasio scan-vs-jual per kasir dan outlet, dengan daftar peringkat di Command Center.
- Layar review untuk klaim yang ditahan.
- Verifikasi kepemilikan (struk atau OTP) untuk klaim bernilai besar.

---

## Kasus 3: Leads-to-purchase di Indomaret (POS tertutup)

### Masalah
Perusahaan ingin tahu apakah iklan atau promo mendorong orang ke gerai Indomaret lalu membeli. Kasir Indomaret adalah kotak hitam. Perusahaan **tidak bisa melihat transaksinya**.

### Status: [DESAIN]. Tidak ada kode untuk kasus ini.
Bagian ini adalah pendekatan dan rancangan eksperimen. Tidak ada fitur yang diklaim.

### Kejujuran soal atribusi
Tanpa akses ke data kasir, kita tidak bisa membuktikan bahwa satu pembelian berasal dari satu iklan. Atribusinya **probabilistik**. Yang bisa dilakukan adalah mengumpulkan beberapa sinyal tidak langsung lalu membandingkannya. Tidak ada satu sinyal yang cukup sendirian.

### Pendekatan hibrida (empat sinyal)
1. **Voucher klaim dinamis per rayon.** Voucher hanya bisa ditebus di area tertentu (batas geofence). Klaim voucher di rayon itu menunjukkan ada orang yang datang karena promo.
2. **Insentif scan setelah beli.** Pembeli diberi poin kalau memindai hologram setelah membeli. Scan itu adalah bukti pembelian yang kita lihat sendiri, tanpa membuka POS Indomaret.
3. **Korelasi deret waktu.** Bandingkan kenaikan jumlah scan per rayon dengan periode iklan.
4. **Wilayah kontrol.** Sisakan rayon yang mirip tanpa iklan. Selisih antara rayon beriklan dan rayon kontrol adalah kenaikan yang bisa dikaitkan dengan iklan.

### Apa yang sudah ada di kode dan bisa dipakai ulang
- **[SUDAH]** `scan_events` menyimpan waktu, koordinat, dan wilayah setiap scan. Itu bahan mentah untuk sinyal 2 dan 3.
- **[SUDAH]** Klaim poin hanya setelah `SOLD`, jadi scan pasca-beli sudah punya jalurnya.
- **[BELUM]** Konsep voucher, geofence, rayon, kampanye, dan kelompok kontrol tidak ada di skema.

### Trade-off dan batasan
- Hasilnya adalah perkiraan, bukan angka pasti. Rentang ketidakpastian harus ditampilkan bersama hasilnya.
- Hanya pembeli yang mau memindai yang terlihat. Pembeli yang tidak memindai tidak terhitung.
- Rayon kontrol yang tidak sebanding akan menyesatkan hasilnya.
- Klaim voucher bisa dimanipulasi kalau lokasinya hanya dari ponsel pengguna.

### Metrik bisnis
- Claim rate voucher per rayon.
- Lift scan: kenaikan scan di rayon beriklan dibanding rayon kontrol.
- Biaya per pembelian tambahan (biaya iklan dibagi pembelian tambahan yang terperkirakan).

### Yang akan dibangun kalau ada waktu
Urutannya: (1) tabel kampanye dan rayon, (2) voucher dengan batas geofence, (3) laporan lift per rayon dengan wilayah kontrol. Tanpa langkah 1, dua langkah lain tidak bisa dimulai.

---

## Kasus 4: Split-brain POS (stok kembar)

### Masalah
Gerai kehilangan internet. Kasir menjual unit terakhir. Pada saat yang sama, pembeli online memesan unit yang sama, karena server tidak tahu penjualan di gerai. Dua pihak sama-sama merasa memilikinya.

### Pendekatan
**Kasir selalu menang** (D-13). Barang sudah keluar dari rak dan uang sudah diterima. Menolak transaksi berarti sistem berbohong soal kenyataan. Order online yang kalah dikompensasi.

### Dukungan di kode
- **[SUDAH]** `POST /pos/sync` tidak pernah menolak transaksi karena stok (`app/pos/service.py`).
- **[SUDAH]** Urutan pengorbanan: stok bebas dipakai dulu. Kalau kurang, reservasi online dilepas. Order yang belum dibayar dikorbankan lebih dulu, lalu yang sudah dibayar (terbaru dulu). Order itu menjadi `NEEDS_COMPENSATION`.
- **[SUDAH]** Stok tidak pernah negatif (CHECK di database).
- **[SUDAH]** Idempoten: `client_txn_id` UNIQUE. Kiriman ulang menghasilkan `DUPLICATE` dan stok tidak berkurang dua kali.
- **[SUDAH]** Satu transaksi yang rusak tidak menggagalkan transaksi lain di batch yang sama (rollback per transaksi, hasil `APPLIED`, `CONFLICT`, `DUPLICATE`, atau `FAILED`).
- **[SUDAH]** Layar penanganan (D-23): klik transaksi berkonflik di menu POS untuk melihat penyebab, order yang kalah dengan tombol "Refund & batalkan", koreksi stok, dan tombol "Tandai sudah ditinjau". Endpoint: `GET /pos/transactions/{id}/orders`, `POST /pos/transactions/{id}/resolve`, `POST /admin/inventory/adjust`.
- **[SUDAH]** Koreksi stok memakai nilai hasil hitung dan tercatat di `stock_adjustments`.
- Test: `tests/test_pos_sync.py`, `tests/test_pos_conflict.py`, `tests/test_stock_race.py`.

### Trade-off dan batasan (jujur)
1. **Kasir offline hanya simulator di browser (D-27).** Antrean lokal (IndexedDB) dan kirim ulang otomatis ada, tapi tanpa service worker dan tanpa aplikasi terpasang. Daftar gerai dan SKU disimpan di cache perangkat, dan tanda tangan QR tidak bisa diperiksa di perangkat karena kunci HMAC ada di server.
2. Pembeli online bisa kecewa setelah membayar. Kompensasi saat ini hanya pembatalan. **Refund uang dilakukan di luar sistem.**
3. Order D2C yang kalah bisa pulih otomatis bila stok terlepas di lokasi yang sama (D-25). Belum ada alokasi ulang dari lokasi lain atau backorder.
4. **Safety buffer ada, tapi manual (D-27).** Buffer per gerai dan SKU diisi operator lewat menu Stok. Belum ada saran buffer otomatis dari laju jual.
5. Transaksi sync diproses sesuai urutan kedatangan, bukan urutan `occurred_at`.
6. Tanpa login, jadi audit belum mencatat siapa yang meninjau atau mengoreksi.

### Metrik bisnis
- **Conflict rate:** transaksi berkonflik dibanding total (`pos_transactions.conflict_flag`, sudah tercatat).
- **Waktu resolusi:** dari `synced_at` sampai `resolved_at` (kedua kolom sudah ada, laporannya belum).
- **Biaya kompensasi:** nilai order yang kalah. Belum dihitung karena harga belum ada di skema.

### Yang akan dibangun kalau ada waktu
- Saran buffer otomatis dari laju jual dan tingkat konflik per gerai.
- Alokasi ulang otomatis order yang kalah dari lokasi lain.
- Aplikasi kasir dengan antrean offline.
- Pemrosesan sync berdasarkan `occurred_at`.

---

## Prinsip teknis yang melandasi semuanya

| Prinsip | Wujud di kode | Keputusan |
|---|---|---|
| Stok tidak boleh terjual lebih dari yang ada | Satu `UPDATE ... WHERE on_hand - reserved - quarantine >= qty`. Kalau 0 baris berubah, stok habis. | D-05 |
| Permintaan yang sama dua kali tidak boleh menggandakan data | UNIQUE di `idempotency_key`, `client_txn_id`, `serial_code` | D-06, D-14, D-19 |
| Aturan penting dijaga database, bukan hanya aplikasi | CHECK dan UNIQUE constraint | D-03 |
| Kenyataan fisik tidak boleh ditolak | Kasir menang, anomali hanya menandai | D-12, D-13 |
| Kode palsu ditolak sebelum menyentuh database | Verifikasi HMAC di awal | D-11 |

Bukti: **237 test** lolos pada Postgres asli. Termasuk 50 thread berebut 10 unit stok (tepat 10 berhasil, 40 ditolak), 20 klaim serentak, dan kiriman sync ganda. Suite dijalankan berulang untuk memastikan tidak flaky. Review skeptis (D-24) menemukan deadlock antara pembatalan order dan sync kasir, dibuktikan dengan test yang gagal dulu, lalu diperbaiki. Test juga diuji dengan merusak kode sengaja pada salinan repo (D-20).

---

## Batasan prototipe yang diakui

1. **Tidak ada autentikasi.** Siapa pun yang bisa membuka alamat sistem bisa mengubah data. Cukup untuk demo, tidak untuk produksi.
2. **QR bersifat statis.** QR yang difoto bisa dipakai ulang. Mitigasinya hanya heuristik (perjalanan mustahil, scan berulang), bukan pencegahan.
3. **Satu kunci tanda tangan untuk semua**, dan tanda tangannya dipotong 64-bit. Belum ada rotasi kunci.
4. **Koordinat scan dikirim klien.** Wilayah diturunkan server dari koordinat (D-26), tapi koordinat palsu yang konsisten masih lolos.
5. **Kasus 3 hanya desain.**
6. **Kasir offline hanya simulator di browser**, tanpa service worker.
7. **Peninjau klaim yang ditahan tidak tercatat**, karena belum ada login.
8. **`/verify` publik bisa dibanjiri.** Tanpa batas per IP, siapa pun bisa membuat satu kode melewati 5 scan, sehingga klaim sah atas kode itu ditahan (D-24).
9. **Pagination memakai offset dan COUNT penuh.** Lambat pada tabel sangat besar.
10. **Skema dibuat dengan `create_all`, tanpa migrasi** (D-02). Perubahan skema di produksi butuh Alembic.

---

## Pertanyaan yang mungkin ditanyakan saat presentasi

**1. Kenapa satu `UPDATE` atomik, bukan lock di Redis atau antrean?**
Cek stok dan pengurangan terjadi dalam satu perintah, jadi tidak ada celah di antara membaca dan menulis. Cukup satu round-trip dan tidak butuh komponen baru. Redis menambah satu titik gagal dan tetap harus sinkron dengan database. Batasnya: SKU yang sangat laris di satu lokasi akan antre di satu baris. Untuk itu pilihannya memecah stok per lokasi atau memakai antrean. Aturan yang rumit (misalnya memilih lokasi terbaik) tidak muat di satu `WHERE`, dan di situ kita pakai `SELECT FOR UPDATE`.

**2. Kenapa kasir yang menang, bukan siapa yang tiba duluan?**
Barang sudah keluar dan uang sudah diterima. Menolak berarti sistem berbohong. Kalau "siapa duluan" yang menang, hasilnya bergantung pada kualitas sinyal gerai, yang di luar kendali kita. Biayanya: pembeli online bisa kecewa. Itu sebabnya ada proses kompensasi dan, sebagai rencana, safety buffer.

**3. Kenapa atribusi Indomaret tidak bisa pasti?**
Kita tidak melihat data kasir mereka. Tanpa itu, tidak ada bukti langsung bahwa satu pembelian berasal dari satu iklan. Yang bisa dilakukan adalah mengumpulkan sinyal tidak langsung (klaim voucher, scan pasca-beli, kenaikan scan per rayon) dan membandingkannya dengan wilayah kontrol. Hasilnya perkiraan dengan rentang ketidakpastian, dan bagian ini masih desain.

**4. QR bisa difoto. Bagaimana mencegah pemalsuan?**
Tidak bisa dicegah sepenuhnya, dan itu saya akui. Tanda tangan HMAC hanya mencegah kode **karangan**. Kode yang disalin dari produk asli tetap lolos tanda tangan. Mitigasinya heuristik: kode yang sama muncul di dua tempat berjauhan dengan kecepatan mustahil (di atas 120 km/jam), atau diperiksa lebih dari 5 kali dalam 24 jam. Itu menandai, tidak memblokir. Perbaikan nyata butuh QR dinamis atau tanda tangan di tingkat kemasan.

**5. Seberapa bisa dipercaya tanda "perjalanan mustahil"?**
Bisa salah. Konsumen yang naik pesawat membawa produk (Jakarta ke Surabaya sekitar 440 km/jam) akan terflag. Karena itu hasilnya "Mencurigakan", bukan "Palsu", dan tidak memblokir pembelian. Batasnya ada di `anomaly_config.py` dan bisa dituning tanpa mengubah kode.

**6. Bagaimana kalau perangkat kasir mengirim data yang sama dua kali?**
`client_txn_id` bersifat UNIQUE. Kiriman kedua menghasilkan status `DUPLICATE` dan stok tidak berkurang lagi. Ini diuji, termasuk 10 kiriman paralel dengan ID yang sama: hanya satu yang diterapkan.

**7. Kenapa anomali tidak memblokir scan?**
Barang fisik sudah berpindah tangan. Menolak scan tidak mengembalikan barangnya, hanya membuat data jadi salah. Jadi kita catat dengan tanda `SUSPICIOUS` dan biarkan manusia menyelidiki. Satu pengecualian: klaim poin ditahan, karena itu menyangkut uang yang belum keluar.

**8. Apa yang terjadi kalau dua orang mengklaim kode yang sama di detik yang sama?**
Baris serial dikunci, jadi mereka antre. Yang kedua melihat status sudah `CLAIMED` dan ditolak. Kolom `serial_code` yang UNIQUE adalah pengaman kedua. Test: 20 akun serentak, satu menang.

**9. Bagaimana sistem ini diskalakan?**
Belum diskalakan, ini prototipe. Arah yang saya lihat: partisi `scan_events` per waktu (tabel ini tumbuh paling cepat), read replica untuk Command Center, antrean untuk sync dalam volume besar, dan rotasi kunci tanda tangan. Pagination offset juga harus diganti dengan cursor. Semua ini rencana, bukan fitur yang ada.

**10. Kenapa tidak ada login?**
Fokus assignment adalah konkurensi, keaslian produk, dan sinkronisasi offline. Login itu penting, dan itu batasan nomor satu di daftar di atas. Konsekuensinya jelas: audit belum mencatat **siapa** yang bertindak, dan klaim loyalty tidak memverifikasi pemilik akun.

**11. Kenapa test memakai PostgreSQL asli, bukan SQLite?**
Row locking dan constraint berperilaku beda. Test race condition di SQLite tidak membuktikan apa-apa untuk produksi (D-01).

**12. Bagaimana kamu tahu test-nya benar-benar menangkap bug?**
Saya merusak kode sengaja pada salinan repo lalu melihat apakah ada test yang gagal. Dalam audit D-20 dilakukan 15 kerusakan dan semuanya tertangkap setelah perbaikan. Satu kerusakan sempat lolos (rumus DOI memakai ATP, bukan stok fisik) karena data test tidak punya stok yang dipesan. Test pembeda ditambahkan.

**13. Apa yang akan dikerjakan pertama kalau ada satu minggu lagi?**
Urutannya: autentikasi dan audit siapa-yang-bertindak, service worker dan aplikasi kasir terpasang, saran buffer otomatis, lalu rasio scan-vs-jual per kasir. Kasus 3 dimulai dari tabel kampanye dan rayon.
