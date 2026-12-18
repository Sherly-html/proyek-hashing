"""Statistik deskriptif data utama (peran Iqbal). Hanya MEMBACA data mentah; tidak ada uji hipotesis."""
import argparse
import hashlib
import json
import math
import os
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import pandas as pd  # noqa: E402

AKAR = Path(__file__).resolve().parent.parent
SHA, BLAKE = "SHA-256", "BLAKE2b-256"
KOLOM = ["pair_id", "trial_no", "algorithm", "order_in_pair", "time_ms", "throughput_MBps", "digest_match",
         "valid", "invalid_reason", "file_size_bytes", "timestamp", "mode", "seed", "session_id"]
WARNA = {SHA: "#0072B2", BLAKE: "#D55E00"}


class Berhenti(Exception):
    pass


def sha256_berkas(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for blok in iter(lambda: f.read(1 << 20), b""):
            h.update(blok)
    return h.hexdigest()


def kuartil(nilai):
    """Median-of-halves (Gate A): Q1 = median paruh bawah, Q3 = median paruh atas.
    Untuk n genap kedua paruh sama besar (n=30: Q1 = data ke-8, Q3 = data ke-23);
    untuk n ganjil median data dikeluarkan dari kedua paruh."""
    s = sorted(float(x) for x in nilai)
    n = len(s)
    h = n // 2
    bawah, atas = s[:h], s[h + (n % 2):]
    med = lambda a: (a[len(a) // 2] if len(a) % 2 else (a[len(a) // 2 - 1] + a[len(a) // 2]) / 2)
    return med(bawah), med(atas)


def baca_konfigurasi():
    path = AKAR / "config" / "berkas.json"
    try:
        cfg = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as galat:
        raise Berhenti(f"config\\berkas.json tidak dapat dibaca: {galat}")
    if cfg.get("status") != "terkunci":
        raise Berhenti("Konfigurasi belum berstatus 'terkunci'.")
    return cfg


def periksa_manifest(csv_path):
    """Memastikan mentah.csv sama dengan yang dibekukan di manifest setelah eksperimen utama."""
    path = AKAR / "docs" / "manifest_setelah_eksperimen_utama.txt"
    if not path.is_file():
        raise Berhenti("docs\\manifest_setelah_eksperimen_utama.txt tidak ditemukan; data utama belum dibekukan.")
    for baris in path.read_text(encoding="utf-8-sig").splitlines():
        if not baris.strip() or baris.startswith("#"):
            continue
        hash_lama, rel, _ = baris.split("  ", 2)
        if rel.replace("/", "\\") == "data\\mentah\\mentah.csv":
            if sha256_berkas(csv_path) != hash_lama.lower():
                raise Berhenti("mentah.csv berbeda dari yang dibekukan di manifest. Analisis dihentikan.")
            return hash_lama.lower()
    raise Berhenti("mentah.csv tidak tercantum di manifest setelah eksperimen utama.")


def muat_dan_validasi(cfg):
    csv_path = AKAR / "data" / "mentah" / "mentah.csv"
    if not csv_path.is_file():
        raise Berhenti(f"{csv_path} tidak ditemukan.")
    sha_csv = periksa_manifest(csv_path)
    df = pd.read_csv(csv_path, dtype=str, keep_default_na=False, encoding="utf-8-sig")
    if list(df.columns) != KOLOM:
        raise Berhenti("Header mentah.csv tidak sesuai format.")
    n = int(cfg["jumlah_pasangan_utama"])
    masalah = []
    if len(df) != 2 * n:
        masalah.append(f"jumlah baris {len(df)} (seharusnya {2 * n})")
    if not (df["valid"] == "True").all() or not (df["digest_match"] == "True").all() or (df["invalid_reason"] != "").any():
        masalah.append("ada baris tidak valid, digest tidak cocok, atau alasan tidak valid terisi")
    if set(df["mode"]) != {"UTAMA"} or set(df["seed"]) != {str(cfg["seed_utama"])}:
        masalah.append("mode atau seed tidak sesuai konfigurasi")
    if set(df["file_size_bytes"]) != {str(cfg["ukuran_byte"])}:
        masalah.append("ukuran berkas di CSV tidak sama dengan konfigurasi")
    if df["session_id"].nunique() != 1:
        masalah.append("lebih dari satu session_id")
    if (df["pair_id"] != df["trial_no"]).any():
        masalah.append("ada percobaan ulang (trial_no berbeda dari pair_id)")
    df["pair_id"] = df["pair_id"].astype(int)
    df["time_ms"] = pd.to_numeric(df["time_ms"], errors="coerce")
    df["throughput_MBps"] = pd.to_numeric(df["throughput_MBps"], errors="coerce")
    df["order_in_pair"] = df["order_in_pair"].astype(int)
    if df[["time_ms", "throughput_MBps"]].isna().any().any() or not (df["time_ms"] > 0).all():
        masalah.append("ada waktu atau throughput yang kosong atau tidak positif")
    if sorted(df["pair_id"].unique()) != list(range(1, n + 1)):
        masalah.append(f"pair_id bukan 1..{n}")
    per_pair = df.groupby("pair_id")["algorithm"].apply(lambda s: sorted(s))
    if not all(p == sorted([SHA, BLAKE]) for p in per_pair):
        masalah.append("ada pasangan yang tidak memiliki tepat satu SHA-256 dan satu BLAKE2b-256")
    if not all(sorted(g["order_in_pair"]) == [1, 2] for _, g in df.groupby("pair_id")):
        masalah.append("urutan dalam pasangan tidak lengkap")
    if masalah:
        raise Berhenti("Validasi data utama gagal: " + "; ".join(masalah))
    return df, sha_csv, n


def susun_berpasangan(df):
    s = df[df["algorithm"] == SHA].set_index("pair_id")
    b = df[df["algorithm"] == BLAKE].set_index("pair_id")
    w = pd.DataFrame({
        "pair_id": s.index,
        "SHA256_ms": s["time_ms"].values,
        "BLAKE2b256_ms": b.loc[s.index, "time_ms"].values,
        "algoritma_pertama": ["SHA-256" if o == 1 else "BLAKE2b-256" for o in s["order_in_pair"].values],
        "SHA256_MBps": s["throughput_MBps"].values,
        "BLAKE2b256_MBps": b.loc[s.index, "throughput_MBps"].values,
    })
    w["D_ms"] = w["BLAKE2b256_ms"] - w["SHA256_ms"]  # D = BLAKE2b - SHA-256 (negatif = BLAKE2b lebih cepat)
    return w


def ringkas(nama, v):
    v = pd.Series(v, dtype=float)
    q1, q3 = kuartil(v)
    sd, var = v.std(ddof=1), v.var(ddof=1)  # varians sampel, pembagi n-1
    if abs(var - sd ** 2) > 1e-9:
        raise Berhenti(f"Pemeriksaan internal gagal: varians {var} tidak sama dengan SD kuadrat {sd ** 2} ({nama}).")
    return {"variabel": nama, "n": int(v.count()), "rata2": v.mean(), "median": v.median(), "SD": sd, "varians": var,
            "min": v.min(), "Q1": q1, "Q3": q3, "maks": v.max(), "IQR": q3 - q1,
            "CV_persen": v.std(ddof=1) / v.mean() * 100 if v.mean() > 0 else math.nan,
            "skewness": v.skew()}


def tabel_outlier(w):
    hasil = []
    for nama, kol in (("SHA-256 (ms)", "SHA256_ms"), ("BLAKE2b-256 (ms)", "BLAKE2b256_ms"), ("D = BLAKE2b - SHA-256 (ms)", "D_ms")):
        q1, q3 = kuartil(w[kol])
        iqr = q3 - q1
        for _, r in w.iterrows():
            x = r[kol]
            if x < q1 - 3 * iqr or x > q3 + 3 * iqr:
                kat = "ekstrem (di luar 3xIQR)"
            elif x < q1 - 1.5 * iqr or x > q3 + 1.5 * iqr:
                kat = "ringan (di luar 1.5xIQR)"
            else:
                continue
            hasil.append({"variabel": nama, "pair_id": int(r["pair_id"]), "nilai_ms": x, "kategori": kat,
                          "pagar_bawah_1.5": q1 - 1.5 * iqr, "pagar_atas_1.5": q3 + 1.5 * iqr,
                          "pagar_bawah_3": q1 - 3 * iqr, "pagar_atas_3": q3 + 3 * iqr,
                          "algoritma_pertama_pada_pasangan": r["algoritma_pertama"]})
    return pd.DataFrame(hasil, columns=["variabel", "pair_id", "nilai_ms", "kategori", "pagar_bawah_1.5", "pagar_atas_1.5",
                                        "pagar_bawah_3", "pagar_atas_3", "algoritma_pertama_pada_pasangan"])


def efek_urutan(df):
    t = df.assign(posisi=df["order_in_pair"].map({1: "pertama", 2: "kedua"})).groupby(["algorithm", "posisi"])["time_ms"]
    h = t.agg(["count", "mean", "median", "std"]).reset_index()
    h.columns = ["algoritma", "posisi_dalam_pasangan", "n", "rata2_ms", "median_ms", "SD_ms"]
    return h


def tulis_csv(df, path, timpa):
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists() and not timpa:
        raise Berhenti(f"{path} sudah ada dan tidak ditimpa. Pakai --timpa-hasil hanya bila memang ingin membuat ulang hasil turunan.")
    df.to_csv(path, index=False, float_format="%.6f", encoding="utf-8")


def simpan_gambar(fig, path, timpa):
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists() and not timpa:
        raise Berhenti(f"{path} sudah ada dan tidak ditimpa.")
    fig.savefig(path, dpi=200, bbox_inches="tight")
    plt.close(fig)


def gambar(w, folder, timpa):
    plt.rcParams.update({"font.size": 10, "axes.spines.top": False, "axes.spines.right": False})
    # 1. boxplot + titik
    fig, ax = plt.subplots(figsize=(6, 4.5))
    data = [w["SHA256_ms"], w["BLAKE2b256_ms"]]
    stats_kotak = []
    for v, alg in zip(data, (SHA, BLAKE)):  # Q1/Q3 median-of-halves (sama dengan tabel); kumis = data terjauh dalam 1,5xIQR
        q1, q3 = kuartil(v)
        iqr = q3 - q1
        dalam = [float(x) for x in v if q1 - 1.5 * iqr <= x <= q3 + 1.5 * iqr]
        stats_kotak.append({"label": alg, "q1": q1, "q3": q3, "med": float(pd.Series(v, dtype=float).median()),
                            "whislo": min(dalam), "whishi": max(dalam), "fliers": []})
    ax.bxp(stats_kotak, widths=0.45, showfliers=False, medianprops={"color": "#222222", "lw": 1.6})
    for i, (v, alg) in enumerate(zip(data, (SHA, BLAKE)), start=1):
        jit = [(((k * 37) % 11) - 5) / 40 for k in range(len(v))]
        ax.scatter([i + j for j in jit], v, s=18, color=WARNA[alg], alpha=0.75, zorder=3)
    ax.set_ylabel("Waktu hashing (ms)")
    ax.set_title("Waktu hashing per algoritma (n = %d pasangan)" % len(w))
    fig.text(0.5, -0.01, "Kotak = Q1-Q3 (median-of-halves); garis = median; kumis = data terjauh dalam 1,5xIQR; titik = tiap pengukuran.",
             ha="center", va="top", fontsize=7.5)
    simpan_gambar(fig, folder / "01_boxplot_waktu.png", timpa)
    # 2. garis berpasangan
    fig, ax = plt.subplots(figsize=(6, 4.5))
    for _, r in w.iterrows():
        ax.plot([0, 1], [r["SHA256_ms"], r["BLAKE2b256_ms"]], color="#777777", alpha=0.5, lw=0.9)
    ax.scatter([0] * len(w), w["SHA256_ms"], color=WARNA[SHA], s=22, zorder=3)
    ax.scatter([1] * len(w), w["BLAKE2b256_ms"], color=WARNA[BLAKE], s=22, zorder=3)
    ax.set_xticks([0, 1], [SHA, BLAKE])
    ax.set_xlim(-0.3, 1.3)
    ax.set_ylabel("Waktu hashing (ms)")
    ax.set_title("Setiap garis = satu pasangan pengukuran")
    simpan_gambar(fig, folder / "02_garis_berpasangan.png", timpa)
    # 3. histogram selisih D
    fig, ax = plt.subplots(figsize=(6, 4.5))
    ax.hist(w["D_ms"], bins=12, color="#999999", edgecolor="white")
    ax.axvline(w["D_ms"].median(), color="#222222", ls="--", lw=1.2, label="median D")
    ax.axvline(0, color="#CC0000", lw=1.2, label="D = 0")
    ax.set_xlabel("D = BLAKE2b-256 - SHA-256 (ms); negatif = BLAKE2b lebih cepat")
    ax.set_ylabel("Jumlah pasangan")
    ax.set_title("Distribusi selisih berpasangan D")
    ax.legend(frameon=False)
    simpan_gambar(fig, folder / "03_histogram_selisih_D.png", timpa)
    # 4. urutan pengukuran
    fig, ax = plt.subplots(figsize=(7, 4.5))
    ax.plot(w["pair_id"], w["SHA256_ms"], "o-", color=WARNA[SHA], ms=4, lw=0.9, label=SHA)
    ax.plot(w["pair_id"], w["BLAKE2b256_ms"], "o-", color=WARNA[BLAKE], ms=4, lw=0.9, label=BLAKE)
    ax.set_xlabel("Nomor pasangan (urutan pengukuran)")
    ax.set_ylabel("Waktu hashing (ms)")
    ax.set_title("Waktu per pasangan menurut urutan pengukuran")
    ax.legend(frameon=False)
    simpan_gambar(fig, folder / "04_urutan_pengukuran.png", timpa)


def jalankan(timpa):
    cfg = baca_konfigurasi()
    df, sha_csv, n = muat_dan_validasi(cfg)
    if not timpa:
        ada = [p for p in [AKAR / "data" / "bersih" / "data_berpasangan.csv", AKAR / "hasil" / "statistik_deskriptif.csv",
                           AKAR / "hasil" / "outlier_iqr.csv", AKAR / "hasil" / "efek_urutan_deskriptif.csv"]
               + [AKAR / "hasil" / "grafik" / n for n in ("01_boxplot_waktu.png", "02_garis_berpasangan.png",
                                                          "03_histogram_selisih_D.png", "04_urutan_pengukuran.png")] if p.exists()]
        if ada:
            raise Berhenti("Hasil turunan sudah ada dan tidak ditimpa: " + ", ".join(p.name for p in ada)
                           + ". Pakai --timpa-hasil hanya bila memang ingin membuat ulang.")
    w = susun_berpasangan(df)
    print(f"Data utama divalidasi: {len(df)} baris, {n} pasangan. SHA-256 mentah.csv = {sha_csv}")
    ringkasan = pd.DataFrame([ringkas("SHA-256 (ms)", w["SHA256_ms"]), ringkas("BLAKE2b-256 (ms)", w["BLAKE2b256_ms"]),
                              ringkas("D = BLAKE2b - SHA-256 (ms)", w["D_ms"]),
                              ringkas("Throughput SHA-256 (MB/s)", w["SHA256_MBps"]),
                              ringkas("Throughput BLAKE2b-256 (MB/s)", w["BLAKE2b256_MBps"])])
    outlier = tabel_outlier(w)
    urutan = efek_urutan(df)
    tulis_csv(w, AKAR / "data" / "bersih" / "data_berpasangan.csv", timpa)
    tulis_csv(ringkasan, AKAR / "hasil" / "statistik_deskriptif.csv", timpa)
    tulis_csv(outlier, AKAR / "hasil" / "outlier_iqr.csv", timpa)
    tulis_csv(urutan, AKAR / "hasil" / "efek_urutan_deskriptif.csv", timpa)
    gambar(w, AKAR / "hasil" / "grafik", timpa)
    pd.set_option("display.width", 200)
    pd.set_option("display.float_format", lambda x: f"{x:.4f}")
    print("\n--- Statistik deskriptif (BUKAN uji hipotesis; kuartil median-of-halves) ---")
    print(ringkasan.to_string(index=False))
    print("\n--- Nilai di luar pagar IQR (tidak dihapus; hanya ditandai) ---")
    print(outlier.to_string(index=False) if len(outlier) else "tidak ada")
    print("\n--- Waktu menurut posisi dalam pasangan (deskriptif) ---")
    print(urutan.to_string(index=False))
    print(f"\nAlgoritma pertama: BLAKE2b-256 pada {(w['algoritma_pertama'] == BLAKE).sum()} pasangan, "
          f"SHA-256 pada {(w['algoritma_pertama'] == SHA).sum()} pasangan.")
    print("\nHasil ditulis ke: data\\bersih\\data_berpasangan.csv, hasil\\statistik_deskriptif.csv, hasil\\outlier_iqr.csv, "
          "hasil\\efek_urutan_deskriptif.csv, hasil\\grafik\\01..04_*.png")
    print("Data mentah (data\\mentah\\mentah.csv) tidak diubah.")
    return 0


def main():
    parser = argparse.ArgumentParser(description="Statistik deskriptif data utama (hanya membaca data mentah)")
    parser.add_argument("--timpa-hasil", action="store_true", help="buat ulang file hasil turunan yang sudah ada")
    parser.add_argument("--akar", help="khusus pengujian: folder proyek sementara")
    args = parser.parse_args()
    global AKAR
    if args.akar:
        AKAR = Path(args.akar).resolve()
    try:
        return jalankan(args.timpa_hasil)
    except Berhenti as galat:
        print(f"BERHENTI: {galat}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
