"""Pemeriksaan akhir revisi hasil analisis. HANYA MEMBACA; tidak menulis atau mengubah file apa pun.
Membandingkan hasil baru dengan cadangan versi lama dan memeriksa integritas data mentah serta konfigurasi."""
import argparse
import csv
import fnmatch
import hashlib
import json
import math
import os
import struct
import sys
from pathlib import Path

AKAR = Path(__file__).resolve().parent.parent
HASIL = []


def catat(status, teks):
    HASIL.append(status)
    print(f"[{status}] {teks}")


def sha(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for blok in iter(lambda: f.read(1 << 20), b""):
            h.update(blok)
    return h.hexdigest()


def baca_csv(path):
    with open(path, encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def png_dim(path):
    with open(path, "rb") as f:
        kepala = f.read(24)
    if kepala[:8] != b"\x89PNG\r\n\x1a\n" or kepala[12:16] != b"IHDR":
        return None
    return struct.unpack(">II", kepala[16:24])


def varians(v):
    m = sum(v) / len(v)
    return sum((x - m) ** 2 for x in v) / (len(v) - 1)


def main():
    ap = argparse.ArgumentParser(description="Pemeriksaan akhir (hanya membaca)")
    ap.add_argument("--cadangan", required=True, help="folder cadangan hasil_v1_* yang dibuat pada Langkah A")
    ap.add_argument("--akar", help="khusus pengujian")
    a = ap.parse_args()
    akar = Path(a.akar).resolve() if a.akar else AKAR
    cad = Path(a.cadangan)
    print(f"Folder proyek : {akar}\nFolder cadangan: {cad}\n")

    # 1. data mentah dan konfigurasi
    print("--- 1. Integritas data mentah, konfigurasi, dan berkas terlindungi ---")
    sebelum = cad / "hash_dilindungi_sebelum.txt"
    if not sebelum.is_file():
        catat("GAGAL", "hash_dilindungi_sebelum.txt tidak ada di folder cadangan")
    else:
        beda, n = [], 0
        for baris in sebelum.read_text(encoding="utf-8-sig").splitlines():
            if not baris.strip():
                continue
            h, rel = baris.split("  ", 1)
            n += 1
            p = akar / rel
            if not p.is_file() or sha(p) != h.lower():
                beda.append(rel)
        catat("LOLOS" if not beda and n else "GAGAL", f"{n} berkas terlindungi (data mentah, pilot, uji-kode, log, konfigurasi, manifest eksperimen, benchmark.py, kunci_berkas.py) identik dengan sebelum revisi"
              + (f"; BERBEDA: {beda}" if beda else ""))
    mentah = akar / "data" / "mentah" / "mentah.csv"
    man = akar / "docs" / "manifest_setelah_eksperimen_utama.txt"
    cocok = False
    for baris in man.read_text(encoding="utf-8-sig").splitlines():
        if baris and not baris.startswith("#"):
            h, rel, _ = baris.split("  ", 2)
            if rel.replace("/", "\\") == "data\\mentah\\mentah.csv":
                cocok = sha(mentah) == h.lower()
    catat("LOLOS" if cocok else "GAGAL", "mentah.csv sama dengan manifest setelah eksperimen utama")
    catat("LOLOS" if not os.access(mentah, os.W_OK) else "PERINGATAN", "mentah.csv berstatus read-only")
    cfg = json.loads((akar / "config" / "berkas.json").read_text(encoding="utf-8-sig"))
    catat("LOLOS" if (cfg.get("status") == "terkunci" and cfg.get("seed_utama") == 507 and cfg.get("jumlah_pasangan_utama") == 30) else "GAGAL",
          "berkas.json: status terkunci, seed 507, 30 pasangan")

    # 2. keluaran yang tidak boleh berubah
    print("\n--- 2. Keluaran yang seharusnya identik dengan versi lama ---")
    for rel in ("data/bersih/data_berpasangan.csv", "hasil/outlier_iqr.csv", "hasil/efek_urutan_deskriptif.csv", "hasil/ringkasan_workbook.csv"):
        lama, baru = cad / rel, akar / rel
        ok = lama.is_file() and baru.is_file() and sha(lama) == sha(baru)
        catat("LOLOS" if ok else "GAGAL", f"{rel.replace('/', chr(92))} identik byte per byte")

    # 3. statistik deskriptif: kolom lama sama, varians benar
    print("\n--- 3. statistik_deskriptif.csv (kolom lama sama; varians = SD^2) ---")
    lama = baca_csv(cad / "hasil" / "statistik_deskriptif.csv")
    baru = baca_csv(akar / "hasil" / "statistik_deskriptif.csv")
    beda = [(x["variabel"], k) for x, y in zip(lama, baru) for k in x if x[k] != y.get(k)]
    catat("LOLOS" if len(lama) == len(baru) and not beda else "GAGAL", f"semua kolom lama dan nilainya identik ({len(lama)} baris)" + (f"; BEDA: {beda}" if beda else ""))
    catat("LOLOS" if [k for k in baru[0] if k not in lama[0]] == ["varians"] else "GAGAL", f"satu-satunya kolom baru: {[k for k in baru[0] if k not in lama[0]]}")
    pasangan = baca_csv(akar / "data" / "bersih" / "data_berpasangan.csv")
    kolom = {"SHA-256 (ms)": "SHA256_ms", "BLAKE2b-256 (ms)": "BLAKE2b256_ms", "D = BLAKE2b - SHA-256 (ms)": "D_ms",
             "Throughput SHA-256 (MB/s)": "SHA256_MBps", "Throughput BLAKE2b-256 (MB/s)": "BLAKE2b256_MBps"}
    maks_sd2, maks_data, buruk = 0.0, 0.0, []
    for y in baru:
        sd, var = float(y["SD"]), float(y["varians"])
        tol = 2 * sd * 1e-6 + 1e-9  # CSV dibulatkan 6 desimal; pemeriksaan 1e-9 pada nilai penuh sudah dilakukan di dalam deskriptif.py
        d1 = abs(var - sd ** 2)
        d2 = abs(var - varians([float(r[kolom[y["variabel"]]]) for r in pasangan]))
        maks_sd2, maks_data = max(maks_sd2, d1), max(maks_data, d2)
        if d1 > tol or d2 > tol * 10:
            buruk.append(y["variabel"])
    catat("LOLOS" if not buruk else "GAGAL", f"varians = SD^2 dalam batas pembulatan CSV (selisih maks {maks_sd2:.2e}) dan = varians sampel (n-1) dari data_berpasangan.csv (selisih maks {maks_data:.2e})"
          + (f"; BURUK: {buruk}" if buruk else ""))

    # 4. JSON inferensial
    print("\n--- 4. uji_inferensial.json (nilai sama; hanya field baru yang diizinkan) ---")
    ja = json.loads((cad / "hasil" / "uji_inferensial.json").read_text(encoding="utf-8"))
    jb = json.loads((akar / "hasil" / "uji_inferensial.json").read_text(encoding="utf-8"))
    baru_k, beda_k = [], []

    def jalan(x, y, p=""):
        if isinstance(x, dict) and isinstance(y, dict):
            for k in sorted(set(x) | set(y)):
                if k not in x:
                    baru_k.append(p + "/" + k)
                elif k not in y:
                    beda_k.append("HILANG " + p + "/" + k)
                else:
                    jalan(x[k], y[k], p + "/" + k)
        elif x != y:
            beda_k.append(f"BEDA {p}: {x} -> {y}")
    jalan(ja, jb)
    diharap = {f"/{blok}/efek/{k}" for blok in ("utama_n30", "sensitivitas_n29")
               for k in ("perubahan_relatif_BLAKE_persen", "throughput_dari_rata2_waktu_SHA_MBps", "throughput_dari_rata2_waktu_BLAKE_MBps")}
    catat("LOLOS" if not beda_k else "GAGAL", "tidak ada nilai lama yang berubah atau hilang" + (f": {beda_k}" if beda_k else ""))
    catat("LOLOS" if set(baru_k) == diharap else "GAGAL", f"field baru tepat {len(diharap)} yang disetujui (perubahan relatif dan throughput pembanding)" + ("" if set(baru_k) == diharap else f"; ditemukan: {baru_k}"))
    u, s = jb["utama_n30"], jb["sensitivitas_n29"]
    ok = (u["n"] == 30 and s["n"] == 29 and u["keputusan"] == "Gagal Tolak H0" and s["keputusan"] == "Gagal Tolak H0"
          and u["t"]["cocok_manual_scipy"] and s["t"]["cocok_manual_scipy"] and u["wilcoxon"] is not None and s["wilcoxon"] is None
          and u["D_ekstrem_3IQR_pair_id"] == [4] and jb["dikeluarkan_pair_id"] == [4])
    catat("LOLOS" if ok else "GAGAL", "n=30 utama dan n=29 sensitivitas; keduanya Gagal Tolak H0; t manual = scipy; Wilcoxon hanya di n=30; pasangan ekstrem [4]")
    d1, d2 = u["efek"]["pengurangan_persen"], u["efek"]["perubahan_relatif_BLAKE_persen"]
    catat("LOLOS" if math.isclose(d1, -d2, abs_tol=1e-9) else "GAGAL",
          f"pengurangan waktu {d1:.4f}% dan perubahan relatif {d2:+.4f}% adalah nilai yang sama dengan tanda dibalik")

    # 5. perbandingan CSV dan laporan
    print("\n--- 5. perbandingan_n30_vs_sensitivitas.csv dan laporan_uji.txt ---")
    ca = baca_csv(cad / "hasil" / "perbandingan_n30_vs_sensitivitas.csv")
    cb = baca_csv(akar / "hasil" / "perbandingan_n30_vs_sensitivitas.csv")
    nilai_beda = [(x["ukuran"], k) for x, y in zip(ca, cb) for k in x if k != "ukuran" and x[k] != y[k]]
    label_beda = [(x["ukuran"], y["ukuran"]) for x, y in zip(ca, cb) if x["ukuran"] != y["ukuran"]]
    catat("LOLOS" if len(ca) == len(cb) and not nilai_beda else "GAGAL", f"semua nilai identik ({len(ca)} baris)" + (f"; BEDA: {nilai_beda}" if nilai_beda else ""))
    catat("LOLOS" if len(label_beda) == 1 and label_beda[0][0] == "pengurangan waktu (%)" else "GAGAL", f"hanya satu label berubah: {label_beda}")
    teks = (akar / "hasil" / "laporan_uji.txt").read_text(encoding="utf-8")
    wajib = ["Keputusan: GAGAL TOLAK H0", "RATA-RATA DARI THROUGHPUT TIAP PENGUKURAN", "Perubahan relatif waktu BLAKE2b-256", "[E] Wilcoxon signed-rank",
             "Levene: N/A", "Hasil ditulis ke folder hasil", "Data mentah, log, konfigurasi, dan hasil deskriptif tidak diubah."]
    kurang = [t for t in wajib if t not in teks]
    catat("LOLOS" if not kurang and teks.count("Keputusan: GAGAL TOLAK H0") == 2 else "GAGAL", "laporan_uji.txt memuat 2 keputusan dan semua bagian wajib, termasuk dua baris penutup" + (f"; KURANG: {kurang}" if kurang else ""))

    # 6. grafik
    print("\n--- 6. Grafik 01-08 ---")
    nama = ["01_boxplot_waktu", "02_garis_berpasangan", "03_histogram_selisih_D", "04_urutan_pengukuran", "05_histogram_waktu_per_algoritma",
            "06_rata2_ci95", "07_qq_selisih_D", "08_perbandingan_rata2_ci95"]
    for n in nama:
        p = akar / "hasil" / "grafik" / f"{n}.png"
        dim = png_dim(p) if p.is_file() else None
        if dim is None:
            catat("GAGAL", f"{n}.png tidak ada atau bukan PNG valid")
            continue
        lamap = cad / "hasil" / "grafik" / f"{n}.png"
        if n == "01_boxplot_waktu":
            st, ket = ("LOLOS", "BERUBAH (diharapkan: perbaikan G1)") if (lamap.is_file() and sha(lamap) != sha(p)) else ("PERINGATAN", "tidak berubah; G1 belum terlihat")
        elif n == "08_perbandingan_rata2_ci95":
            st, ket = "LOLOS", "grafik baru (P2)"
        else:
            st, ket = ("LOLOS", "identik dengan versi lama") if (lamap.is_file() and sha(lamap) == sha(p)) else ("GAGAL", "BERBEDA dari versi lama (tidak disetujui)")
        catat(st, f"{n}.png {dim[0]}x{dim[1]} px, {p.stat().st_size} byte: {ket}")

    # 7. kode dan dokumentasi
    print("\n--- 7. Kode, dokumentasi, repositori ---")
    for rel in ("src/deskriptif.py", "src/uji.py", "src/periksa_hasil.py", "README.md", ".gitignore", "requirements.txt"):
        p = akar / rel
        catat("LOLOS" if p.is_file() and p.stat().st_size > 0 else "GAGAL", f"{rel.replace('/', chr(92))} ada ({p.stat().st_size if p.is_file() else 0} byte; SHA-256 {sha(p)[:16] if p.is_file() else '-'}...)")
    arsip = sorted(x.name for x in (akar / "src" / "arsip").glob("*_v1_*.py")) if (akar / "src" / "arsip").is_dir() else []
    catat("LOLOS" if any(x.startswith("deskriptif_v1_") for x in arsip) and any(x.startswith("uji_v1_") for x in arsip) else "GAGAL", f"arsip skrip lama ada: {arsip}")
    catat("LOLOS" if "varians" in (akar / "src" / "deskriptif.py").read_text(encoding="utf-8") and "08_perbandingan" in (akar / "src" / "uji.py").read_text(encoding="utf-8") else "GAGAL",
          "skrip terpasang memuat revisi varians dan grafik 08")
    pola = [x.strip() for x in (akar / ".gitignore").read_text(encoding="utf-8").splitlines() if x.strip() and not x.startswith("#")]

    def diabaikan(rel):
        bagian = rel.split("/")
        for pl in pola:
            if pl.endswith("/") and pl[:-1] in bagian[:-1]:
                return True
            if not pl.endswith("/") and fnmatch.fnmatch(bagian[-1], pl):
                return True
        return False
    penting = ["data/mentah/mentah.csv", "data/bersih/data_berpasangan.csv", "src/benchmark.py", "src/deskriptif.py", "src/uji.py", "src/kunci_berkas.py",
               "src/periksa_hasil.py", "config/berkas.json", "requirements.txt", "README.md", "docs/manifest_setelah_eksperimen_utama.txt",
               "hasil/laporan_uji.txt", "hasil/grafik/08_perbandingan_rata2_ci95.png"]
    terabaikan = [x for x in penting if diabaikan(x)]
    sampah = [x for x in (".venv/Scripts/python.exe", "src/__pycache__/uji.cpython-313.pyc") if not diabaikan(x)]
    catat("LOLOS" if not terabaikan and not sampah else "GAGAL", f"aturan .gitignore: file penting tidak terabaikan, .venv dan __pycache__ terabaikan" + (f"; TERABAIKAN: {terabaikan}; TIDAK TERABAIKAN: {sampah}" if terabaikan or sampah else ""))
    ada = (akar / "docs" / "manifest_hasil_analisis.txt").exists()
    catat("INFO", "manifest_hasil_analisis.txt " + ("SUDAH ADA (Langkah E sudah dijalankan?)" if ada else "belum ada (benar; dibuat di Langkah E setelah pemeriksaan ini lolos)"))

    print(f"\nRINGKASAN: LOLOS {HASIL.count('LOLOS')} | GAGAL {HASIL.count('GAGAL')} | PERINGATAN {HASIL.count('PERINGATAN')} | INFO {HASIL.count('INFO')}")
    print("PEMERIKSAAN AKHIR: " + ("LOLOS - boleh lanjut ke Langkah E." if HASIL.count("GAGAL") == 0 else "ADA YANG GAGAL - jangan lanjut ke Langkah E; kirim output ini."))
    return 1 if HASIL.count("GAGAL") else 0


if __name__ == "__main__":
    sys.exit(main())
