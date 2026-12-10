import argparse
import hashlib
import json
import math
import os
import platform
import ssl
import sys
from datetime import datetime
from pathlib import Path

import benchmark as B  # modul pendamping di folder src; dipakai ulang agar aturan validasi CSV tidak ganda

BERKAS = Path(r"D:\UAS-STATISTIK\uji\PikabuuSTOP_Demo_version.rar")
UKURAN_DICATAT = 31906530
SHA256_GET_FILEHASH = "82FFDDFFA5AA94A88A9B2B048A07C1EE4AC3DA6299E20A902C32F369F8E4CE75".lower()
PASANGAN_PILOT = 15
MIN_PASANGAN_UTAMA = 30


def periksa(label, kondisi):
    print(f"[{'OK' if kondisi else 'GAGAL'}] {label}")
    return kondisi


def sha256_berkas(path):
    with open(path, "rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def periksa_konfigurasi_lama(konfig, perbarui):
    """Mengembalikan None bila boleh lanjut, atau teks pesan bila harus berhenti."""
    if not konfig.exists():
        return None
    try:
        teks = konfig.read_text(encoding="utf-8-sig")
    except (OSError, UnicodeDecodeError) as galat:
        return f"config\\berkas.json tidak dapat dibaca sebagai teks UTF-8 ({galat}). File TIDAK diubah."
    if teks.strip() == "":
        print("Catatan: config\\berkas.json masih kosong (placeholder), boleh dilanjutkan.\n")
        return None
    try:
        lama = json.loads(teks)
    except json.JSONDecodeError as galat:
        return (f"config\\berkas.json tidak kosong tetapi isinya bukan JSON yang valid ({galat}). "
                "File TIDAK diubah. Periksa atau pindahkan file itu secara manual.")
    if not isinstance(lama, dict):
        return "config\\berkas.json berisi JSON yang bukan objek. File TIDAK diubah."
    status = lama.get("status")
    if status == "terkunci":
        return "config\\berkas.json sudah berstatus 'terkunci' dan tidak boleh ditimpa."
    if status != "kandidat":
        return (f"config\\berkas.json memiliki status tidak dikenal ({status!r}); "
                "yang diterima hanya 'kandidat' atau 'terkunci'. File TIDAK diubah.")
    if not perbarui:
        return ("config\\berkas.json sudah berstatus 'kandidat' dan TIDAK ditimpa. "
                "Pakai --perbarui-kandidat hanya bila memang ingin menghitung ulang kandidat.")
    print("Catatan: config\\berkas.json lama berstatus 'kandidat' dan akan diperbarui (--perbarui-kandidat).\n")
    return None


def mode_kandidat(args):
    konfig = B.KONFIG
    pesan = periksa_konfigurasi_lama(konfig, args.perbarui_kandidat)
    if pesan:
        print(f"Berhenti: {pesan}")
        return 1
    if not BERKAS.is_file():
        print(f"Berkas tidak ditemukan: {BERKAS}")
        return 1
    ukuran = BERKAS.stat().st_size
    sha256_disk = sha256_berkas(BERKAS)
    data = BERKAS.read_bytes()
    sha256_ram = hashlib.sha256(data).hexdigest()
    blake2b_ram = hashlib.blake2b(data, digest_size=32).hexdigest()
    print(f"Berkas   : {BERKAS.name}")
    print(f"Ukuran   : {ukuran} byte ({ukuran / 1_000_000:.3f} MB desimal)")
    print(f"SHA-256  : {sha256_disk}")
    print(f"BLAKE2b-256: {blake2b_ram}")
    print()
    hasil = [
        periksa("Ukuran sama dengan yang dicatat sebelumnya", ukuran == UKURAN_DICATAT),
        periksa("Jumlah byte yang dibaca ke RAM sama dengan ukuran berkas", len(data) == ukuran),
        periksa("SHA-256 sama dengan hasil Get-FileHash", sha256_disk == SHA256_GET_FILEHASH),
        periksa("SHA-256 dari RAM sama dengan SHA-256 dari disk", sha256_ram == sha256_disk),
        periksa("Digest BLAKE2b panjangnya 32 byte (64 karakter heksadesimal)", len(blake2b_ram) == 64),
    ]
    if not all(hasil):
        print("\nADA PEMERIKSAAN YANG GAGAL. config\\berkas.json TIDAK ditulis.")
        return 1
    isi = {
        "status": "kandidat",
        "nama_berkas": BERKAS.name,
        "jenis_berkas": "RAR (arsip terkompresi; dibaca sebagai byte utuh, tidak diekstrak)",
        "lokasi": str(BERKAS),
        "ukuran_byte": ukuran,
        "ukuran_MB_desimal": round(ukuran / 1_000_000, 6),
        "sha256_berkas": sha256_disk,
        "digest_acuan_sha256": sha256_ram,
        "digest_acuan_blake2b_256": blake2b_ram,
        "blake2b_digest_size_byte": 32,
        "dibuat_pada": datetime.now().astimezone().isoformat(timespec="seconds"),
        "python": platform.python_version(),
        "openssl": ssl.OPENSSL_VERSION,
        "catatan": "Kandidat. Belum final sampai lolos pilot dan disetujui pada Gate B.",
    }
    konfig.parent.mkdir(parents=True, exist_ok=True)
    konfig.write_text(json.dumps(isi, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"\nSEMUA PEMERIKSAAN OK. Tersimpan: {konfig}")
    return 0


# ---------------------------------------------------------------- mode --kunci

class Pemeriksa:
    def __init__(self):
        self.hasil = []

    def cek(self, label, ok, detail=""):
        ok = bool(ok)
        print(f"[{'OK' if ok else 'GAGAL'}] {label}" + (f"\n        -> {detail}" if detail and not ok else ""))
        self.hasil.append({"pemeriksaan": label, "lolos": ok, "keterangan": "" if ok else detail})
        return ok

    @property
    def semua_lolos(self):
        return all(h["lolos"] for h in self.hasil)


def muat_manifest(path):
    daftar = []
    for baris in path.read_text(encoding="utf-8-sig").splitlines():
        if not baris.strip() or baris.startswith("#"):
            continue
        bagian = baris.split("  ", 2)
        if len(bagian) != 3:
            raise B.Berhenti(f"Baris manifest tidak dikenal: {baris!r}")
        daftar.append((bagian[0].lower(), bagian[1], int(bagian[2])))
    return daftar


def periksa_csv_pilot(p, cfg, log, csv_path):
    """Validasi isi pilot.csv terhadap log pilot yang dirujuk. Hanya membaca, tidak mengubah apa pun."""
    sid = log["session_id"]
    try:
        B.periksa_ujung_berkas(csv_path)
        rows = B.baca_csv(csv_path)
    except B.Berhenti as galat:
        p.cek("pilot.csv dapat dibaca (header, baris lengkap, diakhiri baris baru)", False, str(galat))
        return
    p.cek("pilot.csv dapat dibaca (header, baris lengkap, diakhiri baris baru)", True)
    p.cek(f"Jumlah baris data = {2 * PASANGAN_PILOT}", len(rows) == 2 * PASANGAN_PILOT, f"ada {len(rows)} baris")
    p.cek("Semua baris memakai session_id yang sama dengan log pilot",
          rows and all(r["session_id"] == sid for r in rows), f"log: {sid}")
    p.cek("Semua baris berlabel mode PILOT dan seed sama dengan log",
          rows and all(r["mode"] == "PILOT" and r["seed"] == str(log["seed"]) for r in rows))
    try:
        gangguan = B.baca_gangguan(B.FOLDER_DATA["pilot"] / "gangguan.csv")
        info = B.analisis_percobaan(rows, gangguan)
    except B.Berhenti as galat:
        p.cek("Struktur percobaan dapat dianalisis", False, str(galat))
        return
    p.cek(f"Tepat {PASANGAN_PILOT} percobaan (tanpa percobaan ulang atau percobaan ekstra)",
          len(info) == PASANGAN_PILOT, f"ada {len(info)} percobaan")
    p.cek(f"nomor pasangan tepat 1..{PASANGAN_PILOT}, masing-masing satu kali",
          sorted(d["pair_id"] for d in info.values()) == list(range(1, PASANGAN_PILOT + 1)))
    p.cek("Setiap pasangan punya tepat satu SHA-256 dan satu BLAKE2b-256 (tidak ada pasangan tidak lengkap/orphan)",
          info and all(d["lengkap"] for d in info.values()))
    p.cek("Tidak ada percobaan pilot yang dianotasi di gangguan.csv",
          not any(((d["pair_id"], no) in gangguan) for no, d in info.items()))
    p.cek("Seluruh percobaan valid", info and all(d["valid"] for d in info.values()))
    baris_ok = True
    for r in rows:
        try:
            ms = float(r["time_ms"])
            baris_ok &= (r["valid"] == "True" and r["digest_match"] == "True" and math.isfinite(ms) and ms > 0
                         and int(r["file_size_bytes"]) == int(cfg["ukuran_byte"]) and r["invalid_reason"] == ""
                         and r["order_in_pair"] in ("1", "2"))
        except (ValueError, KeyError):
            baris_ok = False
    p.cek("Semua baris: valid=True, digest cocok, waktu > 0, ukuran berkas sama dengan konfigurasi", rows and baris_ok)
    urutan_ok = all(sorted(r["order_in_pair"] for r in d["baris"]) == ["1", "2"] for d in info.values())
    p.cek("Urutan dalam pasangan (1 dan 2) lengkap di setiap pasangan", info and urutan_ok)


def periksa_manifest(p):
    path = B.PROYEK / "docs" / "manifest_sebelum_revisi.txt"
    if not path.is_file():
        p.cek("Manifest docs\\manifest_sebelum_revisi.txt tersedia", False, "file tidak ditemukan")
        return None
    try:
        entri = muat_manifest(path)
    except (B.Berhenti, ValueError) as galat:
        p.cek("Manifest dapat dibaca", False, str(galat))
        return None
    beda, dicek = [], []
    for hash_lama, rel, ukuran in entri:
        if rel.replace("/", "\\").startswith("src\\"):
            continue  # skrip memang direvisi; versi lama ada di src\arsip
        rel_os = rel.replace("\\", os.sep).replace("/", os.sep)
        lokasi = Path(rel_os) if Path(rel_os).is_absolute() else B.PROYEK / rel_os
        if not lokasi.is_file():
            beda.append(f"{rel} (tidak ditemukan)")
            continue
        dicek.append(rel)
        if sha256_berkas(lokasi) != hash_lama:
            beda.append(f"{rel} (hash berbeda)")
    p.cek(f"Semua berkas config, data, logs, dan RAR di manifest masih sama ({len(dicek)} berkas dicek)",
          not beda and bool(dicek), "; ".join(beda))
    return hashlib.sha256(path.read_bytes()).hexdigest()


def mode_kunci(args):
    p = Pemeriksa()
    konfig = B.KONFIG
    if args.seed is None:
        print("Berhenti: --seed wajib untuk --kunci (rencana: 507).")
        return 1
    if not konfig.is_file():
        print(f"Berhenti: {konfig} tidak ditemukan.")
        return 1
    teks_lama = konfig.read_bytes()
    try:
        cfg = json.loads(teks_lama.decode("utf-8-sig"))
    except (ValueError, UnicodeDecodeError) as galat:
        print(f"Berhenti: config\\berkas.json bukan JSON valid ({galat}). File TIDAK diubah.")
        return 1
    if not isinstance(cfg, dict):
        print("Berhenti: config\\berkas.json bukan objek JSON. File TIDAK diubah.")
        return 1
    print("=== PEMERIKSAAN SEBELUM PENGUNCIAN ===")
    if not p.cek("Status konfigurasi saat ini 'kandidat'", cfg.get("status") == "kandidat",
                 f"status sekarang: {cfg.get('status')!r}; yang sudah 'terkunci' tidak boleh dikunci ulang"):
        print("\nTIDAK DIKUNCI. config\\berkas.json tidak diubah.")
        return 1
    wajib = ("nama_berkas", "lokasi", "ukuran_byte", "sha256_berkas", "digest_acuan_sha256",
             "digest_acuan_blake2b_256", "blake2b_digest_size_byte")
    if not p.cek("Konfigurasi memuat semua field wajib", all(k in cfg for k in wajib)):
        print("\nTIDAK DIKUNCI. config\\berkas.json tidak diubah.")
        return 1

    # --- berkas uji
    lokasi = Path(cfg["lokasi"])
    ada = p.cek("Berkas uji ada", lokasi.is_file(), str(lokasi))
    if ada:
        ukuran = lokasi.stat().st_size
        p.cek("Ukuran berkas sama dengan konfigurasi", ukuran == int(cfg["ukuran_byte"]), f"{ukuran} vs {cfg['ukuran_byte']}")
        sha_disk = sha256_berkas(lokasi)
        data = lokasi.read_bytes()
        p.cek("SHA-256 dari disk sama dengan konfigurasi", sha_disk == str(cfg["sha256_berkas"]).lower())
        p.cek("Jumlah byte yang dibaca ke RAM sama dengan ukuran berkas", len(data) == ukuran)
        p.cek("SHA-256 dari RAM sama dengan digest acuan", hashlib.sha256(data).hexdigest() == str(cfg["digest_acuan_sha256"]).lower())
        p.cek("BLAKE2b-256 (digest_size=32) dari RAM sama dengan digest acuan",
              hashlib.blake2b(data, digest_size=32).hexdigest() == str(cfg["digest_acuan_blake2b_256"]).lower())
        if not args.akar:
            p.cek("Ukuran dan SHA-256 sama dengan catatan independen (Get-FileHash Tahap 2)",
                  ukuran == UKURAN_DICATAT and sha_disk == SHA256_GET_FILEHASH)

    # --- log pilot
    kandidat_log = []
    for f in sorted(B.FOLDER_LOG.glob("sesi_pilot_*.json")):
        try:
            d = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(d, dict) and d.get("status") == "PASS" and d.get("mode") == "PILOT":
            if args.sesi_pilot is None or d.get("session_id") == args.sesi_pilot:
                kandidat_log.append((f, d))
    if not p.cek("Ada tepat satu log pilot berstatus PASS", len(kandidat_log) == 1,
                 f"ditemukan {len(kandidat_log)}; bila lebih dari satu, tentukan dengan --sesi-pilot <session_id>"):
        print("\nTIDAK DIKUNCI. config\\berkas.json tidak diubah.")
        return 1
    log_path, log = kandidat_log[0]
    p.cek("Log pilot: SHA-256 berkas sama dengan konfigurasi",
          str(log.get("berkas", {}).get("sha256", "")).lower() == str(cfg["sha256_berkas"]).lower())
    p.cek("Log pilot: integritas awal dan akhir OK",
          str(log.get("integritas_awal", "")).startswith("OK") and str(log.get("integritas_akhir", "")).startswith("OK"))
    p.cek(f"Log pilot: target {PASANGAN_PILOT} pasangan, audit lolos semua, tidak ada percobaan tidak valid",
          log.get("pasangan_target") == PASANGAN_PILOT and log.get("tidak_valid_di_csv") == 0
          and bool(log.get("audit")) and all(x[1] for x in log["audit"]))
    p.cek("Log pilot: session_id pada nama file sama dengan isi log", f"_{log.get('session_id')}" in log_path.name)

    periksa_csv_pilot(p, cfg, log, B.FOLDER_DATA["pilot"] / "pilot.csv")
    sha_manifest = periksa_manifest(p)

    # --- parameter eksperimen utama
    seed_pilot = B.seed_pilot_tercatat()
    p.cek("Seed utama berbeda dari semua seed pilot yang tercatat", args.seed not in seed_pilot,
          f"seed pilot tercatat: {sorted(seed_pilot)}")
    p.cek(f"Jumlah pasangan utama minimal {MIN_PASANGAN_UTAMA}", args.pasangan >= MIN_PASANGAN_UTAMA)

    print()
    if not p.semua_lolos:
        print("TIDAK DIKUNCI. Ada pemeriksaan yang gagal. config\\berkas.json tidak diubah.")
        return 1
    if args.periksa_saja:
        print("SEMUA PEMERIKSAAN LOLOS (mode --periksa-saja: tidak ada yang diubah, tidak ada yang ditulis).")
        return 0
    print(f"Semua pemeriksaan lolos. Akan mengunci: {cfg['nama_berkas']}, seed utama {args.seed}, {args.pasangan} pasangan.")
    if input("Ketik KUNCI (huruf besar) untuk mengunci, atau apa saja untuk batal: ").strip() != "KUNCI":
        print("Dibatalkan. config\\berkas.json tidak diubah.")
        return 1

    # --- penulisan aman
    stempel = datetime.now().strftime("%Y%m%d-%H%M%S")
    cadangan = konfig.with_name(f"berkas_kandidat_{stempel}.json")
    sha_csv = sha256_berkas(B.FOLDER_DATA["pilot"] / "pilot.csv")
    baru = dict(cfg)
    baru.update({
        "status": "terkunci",
        "dikunci_pada": datetime.now().astimezone().isoformat(timespec="seconds"),
        "seed_utama": args.seed,
        "jumlah_pasangan_utama": args.pasangan,
        "rujukan_pilot": {
            "session_id": log["session_id"], "seed": log["seed"], "jumlah_pasangan": PASANGAN_PILOT,
            "log": log_path.name, "sha256_log": sha256_berkas(log_path),
            "csv": "pilot.csv", "sha256_csv": sha_csv,
        },
        "sha256_skrip_benchmark": hashlib.sha256(Path(B.__file__).read_bytes()).hexdigest(),
        "sha256_skrip_kunci": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        "sha256_manifest": sha_manifest,
        "cadangan_konfigurasi_kandidat": cadangan.name,
        "catatan_penguncian": "Dikunci setelah pilot PASS dan persetujuan kelompok (Gate B).",
    })
    try:
        with open(cadangan, "xb") as f:  # 'x': gagal bila sudah ada, tidak pernah menimpa
            f.write(teks_lama)
    except FileExistsError:
        print(f"Berhenti: {cadangan.name} sudah ada. Tidak menimpa. config\\berkas.json tidak diubah.")
        return 1
    if cadangan.read_bytes() != teks_lama:
        print("Berhenti: cadangan tidak identik dengan konfigurasi lama. config\\berkas.json tidak diubah.")
        return 1
    sementara = konfig.with_name("berkas.json.tmp")
    sementara.write_text(json.dumps(baru, indent=2, ensure_ascii=False), encoding="utf-8")
    cek_balik = json.loads(sementara.read_text(encoding="utf-8"))
    if cek_balik.get("status") != "terkunci" or any(cek_balik.get(k) != v for k, v in cfg.items() if k != "status"):
        sementara.unlink()
        print("Berhenti: verifikasi isi konfigurasi baru gagal. config\\berkas.json tidak diubah.")
        return 1
    os.replace(sementara, konfig)
    log_kunci = B.FOLDER_LOG / f"kunci_{stempel}.json"
    try:
        with open(log_kunci, "x", encoding="utf-8") as f:
            json.dump({"waktu": baru["dikunci_pada"], "seed_utama": args.seed, "pasangan": args.pasangan,
                       "pemeriksaan": p.hasil}, f, indent=2, ensure_ascii=False)
    except OSError as galat:
        print(f"PERINGATAN: log penguncian tidak tertulis ({galat}); konfigurasi sudah terkunci.")
    print(f"\nTERKUNCI. config\\berkas.json sekarang berstatus 'terkunci'.")
    print(f"Cadangan kandidat: {cadangan}")
    print(f"Log penguncian   : {log_kunci}")
    return 0


def main():
    parser = argparse.ArgumentParser(description="Kandidat berkas uji, dan penguncian setelah pilot")
    parser.add_argument("--kunci", action="store_true", help="kunci berkas kandidat setelah semua pemeriksaan lolos")
    parser.add_argument("--periksa-saja", action="store_true", help="dengan --kunci: hanya periksa, tidak menulis apa pun")
    parser.add_argument("--seed", type=int, help="seed eksperimen utama (dengan --kunci)")
    parser.add_argument("--pasangan", type=int, default=MIN_PASANGAN_UTAMA, help="jumlah pasangan utama (default 30)")
    parser.add_argument("--sesi-pilot", help="session_id pilot bila ada lebih dari satu log PASS")
    parser.add_argument("--perbarui-kandidat", action="store_true", help="izinkan menghitung ulang kandidat yang sudah ada")
    parser.add_argument("--akar", help="khusus pengujian: folder proyek sementara (bukan data asli)")
    args = parser.parse_args()
    if args.akar:
        B.atur_akar(args.akar)
    if args.kunci:
        try:
            return mode_kunci(args)
        except B.Berhenti as galat:
            print(f"Berhenti: {galat}")
            return 1
        except KeyboardInterrupt:
            print("\nDibatalkan (Ctrl+C). config\\berkas.json tidak diubah.")
            return 130
    if args.periksa_saja:
        print("--periksa-saja hanya berlaku bersama --kunci.")
        return 1
    return mode_kandidat(args)


if __name__ == "__main__":
    sys.exit(main())