"""Semua threshold deteksi anomali ada di sini. Alasan angkanya: DECISIONS.md D-10."""

# Kecepatan maksimum wajar antar dua scan serial yang sama. Pesawat komersial
# ~800 km/jam akan lolos kalau dibuat longgar; 120 km/jam ~ kecepatan mobil di tol.
MAX_TRAVEL_SPEED_KMH = 120.0

# Jarak di bawah ini dianggap noise GPS / orang yang sama bergerak di area sama.
MIN_DISTANCE_KM = 5.0

# Satu produk wajar dipindai konsumen beberapa kali (cek, klaim, tunjukkan ke teman).
REPEAT_SCAN_WINDOW_HOURS = 24
REPEAT_SCAN_MAX = 5

# Batas jumlah anomali yang dikembalikan GET /anomalies.
ANOMALY_LIST_LIMIT = 100
