"""Analisis inferensial data utama (peran Hilvanada): paired t-test satu arah, asumsi, ukuran efek,
Wilcoxon tambahan (bila indikator Gate A muncul), dan analisis sensitivitas. Hanya MEMBACA data mentah."""
import argparse
import json
import math
import sys
import warnings
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
import scipy  # noqa: E402
from scipy import stats  # noqa: E402

import deskriptif as DS  # noqa: E402  (modul pendamping: validasi data, kuartil median-of-halves)

ALPHA = 0.05
BATAS_SKEW = 2.0
LAPORAN = []


def cetak(teks=""):
    print(teks)
    LAPORAN.append(teks)


def fp(p):
    return f"{p:.6f}" if p >= 1e-4 else f"{p:.3e}"


def f(x, d=4):
    return "tidak terdefinisi" if x is None or (isinstance(x, float) and not math.isfinite(x)) else f"{x:.{d}f}"


def ringkas_alg(x):
    x = pd.Series(x, dtype=float)
    n = int(x.count())
    q1, q3 = DS.kuartil(x)
    sd = x.std(ddof=1)
    tk = stats.t.ppf(1 - ALPHA / 2, n - 1)
    se = sd / math.sqrt(n)
    return {"n": n, "mean": x.mean(), "median": x.median(), "SD": sd, "min": x.min(), "Q1": q1, "Q3": q3, "maks": x.max(),
            "skewness": x.skew(), "SE": se, "t_CI": tk, "CI_bawah": x.mean() - tk * se, "CI_atas": x.mean() + tk * se,
            "lebar_CI": 2 * tk * se, "CV_persen": sd / x.mean() * 100}


def wilcoxon_tambahan(d):
    d = np.asarray(d, dtype=float)
    nz = d[d != 0]
    if len(nz) == 0:
        return {"n_efektif": 0, "r_rb": None, "catatan": "seluruh D bernilai nol: r_rb tidak terdefinisi"}
    rk = stats.rankdata(np.abs(nz))  # ties: peringkat rata-rata
    wp, wm = float(rk[nz > 0].sum()), float(rk[nz < 0].sum())
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        p = stats.wilcoxon(d, alternative="less", zero_method="wilcox").pvalue
    return {"n_efektif": int(len(nz)), "W_plus": wp, "W_minus": wm, "p_satu_arah": float(p),
            "r_rb": (wp - wm) / (wp + wm), "median_D_ms": float(np.median(d)), "ties": bool(len(set(np.abs(nz))) < len(nz))}


