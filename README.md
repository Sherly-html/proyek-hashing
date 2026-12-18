# Perbandingan Kecepatan Algoritma Hashing Kriptografi: SHA-256 vs BLAKE2b-256

Proyek UAS Statistik (PIF251314), Topik 7, Kelompok 5, Kelas 3F, Teknik Informatika, UIN Sultan Syarif Kasim Riau.

> Nama dan NIM anggota: **[ISI SETELAH DIKONFIRMASI KELOMPOK]**

## Tentang proyek

Proyek ini membandingkan waktu hashing SHA-256 (`hashlib.sha256`) dan BLAKE2b-256
(`hashlib.blake2b(data, digest_size=32)`) pada satu berkas uji, yaitu `PikabuuSTOP_Demo_version.rar`
(31.906.530 byte). Berkas dimuat penuh ke RAM, jadi waktu baca tidak ikut diukur.

- Desain berpasangan: 30 pasangan pengukuran valid, urutan algoritma tiap pasangan diacak (seed 507), 5 kali warm-up.
- Metrik utama: waktu hashing (ms). Throughput (MB/s, 1 MB = 1.000.000 byte) sebagai pendukung.
- Hipotesis: H0: mu_BLAKE2b = mu_SHA256; H1: mu_BLAKE2b < mu_SHA256. Uji paired t-test satu arah, alpha 0,05.
- Wilcoxon signed-rank dan analisis tanpa pasangan 4 (n = 29) hanya sebagai tambahan.

Eksperimen utama sudah selesai dan datanya dibekukan. Hasil lengkapnya ada di `hasil/laporan_uji.txt`.

## Struktur folder

```
src/
  benchmark.py        pengukuran waktu (pustaka standar Python)
  kunci_berkas.py     pemeriksaan dan penguncian konfigurasi berkas uji
  deskriptif.py       statistik deskriptif, pencilan IQR, grafik 01-04
  uji.py              uji inferensial, Wilcoxon, sensitivitas, grafik 05-08
  periksa_hasil.py    pemeriksa akhir hasil analisis (hanya membaca; butuh folder cadangan hasil lama, lihat `--help`)
  arsip/              versi lama skrip (pilot dan revisi analisis), untuk melihat perkembangan program
config/berkas.json    konfigurasi terkunci (seed, jumlah pasangan, ukuran dan hash berkas uji)
data/
  mentah/mentah.csv           data utama, 60 baris (30 pasangan), read-only
  bersih/data_berpasangan.csv data berpasangan (hasil olahan)
  pilot/, uji_kode/           data pilot dan uji kode, bukan data utama
logs/                 log sesi pengukuran dan penguncian
hasil/                keluaran analisis; grafik di hasil/grafik/ (01-08)
docs/                 manifest hash (data utama, sebelum revisi, hasil analisis), catatan koreksi pilot
requirements.txt
```

## Menjalankan analisis

Butuh Python 3.13 (versi yang kami pakai) dan paket di `requirements.txt` (pandas, scipy, matplotlib, numpy).
Contoh di PowerShell:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python src\deskriptif.py
python src\uji.py
```

Kedua skrip memeriksa hash `mentah.csv` terhadap `docs/manifest_setelah_eksperimen_utama.txt` dan berhenti bila
berbeda. Keduanya juga menolak menimpa hasil yang sudah ada, kecuali dengan `--timpa-hasil`.

## Hasil analisis

| Isi | Lokasi |
|---|---|
| Laporan uji (t berpasangan, asumsi, CI, effect size, Wilcoxon, sensitivitas) | `hasil/laporan_uji.txt`, `hasil/uji_inferensial.json` |
| Statistik deskriptif, pencilan, efek urutan | `hasil/statistik_deskriptif.csv`, `hasil/outlier_iqr.csv`, `hasil/efek_urutan_deskriptif.csv` |
| Ringkasan untuk workbook, perbandingan n = 30 dan n = 29 | `hasil/ringkasan_workbook.csv`, `hasil/perbandingan_n30_vs_sensitivitas.csv` |
| Grafik | `hasil/grafik/01_*.png` sampai `08_*.png` |

## Keterbatasan: berkas RAR tidak disertakan

Berkas RAR asli tidak diunggah ke repository ini.

- Analisis statistik tetap bisa diperiksa dan dijalankan ulang karena hanya memakai file CSV, `config/berkas.json`,
  dan manifest di repository.
- Mengukur ulang dengan `benchmark.py` butuh berkas RAR yang sama persis (ukuran dan SHA-256 sesuai
  `config/berkas.json`) di lokasi yang tertulis pada kolom `lokasi` di berkas itu, yaitu
  `D:\UAS-STATISTIK\uji\PikabuuSTOP_Demo_version.rar`. Berkas pengganti ditolak program.
- Pengukuran ulang menghasilkan data baru, bukan mereproduksi angka yang sama. Data utama proyek tetap
  `data/mentah/mentah.csv`, jadi jangan menjalankan ulang eksperimen utama di folder ini.

Hasil hanya berlaku untuk satu berkas, satu perangkat, dan satu sesi pengukuran.
