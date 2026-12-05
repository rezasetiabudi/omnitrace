# Catatan Presentasi: OmniTrace

Dokumen ini untuk latihan. Isinya alur demo 10 menit, lima keputusan teknis terpenting, dan lima kelemahan yang diakui. Jawaban untuk pertanyaan penguji ada di [PRODUCT_DEFENSE.md](../PRODUCT_DEFENSE.md).

## Persiapan (lakukan sebelum mulai)

1. Jalankan `scripts/dev.sh reset` supaya data skenario lengkap dan segar. Jawab `y`.
2. Buka `http://localhost:5173` (atau alamat tunnel kalau demo jarak jauh).
3. **Jangan jalankan `scripts/demo.py` sebelum presentasi.** Skrip itu menghapus semua data skenario di database `app`.
4. Siapkan satu terminal untuk menunjukkan test (langkah 6), dan satu tab `http://localhost:8000/docs` sebagai cadangan.
5. Buka halaman **Serial** dan cari `B2026002-P001-C001-U0003` di tab terpisah. Unit ini sudah terjual dan belum diklaim. Dipakai di langkah 5.

Kalau ada yang salah di tengah demo, jalankan lagi `scripts/dev.sh reset`. Semua data kembali seperti awal.

## Alur demo 10 menit

| Menit | Bagian | Yang ditunjukkan | Yang diucapkan |
|---|---|---|---|
| 0:00 - 1:00 | Masalah | Command Center (halaman pertama) | "Produk consumer goods dipalsukan dan bocor antar wilayah, dan stok online sering terjual lebih dari yang ada. Idenya sederhana: satu kode untuk setiap unit, dari pabrik sampai konsumen." |
| 1:00 - 3:00 | **Kasus 1: gray-market** | Menu **Serial**, buka satu pallet. Lalu **Scan Mencurigakan**, tab **Scan mencurigakan** | "Pallet berisi karton, karton berisi unit, masing-masing punya kode. Satu scan di pallet menggerakkan seluruh isinya." Tunjuk baris gray-market: "Barang alokasi Jakarta discan di Surabaya." |
| | | Tab **Laporan kebocoran**, pilih PT Distribusi Jakarta | "Dari 12 unit yang dipindai, 4 ada di luar wilayah. Itu 33,3%. Perlu diingat: persentase ini berisik kalau sampelnya kecil. Itu sebabnya angka unit di-scan ditampilkan di sebelahnya." |
| 3:00 - 4:30 | **Pemalsuan: perjalanan mustahil** | Tab **Scan mencurigakan**, baris `C001-U0004` dan `C001-U0005`. Lalu menu **Verifikasi produk** | "Kode ini dijual di Jakarta, lalu 60 menit kemudian dipindai di Surabaya. 663 km dalam 60 menit tidak masuk akal. Jakarta ke Bandung dalam 45 menit juga ditandai, karena 155 km/jam di atas batas 120. Rute yang sama dalam 3 jam tidak ditandai." Di Verifikasi produk: tempel QR `C001-U0001` dan tunjukkan **Produk asli**. Tempel QR `C002-U0003` dan tunjukkan **Mencurigakan** (kode ini sudah diperiksa lebih dari 5 kali dalam 24 jam). |
| 4:30 - 5:30 | **Kasus 2: fraud poin** | Menu **Loyalty**, **Klaim poin** untuk `B2026002-P001-C001-U0003` | "Poin hanya cair kalau status sudah terjual di kasir, jadi scan di rak tidak berguna." Klaim berhasil: 10 poin. Klaim lagi dengan akun lain: ditolak. Tunjuk `pembeli-spam` di tabel klaim: "Akun ini punya 10 klaim. Percobaan ke-11 ditolak (terlihat di Scan Mencurigakan, tab Semua scan). Batasnya 10 per 24 jam." |
| 5:30 - 7:00 | **Oversell: pilar stok** | Terminal: `.venv/bin/pytest tests/test_stock_race.py -v` | "50 thread rebutan 10 unit. Tepat 10 berhasil, 40 ditolak. Tidak ada celah karena pengecekan dan pengurangan stok terjadi dalam satu perintah database." |
| 7:00 - 8:30 | **Kasus 4: split-brain** | Menu **POS**, filter Peninjauan: Belum ditinjau. Klik transaksi di Gerai Pondok Indah | "Gerai punya 2 unit. Dua pembeli online memesan keduanya. Gerai offline menjual keduanya. Siapa menang? Kasir, karena barangnya sudah keluar." Tunjuk dialog: penyebab, dua order yang kalah, **Refund & batalkan**, **Koreksi stok**, **Tandai sudah ditinjau**. Klik refund pada satu order. Catatan: refund order yang sudah kalah tidak melepas stok, karena stoknya sudah terjual. |
| 8:30 - 9:00 | Pemulihan otomatis | Menu **Order**, buka order marketplace berisi 2 unit di Gerai Bintaro, klik **Batalkan** | "Order D2C di gerai ini kalah dari kasir. Begitu marketplace dibatalkan dan stoknya terlepas, order D2C dipesan ulang otomatis dan kembali ke status PAID." Tunjuk notifikasi yang menyebut nomor order D2C. |
| 9:00 - 9:30 | Command Center | Halaman **Command Center** | "Ringkasan: alert stok rendah, DOI per lokasi, scan mencurigakan, kebocoran per distributor. Alert muncul karena stok Gerai Darmo diperkirakan habis dalam sekitar 6 hari." |
| 9:30 - 10:00 | **Kasus 3: Indomaret** | Tidak ada layar | "Kasus ini saya jawab sebagai desain, bukan kode. Kita tidak bisa melihat kasir Indomaret, jadi atribusinya probabilistik. Saya usulkan voucher per rayon, scan setelah beli, korelasi waktu, dan wilayah kontrol. Detailnya ada di PRODUCT_DEFENSE." |