def analisis(w, ukuran_mb):
    sha, bl, d = w["SHA256_ms"].astype(float), w["BLAKE2b256_ms"].astype(float), w["D_ms"].astype(float)
    n = len(w)
    r = {"n": n, "df": n - 1, "SHA-256": ringkas_alg(sha), "BLAKE2b-256": ringkas_alg(bl), "D": ringkas_alg(d)}
    # asumsi pada D
    sw = stats.shapiro(d)
    q1, q3 = r["D"]["Q1"], r["D"]["Q3"]
    iqr = q3 - q1
    ekstrem = [int(p) for p, x in zip(w["pair_id"], d) if x < q1 - 3 * iqr or x > q3 + 3 * iqr]
    r["shapiro_W"], r["shapiro_p"] = float(sw.statistic), float(sw.pvalue)
    r["D_ekstrem_3IQR_pair_id"] = ekstrem
    r["indikator_A1_skew"] = bool(abs(r["D"]["skewness"]) > BATAS_SKEW)
    r["indikator_A1_ekstrem"] = bool(ekstrem)
    r["indikator_A1_muncul"] = r["indikator_A1_skew"] or r["indikator_A1_ekstrem"]
    # paired t-test satu arah (ekor kiri): hitung manual lalu cocokkan dengan scipy
    dl = [float(x) for x in d]
    dbar = sum(dl) / n
    sdd = math.sqrt(sum((x - dbar) ** 2 for x in dl) / (n - 1))
    se = sdd / math.sqrt(n)
    t_manual = dbar / se
    p_manual = float(stats.t.cdf(t_manual, n - 1))
    tt = stats.ttest_rel(bl, sha, alternative="less")
    r["t"] = {"D_bar": dbar, "SD_D": sdd, "SE_D": se, "t_manual": t_manual, "t_scipy": float(tt.statistic),
              "p_manual": p_manual, "p_scipy": float(tt.pvalue), "t_kritis": float(stats.t.ppf(ALPHA, n - 1)),
              "cocok_manual_scipy": bool(abs(t_manual - tt.statistic) < 1e-9 and abs(p_manual - tt.pvalue) < 1e-12)}
    r["keputusan"] = "Tolak H0" if p_manual < ALPHA else "Gagal Tolak H0"
    tk = stats.t.ppf(1 - ALPHA / 2, n - 1)
    r["CI_D"] = {"bawah": dbar - tk * se, "atas": dbar + tk * se, "lebar": 2 * tk * se}
    # ukuran efek
    ms, mb = r["SHA-256"]["mean"], r["BLAKE2b-256"]["mean"]
    r["efek"] = {"d_z": dbar / sdd, "pengurangan_persen": (ms - mb) / ms * 100, "speedup_SHA_per_BLAKE": ms / mb,
                 "perubahan_relatif_BLAKE_persen": (mb - ms) / ms * 100,
                 "throughput_SHA_MBps": float(w["SHA256_MBps"].astype(float).mean()),
                 "throughput_BLAKE_MBps": float(w["BLAKE2b256_MBps"].astype(float).mean()),
                 "throughput_dari_rata2_waktu_SHA_MBps": ukuran_mb / (ms / 1000),
                 "throughput_dari_rata2_waktu_BLAKE_MBps": ukuran_mb / (mb / 1000)}
    r["wilcoxon"] = wilcoxon_tambahan(d) if r["indikator_A1_muncul"] else None
    return r


