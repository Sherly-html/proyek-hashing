# Catatan Koreksi Metadata Pilot

Dokumen ini hanya menambah dokumentasi. `data\pilot\pilot.csv` dan log JSON pilot asli **tidak diubah**.

- Sesi yang dikoreksi: Pilot `20261206-153839` (status PASS, seed 123, 15 pasangan).
- Ditulis: 2026-12-06, setelah pilot selesai. Sumber: pernyataan operator (kelompok), log sesi, dan transkrip terminal.

## 1. Koreksi

| Butir | Nilai di log asli | Koreksi |
|---|---|---|
| `mode_daya_windows` | `"y"` | Kesalahan pengisian: jawaban `y` dimasukkan pada pertanyaan teks Power Mode. Itu bukan nama mode daya. |
| RAM kosong | Catatan operator di log tidak lengkap | RAM kosong yang diperiksa sebelum Pilot kedua: **3,21 GB** (keluaran `Get-CimInstance Win32_OperatingSystem`, terlihat di transkrip terminal). |

## 2. Fakta yang diketahui

- Lenovo Performance Mode saat Pilot: `Best Performance` (tercatat di log).
- Windows Power Plan (`powercfg`): `Balanced`. Ini rencana daya (power plan) dan **tidak sama** dengan Power Mode pada Windows Settings.
- Windows Defender aktif (tercatat di log). Defender tidak dimatikan.
- Aplikasi yang tetap terbuka saat Pilot: VS Code (tercatat di log).

## 3. Yang tidak diketahui

- **Power Mode Windows (Settings > Sistem > Daya & baterai) saat Pilot berlangsung tidak diketahui** dan tidak dapat direkonstruksi. Nilainya tidak boleh disimpulkan dari Power Plan `Balanced`.
- Pengecekan Power Mode di Settings yang dilakukan setelah Pilot (bila ada) bukan bukti kondisi saat Pilot.

## 4. Dampak

- Koreksi ini hanya menyangkut metadata kondisi laptop. Nilai waktu, digest, dan integritas berkas pada CSV dan log tidak terpengaruh.
- Kondisi Power Mode yang tidak diketahui dicatat sebagai keterbatasan dan dibahas di laporan.
- Mulai versi program yang direvisi, Power Mode dicatat dari pilihan tetap (termasuk `tidak diperiksa`) dan RAM kosong dicatat sebagai angka GB.