### Kalau waktunya kurang

Potong bagian Command Center, pemulihan otomatis, dan oversell. Jangan potong kasus 4 dan penjelasan jujur soal kasus 3. Itu yang paling dinilai.

### Kalau ada yang gagal saat demo

| Masalah | Solusi cepat |
|---|---|
| Layar UI kosong | API mati. `docker compose up -d`, lalu muat ulang. |
| Data tidak sesuai skrip | `scripts/dev.sh reset`. |
| Klaim `U0003` sudah pernah dipakai | Pakai unit lain yang berstatus SOLD, atau reset. |
| Test lambat | Tunjukkan lewat `/docs` dan ceritakan hasilnya. |

## Lima keputusan teknis terpenting

**1. Satu `UPDATE` atomik untuk reservasi stok (D-05).**
Pengecekan stok dan pengurangannya terjadi dalam satu perintah. Kalau tidak ada baris yang berubah, stok tidak cukup. Tidak ada celah di antara baca dan tulis, tidak butuh Redis atau antrean. Alternatifnya `SELECT FOR UPDATE` atau kunci Redis. Keduanya lebih rumit dan lebih lama memegang kunci.

**2. Kasir selalu menang (D-13).**
Barang sudah keluar dan uang sudah diterima. Menolak transaksi berarti sistem berbohong soal kenyataan. Order online yang kalah dikompensasi. Alternatif "siapa duluan menang" membuat hasilnya bergantung pada sinyal gerai.

**3. Database menjaga kebenaran, bukan hanya kode (D-03).**
Stok tidak bisa negatif, satu kode hanya bisa diklaim sekali, dan satu transaksi kasir hanya bisa diterapkan sekali. Semuanya dijaga CHECK dan UNIQUE di database. Kalau aplikasi punya bug, database tetap menolak.

**4. Tanda tangan QR diperiksa sebelum menyentuh database, dan anomali hanya menandai (D-11, D-12).**
Kode karangan ditolak murah. Tapi anomali tidak memblokir, karena barang fisik sudah berpindah. Kita catat sebagai mencurigakan dan manusia yang menyelidiki. Pengecualian: klaim poin ditahan.

**5. Test di PostgreSQL asli, diuji dengan merusak kode sengaja (D-01, D-20).**
SQLite tidak membuktikan apa pun soal kunci baris. Setelah test lolos, kode dirusak sengaja di salinan repo untuk melihat apakah ada test yang gagal. Satu kerusakan sempat lolos, dan test pembedanya ditambahkan.

## Lima kelemahan yang diakui

Bilang sendiri sebelum ditanya. Itu lebih kuat daripada ketahuan.

**1. QR statis, bisa difoto.**
Tanda tangan hanya mencegah kode karangan, bukan kode yang disalin. Deteksinya heuristik (perjalanan mustahil, scan berulang) dan bisa salah. *Perbaikan:* QR dinamis atau tanda tangan di tingkat kemasan, ditambah rotasi kunci.

**2. Tidak ada autentikasi.**
Siapa pun bisa mengubah data, dan audit tidak mencatat siapa yang bertindak. Cukup untuk demo, tidak untuk produksi. *Perbaikan:* login, peran (gudang, kasir, admin), dan kolom "siapa" pada setiap audit.

**3. Aplikasi kasir offline belum dibuat.**
Yang ada kontrak sisi server (sync, idempotensi, konflik) dan tombol "Simulasi sync". Antrean transaksi di perangkat kasir tidak ada. *Perbaikan:* aplikasi kasir dengan penyimpanan lokal dan kirim ulang otomatis. Safety buffer stok online untuk mengurangi konflik.

**4. Kasus 3 (Indomaret) hanya desain.**
Tidak ada kode untuk voucher, geofence, atau kelompok kontrol. *Perbaikan:* tabel kampanye dan rayon, voucher dengan batas geofence, laporan lift per rayon.

**5. Koordinat scan dikirim klien dan laporan kebocoran masih berisik di sampel kecil.**
Wilayah sudah diturunkan server dari koordinat (D-26), tapi koordinat palsu yang konsisten masih lolos. Sampel di bawah 10 unit ditandai, bukan disembunyikan. *Perbaikan:* validasi koordinat dengan sinyal lain (IP, perangkat) dan tuning ambang dari data nyata.

## Tiga hal yang harus bisa kamu jelaskan sendiri

Dari checklist playbook:

1. **Kenapa atomic UPDATE?** Karena cek dan ubah terjadi dalam satu perintah, jadi tidak ada celah di antara membaca dan menulis. Lihat keputusan 1.
2. **Kenapa kasir menang?** Karena barang sudah keluar. Sistem tidak boleh menyangkal kenyataan fisik. Lihat keputusan 2.
3. **Kenapa atribusi Indomaret probabilistik?** Karena kita tidak melihat data kasir mereka. Tanpa itu, tidak ada bukti langsung bahwa satu pembelian berasal dari satu iklan. Yang bisa dilakukan adalah mengumpulkan sinyal tidak langsung dan membandingkannya dengan wilayah kontrol.

Kalau ada bagian dokumen ini yang tidak bisa kamu jelaskan dengan kata-katamu sendiri, hapus dari ceritamu. Lebih baik sedikit dan dikuasai.