def cetak_analisis(r, judul):
    n = r["n"]
    cetak(f"\n{'=' * 78}\n{judul}\n{'=' * 78}")
    cetak("\n[A] Statistik tiap algoritma (isi workbook B21-C31; kuartil median-of-halves; CI 95% dua sisi)")
    cetak(f"{'statistik':<12}{'SHA-256':>14}{'BLAKE2b-256':>14}")
    for k, nama in (("n", "n"), ("mean", "mean (ms)"), ("median", "median"), ("SD", "SD"), ("min", "min"), ("Q1", "Q1"),
                    ("Q3", "Q3"), ("maks", "maks"), ("skewness", "skewness"), ("CI_bawah", "CI bawah"),
                    ("CI_atas", "CI atas"), ("lebar_CI", "lebar CI"), ("CV_persen", "CV (%)")):
        a, b = r["SHA-256"][k], r["BLAKE2b-256"][k]
        cetak(f"{nama:<12}{(str(a) if k == 'n' else f(a)):>14}{(str(b) if k == 'n' else f(b)):>14}")
    cetak(f"Perbandingan: SD SHA-256 = {f(r['SHA-256']['SD'])} ms vs BLAKE2b-256 = {f(r['BLAKE2b-256']['SD'])} ms; "
          f"lebar CI = {f(r['SHA-256']['lebar_CI'])} vs {f(r['BLAKE2b-256']['lebar_CI'])} ms. SD = sebaran data; CI = ketidakpastian estimasi rata-rata.")
    cetak(f"\n[B] Pemeriksaan asumsi pada D = BLAKE2b-256 - SHA-256 (n = {n})")
    cetak(f"Shapiro-Wilk pada selisih: W = {f(r['shapiro_W'])}, p = {r['shapiro_p']:.6g} "
          f"({'p < 0,05: ada bukti penyimpangan dari normal' if r['shapiro_p'] < ALPHA else 'p >= 0,05: belum cukup bukti menyimpang'}; "
          "p saja tidak otomatis memicu Wilcoxon dan tidak mengganti uji utama)")
    cetak(f"Skewness D (terkoreksi, setara SKEW Excel) = {f(r['D']['skewness'])} (indikator A1 jika |skewness| > {BATAS_SKEW:g}: "
          f"{'MUNCUL' if r['indikator_A1_skew'] else 'tidak muncul'})")
    cetak(f"Pencilan ekstrem D (di luar 3 x IQR): pair_id {r['D_ekstrem_3IQR_pair_id'] or 'tidak ada'} "
          f"(indikator A1: {'MUNCUL' if r['indikator_A1_ekstrem'] else 'tidak muncul'})")
    cetak("Levene: N/A, sampel berpasangan (tidak dihitung).")
    t = r["t"]
    cetak("\n[C] Uji utama: paired t-test satu arah (ekor kiri). H0: mu_D = 0; H1: mu_D < 0; alpha = 0,05")
    cetak(f"D_bar = {f(t['D_bar'])} ms | s_D = {f(t['SD_D'])} ms | SE = {f(t['SE_D'])} ms | n = {n} | df = {r['df']}")
    cetak(f"t hitung = {f(t['t_manual'])} (manual) / {f(t['t_scipy'])} (scipy) | t kritis (ekor kiri, alpha 0,05) = {f(t['t_kritis'], 3)}")
    cetak(f"p-value satu arah = {fp(t['p_manual'])} (manual dari CDF t) / {fp(t['p_scipy'])} (scipy) | cocok: {'ya' if t['cocok_manual_scipy'] else 'TIDAK'}")
    cetak(f"Aturan keputusan: Tolak H0 bila p < 0,05. Keputusan: {r['keputusan'].upper()}")
    cetak(f"CI 95% selisih D (dua sisi; disarankan): [{f(r['CI_D']['bawah'])}; {f(r['CI_D']['atas'])}] ms, lebar {f(r['CI_D']['lebar'])} ms. "
          "CI dua sisi tidak setara dengan uji satu arah; keputusan mengikuti p-value satu arah.")
    e = r["efek"]
    cetak("\n[D] Ukuran efek dan dampak praktis")
    cetak(f"d_z = D_bar / s_D = {f(e['d_z'])} (positif: SHA-256 cenderung lebih cepat; negatif: BLAKE2b-256 cenderung lebih cepat)")
    cetak(f"Persentase pengurangan waktu BLAKE2b-256 terhadap SHA-256 = (mean SHA - mean BLAKE) / mean SHA x 100% = {f(e['pengurangan_persen'], 2)}% "
          "(positif: rata-rata BLAKE2b lebih singkat; negatif: lebih lama)")
    cetak(f"Perubahan relatif waktu BLAKE2b-256 terhadap SHA-256 = (mean BLAKE - mean SHA) / mean SHA x 100% = {e['perubahan_relatif_BLAKE_persen']:+.2f}% "
          "(tanda positif: BLAKE2b lebih lama; ini nilai yang sama dengan di atas dengan tanda dibalik, bukan hasil baru)")
    cetak(f"Speedup (mean SHA-256 / mean BLAKE2b-256) = {f(e['speedup_SHA_per_BLAKE'])} (opsional)")
    cetak(f"Rata-rata throughput (MB/s; 1 MB = 1.000.000 byte) = RATA-RATA DARI THROUGHPUT TIAP PENGUKURAN (kolom throughput_MBps): "
          f"SHA-256 = {f(e['throughput_SHA_MBps'], 2)}; BLAKE2b-256 = {f(e['throughput_BLAKE_MBps'], 2)}")
    cetak(f"Sebagai pembanding (informasi, bukan nilai utama): ukuran berkas / rata-rata waktu = SHA-256 {f(e['throughput_dari_rata2_waktu_SHA_MBps'], 2)}; "
          f"BLAKE2b-256 {f(e['throughput_dari_rata2_waktu_BLAKE_MBps'], 2)} MB/s. Keduanya sah; selisihnya wajar karena rata-rata rasio berbeda dari rasio rata-rata.")
    cetak("\n[E] Wilcoxon signed-rank (analisis TAMBAHAN; ekor kiri; alpha 0,05)")
    wc = r["wilcoxon"]
    if wc is None:
        cetak("Tidak dijalankan: indikator A1 tidak muncul pada data ini.")
    elif wc["r_rb"] is None:
        cetak(wc["catatan"])
    else:
        cetak(f"Indikator A1 muncul. W+ = {f(wc['W_plus'], 1)} | W- = {f(wc['W_minus'], 1)} | n efektif = {wc['n_efektif']} | "
              f"p satu arah = {fp(wc['p_satu_arah'])} | r_rb = {f(wc['r_rb'])} | median D = {f(wc['median_D_ms'])} ms | ties: {'ada' if wc['ties'] else 'tidak ada'}")
        cetak("Catatan: Wilcoxon bergantung pada asumsi simetri D; tidak menggantikan uji utama; r_rb bukan persentase percepatan "
              "dan tidak dinilai dengan patokan Cohen. Keputusan memakai atau tidak memakai Wilcoxon ditulis kelompok beserta alasannya.")


