# Panduan Pengguna OmniTrace

**Satu kode, satu unit, dari pabrik sampai konsumen.**

Dokumen ini menjelaskan cara mengoperasikan konsol OmniTrace bagi pengguna non-teknis. Setiap prosedur disajikan sebagai langkah berurutan beserta hasil yang diharapkan.

---

## Daftar Isi

1. [Gambaran Umum](#1-gambaran-umum)
2. [Glosarium](#2-glosarium)
3. [Menjalankan Sistem](#3-menjalankan-sistem)
4. [Struktur Antarmuka](#4-struktur-antarmuka)
5. [Prosedur Operasional](#5-prosedur-operasional)
   - 5.1 [Command Center](#51-command-center)
   - 5.2 [Stok dan Karantina](#52-stok-dan-karantina)
   - 5.3 [Order](#53-order)
   - 5.4 [Batch dan Pembuatan Serial](#54-batch-dan-pembuatan-serial)
   - 5.5 [Pencatatan Scan](#55-pencatatan-scan)
   - 5.6 [Penelusuran Serial](#56-penelusuran-serial)
   - 5.7 [Verifikasi Keaslian Produk](#57-verifikasi-keaslian-produk)
   - 5.8 [Scan Mencurigakan dan Laporan Kebocoran](#58-scan-mencurigakan-dan-laporan-kebocoran)
   - 5.9 [Transaksi Kasir (POS)](#59-transaksi-kasir-pos)
   - 5.10 [Poin Loyalty](#510-poin-loyalty)
6. [Latihan Terpandu](#6-latihan-terpandu)
7. [Aturan Sistem](#7-aturan-sistem)
8. [Pesan Kesalahan dan Penanganannya](#8-pesan-kesalahan-dan-penanganannya)
9. [Batasan Sistem Saat Ini](#9-batasan-sistem-saat-ini)
10. [Pertanyaan yang Sering Diajukan](#10-pertanyaan-yang-sering-diajukan)
11. [Lampiran: Ringkasan Cepat](#11-lampiran-ringkasan-cepat)

---

## 1. Gambaran Umum

OmniTrace melacak setiap unit produk dari pabrik hingga ke konsumen. Setiap kemasan memiliki kode unik pada stiker hologram. Kode tersebut dipindai pada setiap titik distribusi (gudang, distributor, kasir). Berdasarkan data pindai, sistem menyediakan informasi berikut:

- Posisi dan riwayat perjalanan setiap produk.
- Jumlah stok yang dapat dijual pada setiap lokasi.
- Indikasi pemalsuan dan penyimpangan distribusi.

| Kebutuhan | Menu terkait |
|---|---|
| Pelacakan produk dan deteksi pemalsuan | Batch, Serial, Scan, Scan Mencurigakan, Verifikasi produk |
| Pengelolaan stok dan pesanan tanpa kelebihan penjualan | Stok, Order |
| Pencatatan penjualan kasir, termasuk saat koneksi gerai terputus | POS |
| Pemantauan stok dan penyimpangan seluruh lokasi | Command Center |

---

## 2. Glosarium

### Produk

| Istilah | Definisi |
|---|---|
| **SKU** | Kode jenis produk, misalnya `NUTRI-001`. Seluruh produk sejenis memiliki SKU yang sama. |
| **Batch** | Satu kelompok produksi, misalnya hasil produksi pada satu periode di satu pabrik. |
| **Serial** | Kode unik untuk satu kemasan. Terdiri atas tiga tingkat: **Pallet** (tumpukan besar), **Karton** (dus), dan **Unit** (satuan yang dibeli konsumen). |
| **Hologram / QR** | Stiker pada kemasan. Berisi kode serial dan tanda tangan digital yang mencegah pemalsuan kode. |

### Status serial

Status hanya dapat berubah maju sesuai urutan berikut dan tidak dapat dikembalikan.

| Status | Keterangan |
|---|---|
| `PRODUCED` | Baru diproduksi di pabrik |
| `IN_WAREHOUSE` | Telah diterima di gudang pusat |
| `DISTRIBUTED` | Telah dikirim ke distributor |
| `SOLD` | Telah terjual di kasir |
| `CLAIMED` | Poin loyalty telah diklaim |

### Stok

| Istilah | Definisi |
|---|---|
| **On hand** | Jumlah barang yang tersedia secara fisik. |
| **Reserved** | Jumlah barang yang telah dipesan melalui order tetapi belum keluar. |
| **Karantina** | Jumlah barang bermasalah yang ditahan dan tidak boleh dijual. |
| **ATP / Available** | Jumlah yang dapat dijual saat ini. Rumus: `On hand − Reserved − Karantina`. |
| **Min** | Batas stok minimum. Peringatan muncul apabila Available berada di bawah nilai ini. |
| **DOI (Days of Inventory)** | Perkiraan lama stok mencukupi, dihitung dari rata-rata penjualan 7 hari terakhir. |

### Order dan kasir

| Istilah | Definisi |
|---|---|
| **Channel** | Asal order: `D2C` (langsung dari situs perusahaan), `MARKETPLACE`, atau `POS` (kasir). |
| **POS** | Kasir pada gerai fisik. |
| **Sinkronisasi (sync)** | Pengiriman transaksi yang tertahan dari perangkat kasir ke sistem pusat setelah koneksi pulih. |
| **Kompensasi** | Penggantian kerugian, umumnya pengembalian dana, bagi pembeli online yang barangnya telah terjual di gerai. |

### Pengawasan

| Istilah | Definisi |
|---|---|
| **Scan mencurigakan** | Hasil pindai yang menyimpang dari pola wajar dan perlu diselidiki. Disebut juga *anomali* dalam dokumentasi teknis. |
| **Kebocoran (gray-market)** | Barang yang dialokasikan untuk satu wilayah tetapi ditemukan dijual di wilayah lain. |
| **Region** | Kode wilayah, misalnya `JKT` (Jakarta) atau `SBY` (Surabaya). |

---

## 3. Menjalankan Sistem

Prosedur ini dilakukan oleh tim IT. Apabila sistem sudah berjalan dan alamatnya diketahui, lanjutkan ke [Bagian 4](#4-struktur-antarmuka).

### Prasyarat

- **Docker Desktop** dalam keadaan aktif.
- **nvm** (pengelola versi Node), digunakan otomatis oleh skrip.

### Prosedur

1. Buka **Terminal**.
2. Jalankan perintah berikut:

   ```bash
   cd omnitrace
   scripts/dev.sh
   ```

3. Tunggu hingga muncul keterangan berikut:

   ```
   ==> Ready
     UI:        http://localhost:5173
     API docs:  http://localhost:8000/docs
   ```

4. Buka peramban (Chrome, Safari, atau Firefox) dan akses **`http://localhost:5173`**.

Skrip menjalankan basis data dan server, mengisi data contoh pada eksekusi pertama, lalu menjalankan antarmuka. Eksekusi pertama dapat memerlukan beberapa menit.

### Perintah pengelolaan

| Tujuan | Perintah |
|---|---|
| Mematikan antarmuka | Tekan `Ctrl + C` pada Terminal yang menjalankan skrip |
| Mematikan basis data dan server (data tetap tersimpan) | `scripts/dev.sh stop` |
| Menghapus seluruh data dan mengisi ulang data contoh | `scripts/dev.sh reset` |

Perintah `reset` meminta konfirmasi. Ketik `y` lalu tekan Enter. **Seluruh data akan terhapus.**

### Kendala saat menjalankan

| Gejala | Penyebab dan penanganan |
|---|---|
| `Docker is not running` | Aktifkan Docker Desktop, tunggu hingga siap, lalu jalankan ulang skrip. |
| Layar kosong dengan pesan "Tidak bisa menghubungi server API" | Server belum berjalan. Jalankan ulang `scripts/dev.sh`. |
| Port 5173 atau 8000 sedang digunakan | Hentikan program lain yang memakai port tersebut, atau hubungi tim IT. |

---

## 4. Struktur Antarmuka

Layar terbagi dua: menu navigasi di sisi kiri dan isi halaman di sisi kanan.

| Kelompok | Menu | Fungsi |
|---|---|---|
| (utama) | **Command Center** | Ringkasan seluruh kondisi operasional |
| **Stok & Order** | **Stok** | Melihat stok per lokasi dan mengkarantina stok |
| | **Order** | Membuat dan mengelola pesanan |
| **Serial & Distribusi** | **Batch** | Membuat batch produksi dan kode serialnya |
| | **Serial** | Mencari dan menelusuri pallet, karton, dan unit |
| | **Scan** | Mencatat perpindahan produk |
| | **Scan Mencurigakan** | Memantau scan tidak wajar dan kebocoran distribusi |
| **Retail** | **POS** | Transaksi kasir |
| | **Loyalty** | Klaim dan pengecekan poin |
| **Publik** | **Verifikasi produk** | Halaman pemeriksaan keaslian untuk konsumen |

### Perilaku umum

- **Tabel**: setiap daftar menampilkan 20 baris per halaman. Gunakan kontrol halaman di bawah tabel untuk berpindah.
- **Filter**: isian di atas tabel. Perubahan filter langsung menyaring tabel.
- **Baris dapat diklik**: pada daftar **Order** dan **Serial**, klik satu baris untuk membuka halaman detail.
- **Notifikasi**: setelah sebuah tombol ditekan, notifikasi singkat muncul di pojok layar. Hijau menandakan berhasil. Merah menandakan permintaan ditolak, dan isinya menjelaskan alasan penolakan.

### Warna label status

| Warna | Penggunaan |
|---|---|
| Hijau | Berhasil atau aman (`FULFILLED`, `SOLD`, `ACCEPTED`, `ASLI`) |
| Biru dan ungu | Sedang berjalan (`PAID`, `ALLOCATED`, `IN_WAREHOUSE`, `DISTRIBUTED`) |
| Abu-abu | Tahap awal atau dibatalkan (`CREATED`, `PRODUCED`, `CANCELLED`) |
| Kuning | Memerlukan perhatian (`EXPIRED`, `UNKNOWN`, `TIDAK DIKENAL`) |
| Merah | Bermasalah (`NEEDS_COMPENSATION`, `REJECTED`, `SUSPICIOUS`, `MENCURIGAKAN`) |

---

## 5. Prosedur Operasional

### 5.1 Command Center

**Menu: Command Center.** Gunakan tombol **Muat ulang** di kanan atas untuk memperbarui angka.

**Empat indikator utama:**

| Indikator | Keterangan |
|---|---|
| **Total ATP** | Total barang yang dapat dijual di seluruh lokasi |
| **Alert stok** | Jumlah peringatan stok. Berwarna merah apabila lebih dari 0. |
| **Dalam karantina** | Total barang yang ditahan |
| **Kebocoran tertinggi** | Persentase kebocoran terbesar di antara seluruh distributor. Berwarna merah apabila lebih dari 0%. |

**Bagian halaman:**

1. **Alert stok.** Terdapat dua jenis label:
   - **Di bawah minimum**: stok yang dapat dijual lebih rendah dari batas minimum.
   - **DOI rendah**: stok diperkirakan habis dalam kurang dari 7 hari.
2. **Stok per lokasi.** Kolom **DOI (hari)** kosong untuk lokasi yang belum memiliki riwayat penjualan.
3. **Scan mencurigakan terbaru.** Klik kode serial untuk membuka detailnya.
4. **Kebocoran per distributor.** Persentase unit yang terpindai di luar wilayah alokasi.

> Pada data contoh, peringatan **DOI rendah** muncul untuk **Gerai Darmo** (stok diperkirakan habis dalam sekitar 5,8 hari). Hal ini disengaja agar bentuk peringatan dapat diamati.

---

### 5.2 Stok dan Karantina

**Menu: Stok.**

#### Melihat stok

Tabel menampilkan stok setiap SKU pada setiap lokasi: **On hand**, **Reserved**, **Karantina**, **Available**, dan **Min**. Nilai **Available** berwarna merah apabila di bawah **Min**, dan hijau apabila mencukupi.

| Filter | Fungsi |
|---|---|
| **SKU** | Menampilkan satu jenis produk |
| **Lokasi** | Menampilkan satu lokasi |
| **Region** | Menyaring berdasarkan kode wilayah, misalnya `JKT` |
| **Filter → Stok rendah saja** | Menampilkan hanya baris dengan Available di bawah Min |

#### Memeriksa total stok satu SKU

1. Pada bagian **Cek ATP per SKU** di dasar halaman, ketik SKU, misalnya `NUTRI-001`.
2. Klik **Cek**.
3. Total ATP dan rincian per lokasi ditampilkan.

#### Mengkarantina stok

Prosedur ini digunakan untuk barang rusak, bocor, atau ditarik dari peredaran.

1. Temukan baris stok yang dimaksud.
2. Klik **Karantina** pada kolom paling kanan.
3. Isi **Jumlah**.
4. Klik **Simpan**.

Barang yang dikarantina dikeluarkan dari **Available** dan tidak dapat dijual.

#### Melepas karantina

1. Klik **Lepas** pada baris yang sama.
2. Isi jumlah, lalu klik **Simpan**.

Tombol **Lepas** tidak aktif apabila tidak ada stok yang dikarantina.

> Karantina hanya dapat diterapkan pada stok yang masih bebas. Stok yang telah dipesan oleh order tidak dapat ditarik. Apabila dicoba, sistem menampilkan pesan "Stok available tidak cukup untuk dikarantina".

---

### 5.3 Order

**Menu: Order.** Halaman memiliki dua tab:

| Tab | Isi |
|---|---|
| **Semua order** | Seluruh pesanan, dengan filter **Status**, **Channel**, dan **SKU** |
| **Perlu kompensasi** | Pesanan online yang kalah dari penjualan kasir dan memerlukan pengembalian dana ([Bagian 5.9](#59-transaksi-kasir-pos)) |

#### Membuat order

1. Klik **Order baru**.
2. Pilih **Channel**.
3. Pilih **SKU** dan **Lokasi** (sumber barang), lalu isi **Qty**.
4. Untuk menambah produk, klik **Tambah item**. Tombol **×** menghapus satu baris.
5. Klik **Buat order**.

Sistem membuka halaman detail order. Stok yang dipesan langsung dikunci (**Reserved**). Apabila stok tidak mencukupi, seluruh order ditolak dan tidak ada stok yang terkunci sebagian.

> Order yang tidak dibayar dalam **15 menit** tidak dapat lagi ditandai dibayar. Stoknya dikembalikan melalui tombol **Expire order basi** (lihat di bawah).

#### Alur status order

```
CREATED  →  PAID  →  ALLOCATED  →  FULFILLED
(dibuat)   (dibayar) (dialokasikan)  (selesai)

Sebelum FULFILLED, order dapat dibatalkan (CANCELLED)
dan stok yang dikunci dikembalikan.
```

Halaman detail menandai tahap saat ini dengan warna gelap. Tombol aksi di kanan atas menyesuaikan tahap:

| Status saat ini | Tombol | Hasil |
|---|---|---|
| `CREATED` | **Tandai dibayar** | `PAID` |
| | **Batalkan** | `CANCELLED`, stok dikembalikan |
| `PAID` | **Alokasikan** | `ALLOCATED` |
| | **Batalkan** | `CANCELLED`, stok dikembalikan |
| `ALLOCATED` | **Selesaikan (fulfill)** | `FULFILLED`, stok fisik berkurang |
| | **Batalkan** | `CANCELLED`, stok dikembalikan |
| `NEEDS_COMPENSATION` | **Refund & batalkan** | `CANCELLED` |
| `FULFILLED`, `CANCELLED`, `EXPIRED` | (tidak ada) | Status akhir |

> Tahap tidak dapat dilewati maupun dimundurkan. Apabila terjadi kesalahan input, buat order baru.

#### Membersihkan order yang tidak dibayar

1. Klik **Expire order basi** di kanan atas halaman Order.
2. Seluruh order berstatus `CREATED` yang melewati batas waktu berubah menjadi `EXPIRED`, dan stoknya dikembalikan. Sistem menampilkan jumlah order yang diproses.

Order yang telah dibayar tidak terpengaruh oleh tombol ini.

---

### 5.4 Batch dan Pembuatan Serial

**Menu: Batch.** Prosedur ini dilakukan setelah pabrik menyelesaikan satu kelompok produksi, dalam dua langkah.

#### Langkah 1: Membuat batch

1. Klik **Batch baru**.
2. Isi:
   - **ID batch**: nama unik, misalnya `B-2026-001`.
   - **SKU**: jenis produk, misalnya `NUTRI-001`.
   - **Lokasi produksi**: misalnya `Pabrik Cikarang`.
3. Klik **Simpan**.

Apabila ID batch sudah digunakan, sistem menampilkan pesan "Batch ... sudah ada".

#### Langkah 2: Membuat serial (Generate)

1. Klik **Generate** pada baris batch.
2. Isi **Jumlah pallet**, **Karton per pallet**, dan **Unit per karton** (masing-masing maksimum 100). Kolom **Total unit** menampilkan hasil perkalian.
3. Klik **Generate**.

Sistem membuat kode untuk setiap pallet, karton, dan unit dengan status `PRODUCED`.

| Tingkat | Contoh kode |
|---|---|
| Pallet | `B-2026-001-P001` |
| Karton | `B-2026-001-P001-C001` |
| Unit | `B-2026-001-P001-C001-U0001` |

> Generate hanya dapat dilakukan satu kali per batch untuk mencegah kode ganda. Percobaan kedua menghasilkan pesan "Batch ... sudah punya serial".

Kolom **Unit per status** menampilkan jumlah unit pada setiap status. Hanya unit yang dihitung, bukan pallet atau karton. Tombol **Serial** membuka daftar kode milik batch tersebut.

---

### 5.5 Pencatatan Scan

**Menu: Scan.** Digunakan petugas gudang, distributor, dan kasir untuk mencatat perpindahan produk.

Cara tercepat memperoleh kode: buka halaman detail serial ([Bagian 5.6](#56-penelusuran-serial)) lalu klik **Scan serial ini**. Kolom QR terisi otomatis.

#### Isian formulir

| Kolom | Isi |
|---|---|
| **QR (kode.tanda-tangan)** | Isi lengkap QR, termasuk tanda tangan setelah tanda titik. Contoh: `B-2026-001-P001.a1b2c3d4e5f6a7b8` |
| **Sumber scan** | Pihak yang memindai |
| **Status tujuan** | Status baru yang dicatat |
| **Distributor** | Wajib diisi apabila status tujuan `DISTRIBUTED` |
| **Region** | Kode wilayah lokasi pindai, misalnya `JKT`. Dianjurkan, karena digunakan untuk mendeteksi kebocoran. |
| **Latitude / Longitude** | Koordinat lokasi (opsional), digunakan untuk mendeteksi perjalanan yang tidak mungkin ditempuh |
| **Aktor** | Nama atau ID petugas (opsional) |

Klik **Catat scan**. Hasil ditampilkan di bawah tombol, misalnya "B-2026-001-P001 (PALLET) sekarang IN_WAREHOUSE".

#### Pasangan Sumber dan Status tujuan

| Kejadian | Sumber scan | Status tujuan |
|---|---|---|
| Barang diterima gudang pusat | `WAREHOUSE` | `IN_WAREHOUSE` |
| Barang dikirim ke distributor | `DISTRIBUTOR` | `DISTRIBUTED` (pilih distributor) |
| Barang terjual di kasir | `CASHIER` | `SOLD` |

> Status `CLAIMED` tidak tersedia pada halaman ini. Klaim poin dilakukan melalui menu **Loyalty** ([Bagian 5.10](#510-poin-loyalty)).

#### Pemindaian massal

Pemindaian kode **pallet** atau **karton** memperbarui seluruh isinya dalam satu pencatatan. Hanya isi yang statusnya masih sama dengan induknya yang ikut berubah. Unit yang sudah berstatus lebih lanjut tidak diubah.

#### Urutan status wajib

```
PRODUCED → IN_WAREHOUSE → DISTRIBUTED → SOLD → CLAIMED
```

Status tidak boleh dilewati maupun dimundurkan. Percobaan yang melanggar urutan ditolak dengan pesan seperti "PRODUCED -> SOLD tidak diizinkan". Percobaan yang ditolak tetap tercatat sebagai jejak audit dengan hasil `REJECTED`.

QR yang tanda tangannya tidak sesuai ditolak dengan pesan "Tanda tangan QR tidak valid". Pastikan QR disalin secara utuh.

---

### 5.6 Penelusuran Serial

**Menu: Serial.**

#### Pencarian

| Filter | Fungsi |
|---|---|
| **Batch** | Menampilkan satu batch |
| **Status** | Menyaring berdasarkan status, misalnya `SOLD` |
| **Level** | `PALLET`, `CARTON`, atau `UNIT` |
| **Distributor** | Menampilkan serial yang dialokasikan ke distributor tertentu |
| **Parent code** | Menampilkan isi langsung dari satu pallet atau karton |
| **Awalan kode** | Menyaring berdasarkan awal kode, misalnya `B-2026-001-P001-C001` |

Daftar diurutkan dari serial yang paling baru berubah.

#### Halaman detail

Klik satu baris untuk membuka detail:

| Bagian | Isi |
|---|---|
| **Status, Level, Batch, Distributor, Diperbarui** | Posisi produk saat ini |
| **Hierarki** | Jalur dari pallet hingga serial yang dibuka. Setiap kode dapat diklik. |
| **QR bertanda tangan** | **Tampilkan QR** menampilkan isi QR. Tombol **Salin** menyalin isinya, dan **Buka halaman verifikasi** membuka pemeriksaan keaslian. |
| **Isi langsung** | Karton atau unit di dalamnya. Ditulis "(x dari y)" apabila jumlahnya melebihi 100. |
| **Scan terakhir** | Riwayat hingga 20 scan terakhir: waktu, sumber, hasil, region, dan catatan |

Tombol di kanan atas: **Kembali** dan **Scan serial ini**.

Halaman detail merupakan jejak perjalanan produk: asal batch, posisi pada pallet dan karton, distributor tujuan, serta seluruh riwayat pemindaian.

---

### 5.7 Verifikasi Keaslian Produk

**Menu: Verifikasi produk.** Halaman ini ditujukan bagi konsumen dan dirancang untuk layar ponsel, sehingga tidak menampilkan menu navigasi. Gunakan tombol **Back** peramban untuk kembali.

#### Prosedur

1. Masukkan kode pada kolom **Kode pada hologram**. Halaman juga dapat dibuka langsung dengan alamat `http://localhost:5173/verify/<kode>`, dan pemeriksaan berjalan otomatis.
2. Klik **Periksa**.

#### Hasil pemeriksaan

| Hasil | Warna | Arti | Contoh keterangan |
|---|---|---|---|
| **Produk asli** | Hijau | Kode terdaftar dan tidak ada indikasi penyimpangan | "Produk terdaftar, status SOLD" |
| **Mencurigakan** | Merah | Kode terdaftar tetapi terdapat indikasi penyimpangan | "Produk berstatus PRODUCED, belum dikirim ke pasar" |
| **Tidak dikenal** | Kuning | Kode tidak dikenali sistem | "QR tidak memiliki tanda tangan yang sah" |

Hasil **Mencurigakan** muncul, antara lain, apabila produk yang berada di tangan konsumen masih tercatat belum dikirim ke pasar, apabila kode yang sama terpindai di dua lokasi yang berjauhan dalam waktu singkat, atau apabila kode diperiksa terlalu sering.

> Pemeriksaan tidak mengubah status produk dan dapat dilakukan berulang kali. Setiap pemeriksaan dicatat. Pemeriksaan lebih dari 5 kali dalam 24 jam dianggap mencurigakan.

---

### 5.8 Scan Mencurigakan dan Laporan Kebocoran

**Menu: Scan Mencurigakan.** Halaman memiliki tiga tab.

#### Tab "Scan mencurigakan"

Menampilkan hasil pindai yang dinilai tidak wajar, terbaru di bagian atas. Klik kode serial untuk membuka detailnya.

| Jenis | Contoh pesan | Penjelasan |
|---|---|---|
| **Perjalanan tidak mungkin** | "Impossible travel: 663 km dalam 0 menit..." | Kode yang sama terpindai di dua lokasi yang terlalu jauh dalam waktu terlalu singkat (batas wajar 120 km/jam). Mengindikasikan kode disalin. |
| **Gray-market** | "Gray-market: dialokasikan ke PT ... (JKT) tapi discan di SBY" | Barang alokasi satu wilayah ditemukan di wilayah lain. |
| **Scan berulang** | "Scan berulang: lebih dari 5x dalam 24 jam" | Kode dipindai melebihi batas wajar. |

> Scan mencurigakan merupakan indikasi awal, bukan kesimpulan pemalsuan. Konsumen yang bepergian atau memindai dari dua perangkat dapat memicu peringatan yang sama. Hasilnya digunakan sebagai dasar penyelidikan lanjutan.

#### Tab "Semua scan"

Seluruh catatan scan beserta filter **Kode serial**, **Hasil**, **Sumber**, dan **Region**.

| Hasil | Arti |
|---|---|
| `ACCEPTED` | Diterima sebagaimana mestinya |
| `REJECTED` | Ditolak karena urutan status tidak sesuai |
| `SUSPICIOUS` | Diterima, namun terdapat indikasi penyimpangan |
| `UNKNOWN` | Tanda tangan sah tetapi kode tidak terdaftar |

#### Tab "Laporan kebocoran"

1. Pilih distributor pada kolom **Distributor**.
2. Klik **Lihat laporan**.
3. Sistem menampilkan nama distributor, **Unit di-scan**, **Unit bocor**, dan **Kebocoran** (persentase).

Kebocoran dihitung dari jumlah unit yang terpindai di luar wilayah alokasi dibagi jumlah unit yang telah terpindai. Contoh: dari 5 unit terpindai, 3 berada di Surabaya padahal dialokasikan ke Jakarta, sehingga kebocoran adalah 60%.

> Persentase pada sampel kecil kurang representatif. Apabila hanya satu unit yang terpindai dan unit tersebut berada di luar wilayah, hasilnya 100%. Selalu pertimbangkan angka **Unit di-scan**. Unit yang belum pernah dipindai satuannya tidak dihitung.

---

### 5.9 Transaksi Kasir (POS)

**Menu: POS.**

#### Fungsi halaman

Kasir pada gerai fisik tetap dapat melayani penjualan ketika koneksi terputus. Transaksi disimpan pada perangkat kasir, lalu dikirim (sinkronisasi) ke sistem pusat setelah koneksi pulih. Halaman POS menampilkan transaksi yang telah diterima.

| Kolom | Isi |
|---|---|
| **ID transaksi** | Kode unik transaksi dari perangkat kasir |
| **Outlet** | Gerai tempat transaksi terjadi |
| **Item** | Barang yang dijual. Keterangan "(serial)" menunjukkan kode hologram turut dipindai. |
| **Terjadi / Disinkron** | Waktu penjualan dan waktu transaksi diterima sistem pusat |
| **Konflik** | Label merah **Konflik** apabila terdapat masalah. Arahkan kursor ke label untuk membaca catatannya. |

Filter: **Outlet**, **Konflik** (Semua, Ada konflik, Tanpa konflik), dan **Peninjauan** (Semua, Belum ditinjau, Sudah ditinjau).

#### Prinsip: penjualan kasir diutamakan

Penjualan kasir mencerminkan kejadian nyata: barang telah keluar dan pembayaran telah diterima. Karena itu sistem tidak menolak transaksi kasir meskipun catatan stok menunjukkan kosong.

**Contoh kejadian "split-brain"** (dua sistem sama-sama merasa berhak atas barang yang sama):

1. Gerai Kemang hanya memiliki 1 unit tersisa.
2. Koneksi gerai terputus. Kasir menjual unit tersebut.
3. Pada saat yang sama, pembeli online memesan unit yang sama karena sistem pusat belum mengetahui penjualan tersebut.
4. Koneksi pulih dan transaksi kasir dikirim.
5. Hasil: transaksi kasir tetap sah, stok menjadi 0 (tidak pernah negatif), dan order online berstatus `NEEDS_COMPENSATION`.

Apabila beberapa order online bersaing untuk stok yang sama, order yang belum dibayar dikorbankan terlebih dahulu, kemudian order yang telah dibayar.

#### Menangani konflik

Klik baris transaksi yang berlabel **Perlu ditinjau**. Dialog **Konflik transaksi POS** menampilkan penyebab, saran tindakan, dan seluruh aksi yang diperlukan dalam satu tempat.

| Penyebab (catatan konflik) | Tindakan |
|---|---|
| `order online [...] perlu kompensasi` | Pada bagian **Order online terdampak**, klik **Refund & batalkan** untuk setiap order. Pengembalian uang ke pembeli dilakukan di luar sistem. |
| `stok sistem X < terjual Y` | Hitung stok fisik gerai. Pada bagian **Koreksi stok**, isi **Hasil hitung fisik** dan **Alasan**, lalu klik **Simpan koreksi**. |
| `tanda tangan QR tidak valid` | Periksa barang dan gerai terkait karena kemungkinan produk palsu. Catat temuan pada catatan peninjauan. |
| `... SOLD -> SOLD tidak diizinkan` | Kode sudah pernah terjual. Buka riwayatnya di menu **Serial** untuk menentukan salah scan atau kode disalin. |

**Pemulihan otomatis order D2C.** Order D2C yang kalah dari kasir dapat pulih sendiri. Hal ini terjadi ketika stok terlepas di lokasi yang sama, misalnya order marketplace dibatalkan atau kedaluwarsa. Sistem memesan ulang stok untuk order D2C yang paling lama menunggu, lalu mengembalikannya ke status sebelumnya. Notifikasi menampilkan nomor order yang dipulihkan. Order yang stoknya tidak mencukupi tetap menunggu.

Perhatikan: me-refund order yang kalah dari kasir tidak melepas stok, karena stoknya sudah terjual. Pemulihan hanya terjadi bila ada stok bebas dari pembatalan order lain.

Setelah seluruh tindakan selesai:

1. Isi **Catatan peninjauan** (opsional).
2. Klik **Tandai sudah ditinjau**.

Label berubah menjadi **Sudah ditinjau** dan transaksi keluar dari antrean. Gunakan filter **Peninjauan** (Belum ditinjau) untuk melihat antrean yang tersisa. Jejak konflik tetap tersimpan sebagai riwayat.

**Aturan koreksi stok:**
- Nilai yang diisi adalah hasil hitung fisik, bukan selisih. Mengirim nilai yang sama dua kali tidak mengubah apa pun.
- Hasil hitung tidak boleh lebih kecil dari jumlah stok yang sudah dipesan ditambah yang dikarantina. Batalkan order atau lepas karantina terlebih dahulu.
- Setiap koreksi tercatat (nilai sebelum, nilai sesudah, alasan).

#### Hasil sinkronisasi

| Hasil | Arti |
|---|---|
| `APPLIED` | Transaksi diterima tanpa masalah |
| `CONFLICT` | Transaksi diterima, namun terdapat masalah (stok kurang, order online terdampak, atau serial bermasalah). Lihat catatan. |
| `DUPLICATE` | Transaksi telah pernah diterima dan tidak dihitung ulang |
| `FAILED` | Gagal akibat gangguan. Aman untuk dikirim ulang. |

Status `DUPLICATE` mencegah pengurangan stok ganda ketika perangkat kasir mengirim data yang sama lebih dari sekali akibat koneksi yang tidak stabil.

#### Kasir Offline

Menu **Kasir Offline** meniru perangkat kasir yang tetap bisa menjual saat jaringan terputus.

1. Pilih **Gerai**, **SKU**, dan **Qty**. Isi **QR serial** apabila hologram dipindai (Qty terkunci pada 1). Klik **Tambah**.
2. Klik **Simulasi offline**. Status berubah menjadi **Offline** dan tidak ada data yang dikirim.
3. Klik **Bayar dan catat**. Transaksi muncul di **Antrean di perangkat** dengan status **Menunggu kirim**. Data tetap ada walaupun halaman dimuat ulang.
4. Klik **Kembali online**. Antrean dikirim otomatis. Status berubah menjadi **Terkirim**, atau **Konflik stok** apabila kasir menjual barang yang sudah dipesan pembeli online (lihat menu POS).
5. Untuk melihat perlindungan duplikasi: centang **Buang respons berikutnya**, lalu kirim. Server menerima transaksi, tetapi jawabannya hilang, sehingga transaksi tetap **Menunggu kirim**. Kirim lagi: server menjawab `DUPLICATE`, status menjadi **Terkirim**, dan stok hanya berkurang sekali.

#### Buffer stok online

Pada menu **Stok**, tombol **Buffer** menetapkan jumlah unit yang tidak boleh diambil order online. Kasir tetap dapat menjual unit tersebut. Buffer mengurangi kemungkinan unit terakhir diperebutkan oleh kasir dan pembeli online.

#### Simulasi sinkronisasi

Tombol **Simulasi sync** meniru pengiriman satu transaksi dari perangkat kasir.

1. Klik **Simulasi sync**.
2. Pilih **Outlet**.
3. Isi **SKU** dan **Qty**. Isi **QR serial** apabila kasir memindai hologram. Satu QR mewakili tepat satu unit, sehingga Qty terkunci pada 1.
4. Untuk menambah barang, klik **Tambah item**.
5. Klik **Kirim**.

Hasil sinkronisasi ditampilkan di bawah formulir dan tabel diperbarui.

> Setiap penekanan **Kirim** membuat transaksi baru dengan ID baru, sehingga dua penekanan berarti dua penjualan. Untuk melihat `DUPLICATE`, buka `http://localhost:8000/docs`, lalu kirim `POST /pos/sync` dua kali dengan `client_txn_id` yang sama.

---

### 5.10 Poin Loyalty

**Menu: Loyalty.** Setiap unit yang diklaim bernilai **10 poin**.

#### Ketentuan klaim

| Ketentuan | Penjelasan |
|---|---|
| Hanya produk yang telah terjual | Status harus `SOLD`. Pemindaian produk yang masih di rak tidak menghasilkan poin. |
| Satu kode, satu klaim | Kode yang telah diklaim tidak dapat diklaim akun lain. |
| Hanya unit | Pallet dan karton tidak memiliki poin. |
| Maksimum 10 klaim per akun per 24 jam | Batas kewajaran pembelian per orang. |
| Klaim janggal ditahan | Apabila terdapat indikasi penyimpangan, poin tidak dicairkan dan klaim ditahan. |

#### Prosedur klaim

1. Klik **Klaim poin**.
2. Isi **QR serial** (lengkap dengan tanda tangan) dan **ID akun**.
3. Klik **Klaim**.

Sistem menampilkan "10 poin ditambahkan". Apabila akun yang sama mengklaim kode yang sama, sistem menampilkan "Sudah pernah diklaim akun ini" dan poin tidak ditambahkan ulang.

#### Memeriksa poin akun

Pada bagian **Cek poin akun**, isi **ID akun** lalu klik **Cek**. Sistem menampilkan total poin dan jumlah klaim.

#### Riwayat klaim

Tabel di bawahnya menampilkan seluruh klaim, terbaru di bagian atas, dengan filter **Filter akun** dan **Filter serial**.

---

## 6. Latihan Terpandu

Latihan ini menelusuri satu produk dari pabrik hingga konsumen dan mencakup seluruh menu utama. Estimasi waktu: 15 menit. Kerjakan secara berurutan.

> Latihan menggunakan batch `LATIHAN-001` sehingga tidak mengubah data contoh. Untuk memulai dari kondisi bersih, jalankan `scripts/dev.sh reset`.

### Bagian A: Membuat produk

1. Buka menu **Batch**, klik **Batch baru**.
2. Isi **ID batch** `LATIHAN-001`, **SKU** `NUTRI-001`, **Lokasi produksi** `Pabrik Cikarang`. Klik **Simpan**.
3. Klik **Generate** pada baris `LATIHAN-001`. Isi 1 pallet, 1 karton per pallet, 3 unit per karton. Klik **Generate**.

**Hasil yang diharapkan:** pesan "1 pallet, 1 karton, 3 unit dibuat" dan kolom **Unit per status** menampilkan `PRODUCED: 3`.

### Bagian B: Pengiriman ke gudang dan distributor

4. Klik **Serial** pada baris `LATIHAN-001`, lalu klik baris `LATIHAN-001-P001` (PALLET).
5. Klik **Scan serial ini**. Kolom QR terisi otomatis.
6. Atur **Sumber scan** `WAREHOUSE`, **Status tujuan** `IN_WAREHOUSE`, **Region** `JKT`. Klik **Catat scan**.
7. Ubah **Sumber scan** menjadi `DISTRIBUTOR`, **Status tujuan** menjadi `DISTRIBUTED`, dan **Distributor** menjadi `PT Distribusi Jakarta (JKT)`. Region tetap `JKT`. Klik **Catat scan**.

**Hasil yang diharapkan:** pesan "LATIHAN-001-P001 (PALLET) sekarang DISTRIBUTED". Pada menu **Serial** dengan filter **Batch** `LATIHAN-001`, karton dan ketiga unit turut berstatus `DISTRIBUTED`.

### Bagian C: Penjualan kasir

8. Pada menu **Serial**, buka unit `LATIHAN-001-P001-C001-U0001`, lalu klik **Scan serial ini**.
9. Atur **Sumber scan** `CASHIER`, **Status tujuan** `SOLD`, **Region** `JKT`. Klik **Catat scan**.

**Hasil yang diharapkan:** unit berstatus `SOLD`.

### Bagian D: Verifikasi dan klaim poin

10. Pada halaman detail unit tersebut, klik **Tampilkan QR**, lalu **Buka halaman verifikasi**.
    **Hasil yang diharapkan:** kotak hijau **Produk asli** dengan keterangan "Produk terdaftar, status SOLD".
11. Kembali ke halaman detail dan klik **Salin** pada QR.
12. Buka menu **Loyalty**, klik **Klaim poin**. Tempel QR, isi **ID akun** `pembeli-1`, lalu klik **Klaim**.
    **Hasil yang diharapkan:** "10 poin ditambahkan".
13. Ulangi klaim dengan data yang sama.
    **Hasil yang diharapkan:** "Sudah pernah diklaim akun ini" dan poin tetap 10.
14. Ulangi klaim dengan **ID akun** `pembeli-2`.
    **Hasil yang diharapkan:** pesan penolakan "Serial already claimed by another account".
15. Pada **Cek poin akun**, periksa `pembeli-1`.
    **Hasil yang diharapkan:** 10 poin, 1 klaim.

### Bagian E: Mendeteksi kebocoran

16. Buka unit `LATIHAN-001-P001-C001-U0002` dan klik **Scan serial ini**.
17. Atur **Sumber scan** `CASHIER`, **Status tujuan** `SOLD`, dan **Region** `SBY` (simulasi barang alokasi Jakarta terjual di Surabaya). Klik **Catat scan**.
18. Buka menu **Scan Mencurigakan**, tab **Scan mencurigakan**.
    **Hasil yang diharapkan:** baris baru dengan keterangan "Gray-market: dialokasikan ke PT Distribusi Jakarta (JKT) tapi discan di SBY".
19. Buka tab **Laporan kebocoran**, pilih **PT Distribusi Jakarta (JKT)**, lalu klik **Lihat laporan**.
    **Hasil yang diharapkan:** **Unit bocor** bernilai lebih dari 0. Perhatikan catatan sampel kecil pada [Bagian 5.8](#58-scan-mencurigakan-dan-laporan-kebocoran).

### Bagian F: Stok dan order

20. Buka menu **Stok**. Klik **Karantina** pada satu baris, isi `1`, lalu **Simpan**. Nilai **Available** turun 1. Klik **Lepas** untuk mengembalikannya.
21. Buka menu **Order**, klik **Order baru**. Pilih Channel `D2C`, SKU `NUTRI-001`, Lokasi **Gudang Pusat (WAREHOUSE)**, Qty `2`. Klik **Buat order**.
22. Pada halaman detail, klik berurutan **Tandai dibayar**, **Alokasikan**, dan **Selesaikan (fulfill)**.

**Hasil yang diharapkan:** status order berpindah pada setiap langkah, dan **On hand** Gudang Pusat pada menu **Stok** berkurang 2.

---

## 7. Aturan Sistem

| No. | Aturan | Tujuan |
|---|---|---|
| 1 | Status serial hanya maju: PRODUCED → IN_WAREHOUSE → DISTRIBUTED → SOLD → CLAIMED | Mencegah manipulasi riwayat |
| 2 | Status order hanya maju, kecuali pembatalan | Mencegah manipulasi riwayat |
| 3 | Pemindaian pallet atau karton memperbarui seluruh isinya | Efisiensi kerja gudang |
| 4 | Order yang tidak dibayar kedaluwarsa dalam 15 menit | Stok tidak tertahan oleh pesanan yang tidak jadi |
| 5 | Stok yang dipesan langsung dikunci dan dikembalikan saat order batal atau kedaluwarsa | Mencegah satu barang terjual dua kali |
| 6 | Penjualan kasir selalu diterima | Barang fisik telah keluar |
| 7 | Stok tidak pernah bernilai negatif | Dijamin langsung oleh basis data |
| 8 | Karantina hanya untuk stok yang masih bebas | Stok yang telah dipesan tidak dapat ditarik |
| 9 | Poin hanya untuk produk berstatus SOLD, satu klaim per kode | Mencegah pengurasan poin dari produk di rak |
| 10 | Pengiriman ulang permintaan yang sama tidak menggandakan data pada order, sinkronisasi kasir, dan klaim poin | Ketahanan terhadap koneksi tidak stabil |
| 11 | Setiap scan dicatat, termasuk yang ditolak | Jejak audit |

---

## 8. Pesan Kesalahan dan Penanganannya

Pesan kesalahan ditampilkan sebagai notifikasi merah di pojok layar.

| Pesan (inti) | Arti | Penanganan |
|---|---|---|
| `Stok ... tidak cukup` | Jumlah pesanan melebihi stok yang dapat dijual | Kurangi jumlah, pilih lokasi lain, atau tunggu stok masuk |
| `... -> ... tidak diizinkan` | Urutan status tidak sesuai | Periksa status saat ini, lalu lakukan langkah berikutnya yang benar |
| `Order sudah melewati batas waktu bayar` | Order melewati 15 menit tanpa pembayaran | Buat order baru |
| `Tanda tangan QR tidak valid` | QR tidak utuh atau tidak asli | Salin ulang QR utuh dari halaman detail serial |
| `Serial ... tidak terdaftar` atau `Serial ... tidak ditemukan` | Kode tidak ada di sistem | Periksa penulisan kode |
| `DISTRIBUTED wajib menyertakan distributor_id yang valid` | Distributor belum dipilih | Pilih distributor pada formulir Scan |
| `Batch ... sudah ada` | ID batch telah digunakan | Gunakan ID batch lain |
| `Batch ... sudah punya serial` | Generate hanya dapat dilakukan sekali per batch | Buat batch baru apabila memerlukan serial tambahan |
| `Stok available tidak cukup untuk dikarantina` | Sebagian stok telah dipesan | Karantina jumlah yang lebih kecil |
| `Jumlah karantina lebih kecil dari permintaan` | Jumlah yang dilepas melebihi yang dikarantina | Kurangi jumlah yang dilepas |
| `Claim attempted while status is ..., not sold through a cashier` | Produk belum tercatat terjual di kasir | Pastikan penjualan telah dicatat (status `SOLD`) |
| `Serial already claimed by another account` | Kode telah diklaim akun lain | Tidak dapat diklaim kembali |
| `Account exceeded 10 claims in 24h` | Batas klaim harian akun tercapai | Coba kembali setelah 24 jam |
| Klaim ditahan (`CLAIM_HELD_FOR_REVIEW`) | Terdapat indikasi penyimpangan dan poin tidak dicairkan | Putuskan pada menu **Loyalty**, bagian **Klaim menunggu peninjauan**: **Setujui** (poin dibayar) atau **Tolak** |
| `Tidak bisa menghubungi server API` | Server tidak berjalan | Hubungi tim IT untuk menjalankan `scripts/dev.sh` |
| `Hasil hitung ... lebih kecil dari stok yang sudah dipesan ...` | Koreksi stok di bawah jumlah yang dipesan dan dikarantina | Batalkan order atau lepas karantina, lalu ulangi |
| Pesan memuat `422` atau nama kolom | Isian kosong atau nilai tidak wajar (misalnya jumlah 0) | Lengkapi dan perbaiki isian |

---

## 9. Batasan Sistem Saat Ini

| Batasan | Dampak |
|---|---|
| **Belum ada login dan pembatasan hak akses** | Setiap pihak yang dapat membuka alamat sistem dapat mengubah data. Gunakan hanya pada jaringan internal atau untuk demonstrasi. |
| **Belum ada gambar QR** | Sistem menghasilkan kode berbentuk teks. Pencetakan stiker memerlukan konversi teks ke gambar QR dengan alat lain. |
| **Belum ada pemindai kamera** | Kode dimasukkan secara manual. |
| **Kasir offline hanya simulator** | Menu **Kasir Offline** menyimpan transaksi di browser dan mengirimnya saat online, tetapi bukan aplikasi terpasang dan tidak punya service worker. |
| **Belum ada pencatatan pembayaran** | Status "dibayar" ditandai secara manual oleh pengguna. |
| **Pengembalian dana tidak otomatis** | Tombol **Refund & batalkan** hanya mengubah status. Pengembalian dana dilakukan di luar sistem. |
| **Peninjau tidak tercatat** | Keputusan setujui atau tolak klaim yang ditahan belum mencatat siapa yang memutuskan, karena belum ada login. |
| **Belum ada ekspor data** | Ekspor ke Excel atau PDF belum tersedia. |
| **Belum ada penjadwalan otomatis** | Order kedaluwarsa dibersihkan hanya ketika **Expire order basi** ditekan. |

---

## 10. Pertanyaan yang Sering Diajukan

**Apakah data hilang ketika sistem dimatikan?**
Tidak, apabila menggunakan `scripts/dev.sh stop`. Data hanya terhapus melalui `scripts/dev.sh reset`.

**Apakah perubahan status serial dapat dibatalkan?**
Tidak. Status hanya dapat maju agar riwayat tidak dapat dimanipulasi. Pesan kesalahan menjelaskan langkah yang diizinkan.

**Mengapa QR yang disalin ditolak padahal tampak benar?**
Umumnya bagian tanda tangan setelah tanda titik terpotong. Gunakan tombol **Salin** pada halaman detail serial, jangan mengetik manual.

**Mengapa persentase kebocoran dapat mencapai 100%?**
Sampel masih kecil. Perhatikan juga angka **Unit di-scan** sebelum menarik kesimpulan.

**Apakah konsumen yang bepergian dapat dianggap mencurigakan?**
Dapat. Hasilnya berupa peringatan **Mencurigakan**, bukan vonis pemalsuan.

**Mengapa transaksi kasir yang berhasil ditandai Konflik?**
Konflik berarti transaksi tetap diterima tetapi memerlukan peninjauan, misalnya stok sistem kurang atau terdapat order online yang terdampak. Arahkan kursor ke label untuk membaca catatan.

**Apa perbedaan Reserved dan Karantina?**
Reserved adalah barang baik yang telah dipesan pembeli. Karantina adalah barang bermasalah yang ditahan. Keduanya mengurangi stok yang dapat dijual, dengan alasan yang berbeda.

**Bagaimana apabila dua pengguna memesan barang terakhir yang sama secara bersamaan?**
Hanya satu order yang berhasil. Order lainnya ditolak dengan pesan stok tidak cukup. Hal ini dijamin sekalipun puluhan permintaan masuk pada saat yang sama.

---

## 11. Lampiran: Ringkasan Cepat

### Alur produk

```
PABRIK       GUDANG            DISTRIBUTOR       KASIR        KONSUMEN
PRODUCED  →  IN_WAREHOUSE  →  DISTRIBUTED   →   SOLD    →   CLAIMED
(Generate)   (Scan:            (Scan:            (Scan:       (Loyalty:
              WAREHOUSE)        DISTRIBUTOR       CASHIER)      Klaim poin)
                                + distributor)

Konsumen dapat memeriksa keaslian kapan saja melalui menu Verifikasi produk.
```

### Alur order

```
Order baru → Tandai dibayar → Alokasikan → Selesaikan (fulfill)
    │              │              │
    └──────────────┴──────────────┴──→ Batalkan (stok kembali)

Kalah dari penjualan kasir  → NEEDS_COMPENSATION → Refund & batalkan
Tidak dibayar dalam 15 menit → Expire order basi  → EXPIRED (stok kembali)
```

### Kebutuhan dan menu terkait

| Kebutuhan | Menu | Tombol atau tab |
|---|---|---|
| Melihat kondisi keseluruhan | Command Center | Muat ulang |
| Mengetahui stok yang dapat dijual | Stok | Filter, atau **Cek ATP per SKU** |
| Menahan barang bermasalah | Stok | **Karantina** |
| Membuat pesanan | Order | **Order baru** |
| Menyelesaikan atau membatalkan pesanan | Order, klik baris | Tombol di kanan atas |
| Membersihkan pesanan yang tidak dibayar | Order | **Expire order basi** |
| Menangani pesanan yang kalah dari kasir | Order | Tab **Perlu kompensasi** |
| Mendaftarkan hasil produksi | Batch | **Batch baru**, lalu **Generate** |
| Mencatat perpindahan produk | Scan | **Catat scan** |
| Melihat riwayat satu produk | Serial, klik baris | Bagian **Scan terakhir** |
| Mengambil QR satu produk | Serial, klik baris | **Tampilkan QR**, **Salin** |
| Memeriksa keaslian | Verifikasi produk | **Periksa** |
| Melihat scan tidak wajar | Scan Mencurigakan | Tab **Scan mencurigakan** |
| Memeriksa distributor yang menjual di luar wilayah | Scan Mencurigakan | Tab **Laporan kebocoran** |
| Menangani konflik kasir (refund, koreksi stok) | POS, klik baris konflik | **Refund & batalkan**, **Simpan koreksi**, **Tandai sudah ditinjau** |
| Mengklaim poin | Loyalty | **Klaim poin** |
| Memeriksa poin akun | Loyalty | **Cek poin akun** |

### Parameter sistem

| Parameter | Nilai |
|---|---|
| Batas waktu pembayaran order | 15 menit |
| Peringatan stok hampir habis (DOI) | Di bawah 7 hari |
| Dasar rata-rata penjualan | 7 hari terakhir |
| Kecepatan perjalanan yang dianggap tidak mungkin | Di atas 120 km/jam |
| Pemeriksaan konsumen yang dianggap berulang | Lebih dari 5 kali dalam 24 jam |
| Poin per unit | 10 |
| Batas klaim per akun | 10 per 24 jam |
| Baris tabel per halaman | 20 |
| Batas Generate serial | Maksimum 100 per tingkat |

### Data contoh

Data dasar dibuat oleh `scripts/seed.py`, dan skenario tambahan oleh `scripts/seed_scenarios.py`.

| Jenis | Isi |
|---|---|
| **SKU** | `NUTRI-001` dan `NUTRI-002` |
| **Lokasi** | Gudang Pusat, Hub Surabaya, Gerai Sudirman, Gerai Darmo, Gerai Kemang, Gudang Flash Sale, Gerai Kelapa Gading, Gerai Pondok Indah, Gerai Bintaro |
| **Distributor** | PT Distribusi Jakarta (JKT), PT Distribusi Surabaya (SBY) |
| **Batch `B2026001`** | 20 unit, seluruhnya `PRODUCED` (bersih, untuk mencoba alur dari awal) |
| **Batch `B2026002`** | Skenario scan: 14 unit dialokasikan ke Jakarta |
| **Batch `B2026003`** | Skenario batas klaim: 12 unit terjual di Surabaya |

**Skenario yang bisa dicoba:**

| Ingin mencoba | Buka | Data |
|---|---|---|
| Perjalanan tidak mungkin | Scan Mencurigakan | `B2026002-P001-C001-U0004` (663 km/jam) dan `C001-U0005` (155 km/jam). `C001-U0006` rute sama dalam 3 jam, **tidak** ditandai |
| Gray-market | Scan Mencurigakan, tab Laporan kebocoran | PT Distribusi Jakarta: 12 unit di-scan, 4 bocor |
| Scan berulang | Scan Mencurigakan | `B2026002-P001-C002-U0003` (diperiksa 7 kali) |
| Klaim poin normal | Loyalty | Akun `pembeli-001` (20 poin). Unit `B2026002-P001-C001-U0003` terjual dan belum diklaim |
| Klaim ditahan atau ditolak | Scan Mencurigakan, tab Semua scan | Akun `pembeli-005`, `pelaku-001`, `pembeli-004` |
| Batas 10 klaim per hari | Loyalty | Akun `pembeli-spam` (10 klaim, ke-11 ditolak) |
| Order di setiap status | Order | `CREATED`, `PAID`, `ALLOCATED`, `FULFILLED`, `CANCELLED`, `EXPIRED`, `NEEDS_COMPENSATION` |
| Konflik kasir (split-brain) | POS | Gerai Pondok Indah: dua order online kalah |
| Konflik yang sudah ditinjau | POS | Satu transaksi Gerai Sudirman berlabel Sudah ditinjau |
| Pemulihan otomatis order D2C | Order | Batalkan order **marketplace** berisi 2 unit di Gerai Bintaro. Order D2C yang kalah dari kasir pulih otomatis |
| Alert stok | Command Center | Gerai Darmo (DOI rendah), Gerai Kelapa Gading dan Gerai Sudirman (di bawah minimum) |
| Kejadian kasir menang | Mencoba sendiri | Gerai Kemang (stok 1 unit) |
| Pesanan bersamaan | Mencoba sendiri | Gudang Flash Sale (stok 10) |

Mengulang dari data awal: `scripts/dev.sh reset`.

---|---|
| **SKU** | `NUTRI-001` |
| **Lokasi** | Gudang Pusat (JKT), Hub Surabaya (SBY), Gerai Sudirman (JKT), Gerai Darmo (SBY), Gerai Kemang (JKT), Gudang Flash Sale (JKT) |
| **Distributor** | PT Distribusi Jakarta (JKT), PT Distribusi Surabaya (SBY) |
| **Batch** | `B2026001`: 2 pallet × 2 karton × 5 unit = 20 unit, seluruhnya berstatus `PRODUCED` |
| **Gerai Kemang** | Stok 1 unit, untuk mencoba kejadian penjualan kasir yang mengungguli order online |
| **Gudang Flash Sale** | Stok 10, untuk mencoba pesanan bersamaan |
| **Gerai Darmo** | Stok menipis (DOI sekitar 5,8 hari), untuk mengamati peringatan stok |

---

*Dokumen ini mengikuti tampilan OmniTrace per Desember 2026. Perbarui bagian terkait apabila tampilan berubah.*
