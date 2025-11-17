## WISE 2410 Decoder — README

Deskripsi singkat
-----------------
Proyek ini berisi decoder LoRaWAN untuk beberapa jenis sensor (termasuk WISE-2410 / sensor vibrasi dan berbagai sensor 4-20mA seperti LT-22222-L) yang terintegrasi dengan ChirpStack via MQTT dan menyimpan hasil ke PostgreSQL. Struktur proyek sudah modular sehingga mudah menambah decoder atau konfigurasi sensor baru.

Konten utama
------------
- `wise_decoder.py` : contoh skrip decoder ringan untuk payload WISE.
- `utility_machine/` : implementasi utama layanan decoder yang memproses pesan MQTT dari ChirpStack, melakukan decode per-device, menyimpan ke PostgreSQL, dan mengirim downlink via ChirpStack API.
  - `decode_utility_machine.py` : layanan utama (MQTT client, decoding, DB, downlink logic)
  - `requirements.txt` : dependensi khusus modul `utility_machine`
  - `sensor_config_example.py` : contoh konfigurasi dan penambahan decoder

Persyaratan (ringkasan)
----------------------
- Python 3.8+ direkomendasikan (banyak paket modern kompatibel dengan 3.8+).
- PostgreSQL tersedia dan dapat diakses dari host yang menjalankan decoder.
- ChirpStack (MQTT broker dan/atau gRPC API) tersedia untuk uplink/downlink.

File requirements (root)
------------------------
File `requirements.txt` yang disertakan di root berisi paket yang dibutuhkan oleh keseluruhan proyek. Gunakan `pip install -r requirements.txt` untuk menginstal.

Instalasi (Windows PowerShell)
------------------------------
1) Buat virtual environment (disarankan):

```powershell
python -m venv .venv; .\.venv\Scripts\Activate.ps1
```

2) Install dependensi:

```powershell
python -m pip install --upgrade pip; pip install -r requirements.txt
```

3) Pastikan `utility_machine/requirements.txt` juga sinkron jika Anda ingin memasang hanya modul utility:

```powershell
pip install -r .\utility_machine\requirements.txt
```

Konfigurasi cepat
-----------------
1. Edit koneksi database dan pengaturan ChirpStack di `utility_machine/decode_utility_machine.py` pada bagian konfigurasi atas file:

```python
# PostgreSQL database configuration
postgres_host = '10.109.38.197'
postgres_database = 'iot'
postgres_user = 'ympimis'
postgres_password = 'ympimis'

# ChirpStack configuration
server = "10.109.32.32"
api_token = "your_api_token_here"
```

Ganti sesuai lingkungan Anda. Untuk praktik terbaik, pertimbangkan menyimpan nilai sensitif di environment variables atau file `.env` (tidak termasuk di repo).

Menjalankan layanan decoder
---------------------------
Jalankan dari direktori `utility_machine` atau dari root (pastikan path import valid):

```powershell
python .\utility_machine\decode_utility_machine.py
```

Contoh singkat penggunaan module lightweight
-------------------------------------------
Untuk file `wise_decoder.py` terdapat contoh pemanggilan fungsi `decode_payload(payload_string)` di bagian bawah file. Anda bisa menjalankan file tersebut untuk melihat contoh parsing payload bawaan.

Konfigurasi sensor
------------------
Gunakan `utility_machine/sensor_config_example.py` sebagai referensi untuk:
- Menambahkan konfigurasi sensor baru ke `decoder_manager`
- Menambah decoder baru dengan mewarisi `SensorDecoder`

Database — skema singkat
-----------------------
Contoh skema yang digunakan (lihat juga `utility_machine/README.md`):

log_lorawan table

```sql
CREATE TABLE log_lorawan (
    id SERIAL PRIMARY KEY,
    device VARCHAR(50),
    gateway VARCHAR(50),
    rssi INTEGER,
    snr FLOAT,
    data1 FLOAT,
    data2 FLOAT,
    data3 FLOAT,
    data4 FLOAT,
    relay1 VARCHAR(1),
    relay2 VARCHAR(1),
    battery FLOAT,
    device_name VARCHAR(100),
    timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
```

device_list table (alarm config)

```sql
CREATE TABLE device_list (
    id_device VARCHAR(50) PRIMARY KEY,
    ba1 FLOAT,
    bb1 FLOAT,
    ba2 FLOAT,
    bb2 FLOAT,
    otomatis1 INTEGER,
    otomatis2 INTEGER
);
```

Debugging & Troubleshooting cepat
--------------------------------
- Jika tidak ada koneksi MQTT: cek alamat server (`server` variabel) dan port 1883, serta network/firewall.
- Jika gagal simpan ke DB: cek koneksi PostgreSQL, kredensial, dan apakah tabel `log_lorawan` ada.
- Jika decoding tidak sesuai: periksa `sensor_config` yang dipakai, posisi byte pada decoder, dan pastikan payload base64/hex benar.

Tips pengembangan
------------------
- Simpan konfigurasi sensitif (DB password, API token) di environment variables.
- Buat branch dan pull request untuk perubahan besar di decoder.
- Tambahkan unit test kecil (mis. pytest) untuk fungsi decoding inti agar regressions cepat terdeteksi.

Kontak / contributor
---------------------
Jika Anda butuh bantuan lebih lanjut, berikan contoh payload (raw base64 yang diterima ChirpStack) dan contoh expected output JSON agar saya bisa membantu menyesuaikan decoder.