def gambar(w, rd, folder, timpa):
    plt.rcParams.update({"font.size": 10, "axes.spines.top": False, "axes.spines.right": False})
    # 05 histogram waktu tiap algoritma
    fig, ax = plt.subplots(1, 2, figsize=(9, 4))
    for a, kol, alg in zip(ax, ("SHA256_ms", "BLAKE2b256_ms"), (DS.SHA, DS.BLAKE)):
        a.hist(w[kol], bins=10, color=DS.WARNA[alg], edgecolor="white")
        a.axvline(w[kol].mean(), color="#222222", ls="--", lw=1.1, label="rata-rata")
        a.set_title(f"{alg} (n = {len(w)})")
        a.set_xlabel("Waktu hashing (ms)")
        a.set_ylabel("Jumlah pasangan")
        a.legend(frameon=False)
    DS.simpan_gambar(fig, folder / "05_histogram_waktu_per_algoritma.png", timpa)
    # 06 mean + CI 95% (dua panel dengan sumbu y sendiri-sendiri agar CI terbaca)
    fig, ax = plt.subplots(1, 2, figsize=(8, 4.5))
    for a_, (alg, key, kol) in zip(ax, ((DS.SHA, "SHA-256", "SHA256_ms"), (DS.BLAKE, "BLAKE2b-256", "BLAKE2b256_ms"))):
        s_ = rd[key]
        jit = [(((k * 37) % 11) - 5) / 60 for k in range(len(w))]
        a_.scatter([x + 1 for x in jit], w[kol], s=12, color=DS.WARNA[alg], alpha=0.3, zorder=2)
        a_.errorbar(1, s_["mean"], yerr=s_["t_CI"] * s_["SE"], fmt="o", color="#222222", capsize=7, ms=7, lw=2, zorder=3)
        a_.set_xticks([1], [alg])
        a_.set_xlim(0.4, 1.6)
        a_.set_ylabel("Waktu hashing (ms)")
        a_.set_title(f"{alg}: rata-rata {s_['mean']:.3f} ms")
    fig.suptitle(f"Rata-rata dengan CI 95% (n = {len(w)} pasangan)")
    fig.text(0.5, -0.02, "Titik hitam = rata-rata; garis = CI 95% dua sisi (distribusi t); titik berwarna = data per pasangan. Sumbu y tiap panel berbeda.",
             ha="center", fontsize=8)
    DS.simpan_gambar(fig, folder / "06_rata2_ci95.png", timpa)
    # 08 perbandingan rata-rata + CI 95% pada SATU sumbu y (angka dari rd = hasil analisis yang sama dengan tabel)
    fig, ax = plt.subplots(figsize=(6.5, 5))
    for i, (alg, key, kol) in enumerate(((DS.SHA, "SHA-256", "SHA256_ms"), (DS.BLAKE, "BLAKE2b-256", "BLAKE2b256_ms"))):
        s_ = rd[key]
        ax.bar(i, s_["mean"], width=0.5, color=DS.WARNA[alg], alpha=0.85, zorder=2)
        ax.errorbar(i, s_["mean"], yerr=s_["t_CI"] * s_["SE"], fmt="none", ecolor="#111111", elinewidth=2, capsize=9, capthick=2, zorder=4)
        ax.text(i, s_["CI_atas"] + 1.0, f"{s_['mean']:.3f} ms\nCI 95% [{s_['CI_bawah']:.3f}; {s_['CI_atas']:.3f}]",
                ha="center", va="bottom", fontsize=9)
    ax.set_xticks([0, 1], [DS.SHA, DS.BLAKE])
    ax.set_xlim(-0.6, 1.6)
    ax.set_ylim(0, rd["BLAKE2b-256"]["CI_atas"] * 1.25)
    ax.set_ylabel("Rata-rata waktu hashing (ms)")
    ax.set_title(f"Perbandingan rata-rata waktu dengan CI 95% (n = {len(w)} pasangan)")
    fig.text(0.5, -0.02, "Batang = rata-rata; garis hitam = CI 95% dua sisi (distribusi t). Satu sumbu y yang sama untuk kedua algoritma.\n"
             "CI tiap algoritma tidak dipakai untuk menguji beda; uji hipotesis memakai selisih berpasangan D.", ha="center", va="top", fontsize=8)
    DS.simpan_gambar(fig, folder / "08_perbandingan_rata2_ci95.png", timpa)
    # 07 Q-Q plot D
    fig, ax = plt.subplots(figsize=(5.5, 4.5))
    (osm, osr), (sl, ic, _) = stats.probplot(w["D_ms"].astype(float), dist="norm")
    ax.scatter(osm, osr, s=20, color="#444444", zorder=3)
    ax.plot(osm, sl * np.asarray(osm) + ic, color="#CC0000", lw=1.2, label="garis acuan normal")
    ax.set_xlabel("Kuantil teoretis normal")
    ax.set_ylabel("Kuantil selisih D (ms)")
    ax.set_title(f"Q-Q plot selisih D (n = {len(w)})")
    ax.legend(frameon=False)
    DS.simpan_gambar(fig, folder / "07_qq_selisih_D.png", timpa)


