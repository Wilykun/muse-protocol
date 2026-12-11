# Analisis protokol pendaftaran dan penukaran kode undangan muse.ai

Implementasi HTTP murni untuk alur pendaftaran dan penukaran kode undangan muse.ai, tanpa browser. Dokumen ini merangkum detail protokol yang ditemukan melalui perbandingan payload pada proses jaringan.

## Mulai cepat

```bash
pip install -r requirements.txt
cp config.example.json config.json   # Isi alamat email dan proxy opsional
python example_register.py
```

## Struktur direktori

```
musepy/
  client.py    Klien protokol lengkap untuk pendaftaran dan penukaran
  falco.py     Pelacakan falco (opsional)
  caa.py       Pelacakan funnel pendaftaran (opsional)
example_register.py   Contoh alur ujung ke ujung
config.example.json   Templat konfigurasi
```

## Alur protokol

```
GET  /                                   Mendapatkan cookie awal
POST /api/auth/native/restart            → 201 {csrf_token}
POST /api/auth/native/send-otp           → 201
POST /api/auth/native/confirm-otp        → 200 {registration_state:"completion_required"}
POST /api/auth/native/register-completion→ 200 {auth_meta_session:{frl_access_token, frl_account_id}}
POST /api/hatch/accept-tos               → 200 (mengaktifkan sesi, wajib)
GET  /api/hatch/invite                   → 200 berarti akun valid
POST /api/hatch/vm/wake                  → 200 (wajib agar penukaran tidak salah dilaporkan sebagai invalid)
POST /api/hatch/stateful-sharing         → 200
POST /api/hatch/invite-code/redeem       → 200 {redemptionStatus:"redeemed"}
POST /api/hatch/invite                   → 200 {code} (mengambil kode milik sendiri)
```

## Hal yang perlu diperhatikan

### 1. `confirm-otp` harus membawa `supports_muse_link_transparency: true`

```json
{"otp_code":"123456","remember_device":true,"supports_muse_link_transparency":true}
```

### 2. Arti field nama pada `register-completion`

```json
{
  "date_of_birth": "1993-11-14",
  "first_name": "Budi",
  "last_name": "Santoso",
  "tos_content_version": "ntm_create_account:default_v1_meta_account_v3+docs_v2",
  "remember_device": true
}
```

`first_name` adalah nama depan (given name), sedangkan `last_name` adalah nama belakang (family name). Tanggal lahir yang kurang dari sekitar 18 tahun akan ditolak server dengan 403. Pada sesi dan nama yang sama, mengubah tanggal lahir dari 2013 menjadi 1993 dapat mengubah respons dari 403 menjadi 200.

### 3. Body `restart` bukan objek kosong

```json
{"resume": false}
```

### 4. `accept-tos` adalah sakelar aktivasi sesi

Setelah pendaftaran, `GET /api/hatch/invite` akan menghasilkan 403. Panggil `accept-tos` terlebih dahulu dengan `disclosure_text` lengkap berbahasa Jepang, lalu panggilan invite dapat menghasilkan 200.

### 5. Tanpa `vm/wake`, penukaran dapat dilaporkan salah

Jika menukarkan kode langsung tanpa memanggil `vm/wake`, kode yang valid tetap dapat menghasilkan:

```json
{"success":false,"reason":"invalid","detail":"この招待コードは存在しません"}
```

Ambil `vmId` dari halaman yang telah login:

```python
re.search(r'vmId[\"]*:[\"]*([0-9a-fA-F-]{36})', html)
```

### 6. Arti alasan kegagalan penukaran

| reason | Arti |
|---|---|
| `redeemed` | Berhasil |
| `already_redeemed` | Akun ini sudah menukarkan satu kode |
| `used_up` | Kode telah mencapai batas 30 penggunaan |
| `invalid` | Kode tidak ada atau `vm/wake` belum dipanggil |

## Cookie

Setelah pendaftaran berhasil, `hatch_sess` dikirim melalui header respons `register-completion` (sekitar 886 karakter). Cookie ini menjadi kredensial untuk semua endpoint hatch berikutnya. `hatch_vml` selalu dibersihkan selama tahap pendaftaran (`Max-Age=0`) dan bukan kebutuhan wajib.

## Pelacakan

Situs frontend mengirim dua jenis telemetry:

- **falco** (`POST /api/falco`) — metrik kinerja dan peristiwa interaksi bisnis; `machineId` menggunakan nilai `not_set`
- **caa-events** (`POST /api/auth/caa-events`) — funnel pendaftaran melalui `navigator.sendBeacon`; satu `waterfall_id` dipakai sepanjang alur

Kedua jenis pelacakan tidak menentukan hasil pendaftaran. Implementasi lengkap tersedia di `musepy/falco.py` dan `musepy/caa.py`, dan dapat dinonaktifkan melalui konfigurasi.

## Catatan

Proyek ini ditujukan untuk riset protokol dan pembelajaran. Saat menggunakan, patuhi ketentuan layanan situs target serta hukum yang berlaku.