def jalankan(args):
    cfg = DS.baca_konfigurasi()
    df, sha_csv, n = DS.muat_dan_validasi(cfg)
    ukuran_mb = int(cfg["ukuran_byte"]) / 1_000_000  # 1 MB = 1.000.000 byte (keputusan Gate A)
    w = DS.susun_berpasangan(df)
    keluar = [DS.AKAR / "hasil" / x for x in ("uji_inferensial.json", "ringkasan_workbook.csv", "perbandingan_n30_vs_sensitivitas.csv", "laporan_uji.txt")]
    keluar += [DS.AKAR / "hasil" / "grafik" / x for x in ("05_histogram_waktu_per_algoritma.png", "06_rata2_ci95.png", "07_qq_selisih_D.png", "08_perbandingan_rata2_ci95.png")]
    ada = [p.name for p in keluar if p.exists()]
    if ada and not args.timpa_hasil:
        raise DS.Berhenti("Hasil sudah ada dan tidak ditimpa: " + ", ".join(ada) + ". Pakai --timpa-hasil hanya bila memang ingin membuat ulang.")
    buang = list(args.sensitivitas_tanpa)
    if not set(buang) <= set(w["pair_id"]):
        raise DS.Berhenti(f"pair_id sensitivitas tidak ada di data: {buang}")
    cetak(f"Data utama divalidasi: {len(df)} baris, {n} pasangan. SHA-256 mentah.csv = {sha_csv}")
    cetak(f"scipy {scipy.__version__}, numpy {np.__version__}, pandas {pd.__version__}")
    r30 = analisis(w, ukuran_mb)
    cetak_analisis(r30, f"ANALISIS UTAMA: seluruh {n} pasangan (termasuk pasangan 4)")
    ws = w[~w["pair_id"].isin(buang)].reset_index(drop=True)
    rs = analisis(ws, ukuran_mb)
    cetak_analisis(rs, f"ANALISIS SENSITIVITAS (tambahan, disetujui kelompok): n = {len(ws)}, tanpa pasangan {buang}")
    cetak("\n[F] Perbandingan n = %d vs n = %d" % (r30["n"], rs["n"]))
    baris = [("D_bar (ms)", r30["t"]["D_bar"], rs["t"]["D_bar"]), ("s_D (ms)", r30["t"]["SD_D"], rs["t"]["SD_D"]),
             ("skewness D", r30["D"]["skewness"], rs["D"]["skewness"]), ("Shapiro-Wilk p (D)", r30["shapiro_p"], rs["shapiro_p"]),
             ("t hitung", r30["t"]["t_manual"], rs["t"]["t_manual"]), ("t kritis", r30["t"]["t_kritis"], rs["t"]["t_kritis"]),
             ("p-value satu arah", round(r30["t"]["p_manual"], 6), round(rs["t"]["p_manual"], 6)), ("d_z", r30["efek"]["d_z"], rs["efek"]["d_z"]),
             ("pengurangan waktu BLAKE2b-256 thd SHA-256 (%) [negatif = BLAKE2b lebih lama]", r30["efek"]["pengurangan_persen"], rs["efek"]["pengurangan_persen"]),
             ("mean SHA-256 (ms)", r30["SHA-256"]["mean"], rs["SHA-256"]["mean"]), ("mean BLAKE2b-256 (ms)", r30["BLAKE2b-256"]["mean"], rs["BLAKE2b-256"]["mean"]),
             ("SD BLAKE2b-256 (ms)", r30["BLAKE2b-256"]["SD"], rs["BLAKE2b-256"]["SD"])]
    cetak(f"{'ukuran':<70}{'n=%d' % r30['n']:>16}{'n=%d' % rs['n']:>16}")
    for nama, a, b in baris:
        cetak(f"{nama:<70}{(f'{a:.6g}'):>16}{(f'{b:.6g}'):>16}")
    cetak(f"{'keputusan':<70}{r30['keputusan']:>16}{rs['keputusan']:>16}")
    cetak("\nAnalisis utama memakai seluruh pasangan. Pasangan yang dikeluarkan pada analisis sensitivitas tetap ada di data mentah dan tetap valid.")
    cetak("Keputusan formal hanya dari analisis utama; sensitivitas menunjukkan apakah kesimpulan bergantung pada nilai ekstrem tersebut.")
    # tulis keluaran
    (DS.AKAR / "hasil").mkdir(parents=True, exist_ok=True)
    gambar(w, r30, DS.AKAR / "hasil" / "grafik", args.timpa_hasil)
    ring = pd.DataFrame({k: [r30["SHA-256"][k], r30["BLAKE2b-256"][k]] for k in
                         ("n", "mean", "median", "SD", "min", "Q1", "Q3", "maks", "skewness", "CI_bawah", "CI_atas")}, index=["SHA-256", "BLAKE2b-256"]).T
    ring.index.name = "statistik"
    ring.to_csv(keluar[1], float_format="%.6f", encoding="utf-8")
    pd.DataFrame(baris + [("keputusan", r30["keputusan"], rs["keputusan"])], columns=["ukuran", f"n={r30['n']}", f"n={rs['n']}"]).to_csv(keluar[2], index=False, encoding="utf-8")
    with open(keluar[0], "w", encoding="utf-8") as fh:
        json.dump({"sha256_mentah_csv": sha_csv, "versi": {"scipy": scipy.__version__, "numpy": np.__version__, "pandas": pd.__version__},
                   "utama_n%d" % r30["n"]: r30, "sensitivitas_n%d" % rs["n"]: rs, "dikeluarkan_pair_id": buang}, fh, indent=2, ensure_ascii=False, default=lambda o: None if o is None else float(o))
    cetak("\nHasil ditulis ke folder hasil\\ (uji_inferensial.json, ringkasan_workbook.csv, perbandingan_n30_vs_sensitivitas.csv, laporan_uji.txt) dan hasil\\grafik\\05..08_*.png")
    cetak("Data mentah, log, konfigurasi, dan hasil deskriptif tidak diubah.")
    keluar[3].write_text("\n".join(LAPORAN) + "\n", encoding="utf-8")
    return 0


def main():
    parser = argparse.ArgumentParser(description="Uji inferensial data utama (hanya membaca data mentah)")
    parser.add_argument("--sensitivitas-tanpa", type=int, nargs="+", default=[4], help="pair_id yang dikeluarkan pada analisis sensitivitas (default: 4)")
    parser.add_argument("--timpa-hasil", action="store_true", help="buat ulang hasil turunan yang sudah ada")
    parser.add_argument("--akar", help="khusus pengujian: folder proyek sementara")
    args = parser.parse_args()
    if args.akar:
        DS.AKAR = Path(args.akar).resolve()
    try:
        return jalankan(args)
    except DS.Berhenti as galat:
        print(f"BERHENTI: {galat}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
