import argparse
import csv
import hashlib
import json
import math
import os
import platform
import random
import shutil
import ssl
import statistics
import sys
import tempfile
import time
from datetime import datetime
from pathlib import Path

PROYEK = Path(__file__).resolve().parent.parent
KONFIG = PROYEK / "config" / "berkas.json"
FOLDER_LOG = PROYEK / "logs"
FOLDER_DATA = {
    "uji-kode": PROYEK / "data" / "uji_kode",
    "pilot": PROYEK / "data" / "pilot",
    "utama": PROYEK / "data" / "mentah",
}
NAMA_CSV = {"pilot": "pilot.csv", "utama": "mentah.csv"}
LABEL_MODE = {"uji-kode": "UJI-KODE", "pilot": "PILOT", "utama": "UTAMA"}
PASANGAN_DEFAULT = {"uji-kode": 3, "pilot": 15, "utama": 30}
WARMUP = 5
ALGORITMA = ("SHA-256", "BLAKE2b-256")
BATAS_TIDAK_VALID = 3

KOLOM = [
    "pair_id", "trial_no", "algorithm", "order_in_pair", "time_ms", "throughput_MBps",
    "digest_match", "valid", "invalid_reason", "file_size_bytes", "timestamp",
    "mode", "seed", "session_id",
]
KOLOM_GANGGUAN = ["pair_id", "trial_no", "alasan", "bukti", "dicatat_pada", "sumber"]


class Berhenti(Exception):
    pass


def hash_sha256(data):
    return hashlib.sha256(data).digest()


def hash_blake2b(data):
    return hashlib.blake2b(data, digest_size=32).digest()


FUNGSI = {"SHA-256": hash_sha256, "BLAKE2b-256": hash_blake2b}


def waktu_sekarang():
    return datetime.now().astimezone().isoformat(timespec="milliseconds")


def ukur(nama, data):
    try:
        t0 = time.perf_counter_ns()
        digest = FUNGSI[nama](data)
        t1 = time.perf_counter_ns()
    except Exception as galat:
        return None, None, f"error program: {galat!r}"
    return (t1 - t0) / 1_000_000, digest, None


def tanya_yn(teks):
    while True:
        jawab = input(f"{teks} (y/n): ").strip().lower()
        if jawab in ("y", "ya"):
            return True
        if jawab in ("n", "t", "tidak"):
            return False
        print("Jawab dengan y atau n.")


def tanya_teks(teks, wajib=True):
    while True:
        jawab = input(f"{teks}: ").strip()
        if jawab or not wajib:
            return jawab
        print("Tidak boleh kosong. Tulis 'tidak tahu' bila memang belum diketahui.")


def isi_checklist(mode):
    if mode == "uji-kode":
        return {"dilewati": "mode uji-kode"}
    print("\n=== CHECKLIST OPERATOR ===")
    j = {}
    j["charger_terhubung"] = tanya_yn("Charger terhubung ke laptop?")
    j["aplikasi_tidak_perlu_sudah_ditutup"] = tanya_yn(
        "Aplikasi pengguna yang tidak diperlukan (browser, chat, game, cloud sync, unduhan) sudah ditutup?")
    j["battery_saver_mati"] = tanya_yn("Battery Saver dalam keadaan MATI?")
    j["mode_daya_windows"] = tanya_teks("Power mode Windows yang aktif (Pengaturan > Sistem > Daya & baterai)")
    j["mode_kinerja_lenovo"] = tanya_teks("Mode kinerja Lenovo (tulis 'tidak ada' bila tidak ada)")
    j["aplikasi_tetap_terbuka"] = tanya_teks("Aplikasi yang tetap terbuka (misalnya: VS Code)")
    j["catatan_operator"] = tanya_teks("Catatan lain (boleh kosong)", wajib=False)
    belum = [k for k in ("charger_terhubung", "aplikasi_tidak_perlu_sudah_ditutup", "battery_saver_mati")
             if not j[k]]
    if belum:
        raise Berhenti("Syarat lingkungan belum terpenuhi: " + ", ".join(belum) +
                       ". Perbaiki kondisi laptop, lalu jalankan ulang.")
    return j


def muat_konfigurasi(mode):
    if not KONFIG.is_file():
        raise Berhenti(f"Konfigurasi tidak ditemukan: {KONFIG}. Jalankan kunci_berkas.py dulu.")
    try:
        cfg = json.loads(KONFIG.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as galat:
        raise Berhenti(f"config\\berkas.json tidak dapat dibaca atau bukan JSON valid: {galat}")
    status = cfg.get("status")
    if mode == "utama" and status != "terkunci":
        raise Berhenti(f"Mode utama hanya boleh berjalan bila status berkas 'terkunci' (sekarang: {status!r}).")
    if mode == "pilot" and status not in ("kandidat", "terkunci"):
        raise Berhenti(f"Status berkas tidak dikenal: {status!r}.")
    try:
        berkas = {
            "nama": cfg["nama_berkas"],
            "lokasi": Path(cfg["lokasi"]),
            "ukuran": int(cfg["ukuran_byte"]),
            "sha256": cfg["sha256_berkas"].lower(),
            "ref": {
                "SHA-256": bytes.fromhex(cfg["digest_acuan_sha256"]),
                "BLAKE2b-256": bytes.fromhex(cfg["digest_acuan_blake2b_256"]),
            },
            "status": status,
        }
        ukuran_digest = int(cfg["blake2b_digest_size_byte"])
    except (KeyError, ValueError, TypeError, AttributeError) as galat:
        raise Berhenti(f"Isi config\\berkas.json tidak lengkap atau salah format: {galat!r}")
    if ukuran_digest != 32 or len(berkas["ref"]["BLAKE2b-256"]) != 32:
        raise Berhenti("Digest acuan BLAKE2b harus 32 byte.")
    if berkas["ref"]["SHA-256"].hex() != berkas["sha256"]:
        raise Berhenti("digest_acuan_sha256 tidak sama dengan sha256_berkas di konfigurasi.")
    return berkas


def buat_berkas_uji_kode(folder):
    lokasi = Path(folder) / "uji_kode.bin"
    data = os.urandom(2_000_000)
    lokasi.write_bytes(data)
    return {
        "nama": "uji_kode.bin (acak, sementara)",
        "lokasi": lokasi,
        "ukuran": len(data),
        "sha256": hashlib.sha256(data).hexdigest(),
        "ref": {"SHA-256": hash_sha256(data), "BLAKE2b-256": hash_blake2b(data)},
        "status": "sementara",
    }


def integritas_awal(berkas):
    lokasi = berkas["lokasi"]
    if not lokasi.is_file():
        raise Berhenti(f"Berkas uji tidak ditemukan: {lokasi}")
    if lokasi.stat().st_size != berkas["ukuran"]:
        raise Berhenti("Ukuran berkas berbeda dari konfigurasi. Berkas berubah; pengukuran tidak dimulai.")
    data = lokasi.read_bytes()
    if len(data) != berkas["ukuran"]:
        raise Berhenti("Jumlah byte yang terbaca ke RAM berbeda dari ukuran berkas.")
    if hashlib.sha256(data).hexdigest() != berkas["sha256"]:
        raise Berhenti("SHA-256 berkas berbeda dari konfigurasi. Berkas berubah; pengukuran tidak dimulai.")
    if hashlib.blake2b(data, digest_size=32).digest() != berkas["ref"]["BLAKE2b-256"]:
        raise Berhenti("BLAKE2b-256 berkas berbeda dari digest acuan. Pengukuran tidak dimulai.")
    return data


def integritas_akhir(berkas):
    lokasi = berkas["lokasi"]
    try:
        if not lokasi.is_file():
            return False, "berkas tidak ditemukan setelah sesi"
        if lokasi.stat().st_size != berkas["ukuran"]:
            return False, "ukuran berkas setelah sesi berbeda"
        with open(lokasi, "rb") as f:
            sha = hashlib.file_digest(f, "sha256").hexdigest()
        if sha != berkas["sha256"]:
            return False, "SHA-256 berkas setelah sesi berbeda dari konfigurasi"
    except OSError as galat:
        return False, f"berkas tidak dapat dibaca setelah sesi: {galat}"
    return True, "ukuran dan SHA-256 sama dengan konfigurasi"


def tulis_baris(path, baris):
    path.parent.mkdir(parents=True, exist_ok=True)
    baru = (not path.exists()) or path.stat().st_size == 0
    with open(path, "a", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        if baru:
            w.writerow(KOLOM)
        w.writerows(baris)
        f.flush()
        os.fsync(f.fileno())


def baca_csv(path):
    if not path.exists() or path.stat().st_size == 0:
        return []
    with open(path, newline="", encoding="utf-8-sig") as f:
        pembaca = csv.DictReader(f)
        if pembaca.fieldnames != KOLOM:
            raise Berhenti(f"Header {path.name} tidak sesuai format. File TIDAK diubah.")
        return list(pembaca)


def baca_gangguan(path):
    if not path.exists() or path.stat().st_size == 0:
        return set()
    with open(path, newline="", encoding="utf-8-sig") as f:
        pembaca = csv.DictReader(f)
        if not {"pair_id", "trial_no", "alasan"} <= set(pembaca.fieldnames or []):
            raise Berhenti(f"{path.name} harus punya kolom pair_id, trial_no, alasan.")
        hasil = set()
        for baris in pembaca:
            try:
                hasil.add((int(baris["pair_id"]), int(baris["trial_no"])))
            except (ValueError, TypeError):
                raise Berhenti(f"Ada baris tidak valid di {path.name}: {baris}")
        return hasil


def tambah_gangguan(path, daftar, alasan, bukti):
    ada = path.exists() and path.stat().st_size > 0
    if ada:
        with open(path, newline="", encoding="utf-8-sig") as f:
            if csv.DictReader(f).fieldnames != KOLOM_GANGGUAN:
                raise Berhenti(f"Header {path.name} berbeda dari format program; anotasi tidak ditulis.")
    with open(path, "a", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        if not ada:
            w.writerow(KOLOM_GANGGUAN)
        for pair_id, trial_no in daftar:
            w.writerow([pair_id, trial_no, alasan, bukti, waktu_sekarang(), "program"])
        f.flush()
        os.fsync(f.fileno())


def analisis_percobaan(rows, gangguan):
    kelompok = {}
    try:
        for r in rows:
            kelompok.setdefault(int(r["trial_no"]), []).append(r)
        info = {}
        for no, rs in kelompok.items():
            pair_ids = {int(r["pair_id"]) for r in rs}
            lengkap = (len(rs) == 2 and sorted(r["algorithm"] for r in rs) == sorted(ALGORITMA)
                       and len(pair_ids) == 1)
            semua_valid = all(r["valid"] == "True" for r in rs)
            dianotasi = any((p, no) in gangguan for p in pair_ids)
            info[no] = {"pair_id": min(pair_ids), "lengkap": lengkap,
                        "valid": lengkap and semua_valid and not dianotasi, "baris": rs}
    except (ValueError, TypeError, KeyError) as galat:
        raise Berhenti(f"Isi CSV rusak (angka tidak terbaca): {galat!r}")
    return info


def slot_valid(info):
    hasil = {}
    for no, d in info.items():
        if d["valid"]:
            hasil.setdefault(d["pair_id"], []).append(no)
    return hasil


def satu_percobaan(data, berkas, rng, pair_id, trial_no, ctx):
    urutan = list(ALGORITMA)
    rng.shuffle(urutan)
    hasil = []
    for posisi, nama in enumerate(urutan, start=1):
        ms, digest, galat = ukur(nama, data)
        cocok = digest is not None and digest == berkas["ref"][nama]
        if galat:
            alasan = galat
        elif not (math.isfinite(ms) and ms > 0):
            alasan = f"waktu tidak sah: {ms}"
        elif not cocok:
            alasan = "digest tidak cocok dengan digest acuan"
        else:
            alasan = None
        hasil.append({"alg": nama, "posisi": posisi, "ms": ms, "cocok": cocok,
                      "alasan": alasan, "stempel": waktu_sekarang()})
    valid = all(h["alasan"] is None for h in hasil)
    baris = []
    for i, h in enumerate(hasil):
        if valid:
            alasan_baris = ""
        elif h["alasan"]:
            alasan_baris = h["alasan"]
        else:
            lain = hasil[1 - i]
            alasan_baris = f"pasangan tidak valid karena {lain['alg']}: {lain['alasan']}"
        ms_ok = h["ms"] is not None and math.isfinite(h["ms"]) and h["ms"] > 0
        baris.append([
            pair_id, trial_no, h["alg"], h["posisi"],
            f"{h['ms']:.6f}" if ms_ok else "",
            f"{(berkas['ukuran'] / 1_000_000) / (h['ms'] / 1000):.4f}" if ms_ok else "",
            h["cocok"], valid, alasan_baris, berkas["ukuran"], h["stempel"],
            ctx["label"], ctx["seed"], ctx["session_id"],
        ])
    tulis_baris(ctx["csv"], baris)
    return valid, hasil


def audit(csv_path, gangguan_path, berkas, n_target, label):
    rows = baca_csv(csv_path)
    gangguan = baca_gangguan(gangguan_path)
    info = analisis_percobaan(rows, gangguan)
    sv = slot_valid(info)
    valid_rows = [r for d in info.values() if d["valid"] for r in d["baris"]]
    hasil = []
    hasil.append(("Semua baris berlabel mode " + label,
                  all(r["mode"] == label for r in rows)))
    hasil.append(("Tidak ada pasangan yang dihitung dua kali (maks. 1 percobaan valid per nomor pasangan)",
                  all(len(v) == 1 for v in sv.values())))
    hasil.append(("Semua baris pada pasangan valid: digest cocok dan waktu > 0",
                  all(r["digest_match"] == "True" and r["time_ms"] != "" and float(r["time_ms"]) > 0
                      for r in valid_rows)))
    hasil.append(("Ukuran berkas di semua baris valid sama dengan konfigurasi",
                  all(int(r["file_size_bytes"]) == berkas["ukuran"] for r in valid_rows)))
    ada = sum(1 for p in range(1, n_target + 1) if p in sv)
    hasil.append((f"Pasangan valid: {ada} dari {n_target} (target)", ada == n_target))
    n_valid_rows = sum(1 for d in info.values() if d["valid"] and 1 <= d["pair_id"] <= n_target) * 2
    hasil.append((f"Jumlah pengukuran valid: {n_valid_rows} dari {2 * n_target}", n_valid_rows == 2 * n_target))
    tdk_lengkap = sum(1 for d in info.values() if not d["lengkap"])
    tdk_valid = sum(1 for d in info.values() if not d["valid"])
    return hasil, info, sv, tdk_lengkap, tdk_valid


def cetak_ringkasan(info, sv, n_target):
    print("\n--- Ringkasan teknis (BUKAN hasil penelitian; tanpa uji hipotesis) ---")
    print("pair_id | percobaan | urutan                     | SHA-256 (ms) | BLAKE2b-256 (ms)")
    nilai = {a: [] for a in ALGORITMA}
    for p in range(1, n_target + 1):
        if p not in sv:
            continue
        d = info[sv[p][0]]
        waktu = {r["algorithm"]: float(r["time_ms"]) for r in d["baris"]}
        urut = [r["algorithm"] for r in sorted(d["baris"], key=lambda r: int(r["order_in_pair"]))]
        for a in ALGORITMA:
            nilai[a].append(waktu[a])
        print(f"{p:7} | {sv[p][0]:9} | {' -> '.join(urut):26} | {waktu['SHA-256']:12.3f} | {waktu['BLAKE2b-256']:.3f}")
    print()
    for a in ALGORITMA:
        v = nilai[a]
        if len(v) >= 2:
            m, s = statistics.mean(v), statistics.stdev(v)
            print(f"{a:12}: n={len(v)}  mean={m:.3f} ms  SD={s:.3f} ms  CV={s / m * 100:.2f}%  "
                  f"min={min(v):.3f}  maks={max(v):.3f}")


def seed_pilot_tercatat():
    hasil = set()
    for f in FOLDER_LOG.glob("sesi_pilot_*.json"):
        try:
            hasil.add(json.loads(f.read_text(encoding="utf-8"))["seed"])
        except (OSError, ValueError, KeyError):
            pass
    return hasil


def jalankan(args):
    mode = args.mode
    label = LABEL_MODE[mode]
    n_target = args.pasangan or PASANGAN_DEFAULT[mode]
    seed = args.seed if args.seed is not None else (1 if mode == "uji-kode" else None)
    sesi = {
        "session_id": datetime.now().strftime("%Y%m%d-%H%M%S"),
        "mode": label, "seed": seed, "pasangan_target": n_target,
        "mulai": waktu_sekarang(), "status": "BELUM SELESAI", "catatan_status": [],
        "argumen": sys.argv[1:],
        "python": platform.python_version(), "openssl": ssl.OPENSSL_VERSION,
        "platform": platform.platform(), "prosesor_menurut_python": platform.processor(),
        "skrip_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
    }
    folder_sementara = None
    try:
        if seed is None:
            raise Berhenti("Argumen --seed wajib untuk mode pilot dan utama.")
        if mode == "utama" and n_target < 30:
            raise Berhenti("Eksperimen utama minimal 30 pasangan valid.")
        if mode == "utama" and seed in seed_pilot_tercatat():
            raise Berhenti("Seed eksperimen utama harus berbeda dari seed pilot.")

        if mode == "uji-kode":
            folder_sementara = tempfile.mkdtemp(prefix="uji_kode_")
            berkas = buat_berkas_uji_kode(folder_sementara)
        else:
            berkas = muat_konfigurasi(mode)
        sesi["berkas"] = {"nama": berkas["nama"], "ukuran_byte": berkas["ukuran"],
                          "sha256": berkas["sha256"], "status_konfigurasi": berkas["status"]}

        if mode == "uji-kode":
            csv_path = FOLDER_DATA[mode] / f"uji_kode_{sesi['session_id']}.csv"
        else:
            csv_path = FOLDER_DATA[mode] / NAMA_CSV[mode]
        gangguan_path = FOLDER_DATA[mode] / "gangguan.csv"
        sesi["csv"] = str(csv_path)
        info = analisis_percobaan(baca_csv(csv_path), baca_gangguan(gangguan_path))
        sv = slot_valid(info)
        kosong = [p for p in range(1, n_target + 1) if p not in sv]
        if not kosong:
            raise Berhenti(f"Semua {n_target} nomor pasangan sudah punya percobaan valid di {csv_path.name}. "
                           "Tidak ada pengukuran baru.")
        tidak_valid_awal = sum(1 for d in info.values() if not d["valid"])
        batas = BATAS_TIDAK_VALID
        if tidak_valid_awal > BATAS_TIDAK_VALID:
            print(f"\nPERHATIAN: sudah ada {tidak_valid_awal} percobaan tidak valid di {csv_path.name}.")
            print("Gate A: hentikan dan periksa penyebabnya sebelum lanjut.")
            sesi["evaluasi_penyebab"] = tanya_teks("Tuliskan penyebab dan tindakan perbaikannya")
            if input("Ketik LANJUT bila penyebab sudah diperiksa: ").strip() != "LANJUT":
                raise Berhenti("Tidak dilanjutkan.")
            batas = tidak_valid_awal + BATAS_TIDAK_VALID

        print(f"\nMode {label} | seed {seed} | target {n_target} pasangan | "
              f"nomor pasangan yang perlu diisi: {len(kosong)}")
        sesi["checklist"] = isi_checklist(mode)
        data = integritas_awal(berkas)
        sesi["integritas_awal"] = "OK: ukuran, SHA-256, dan BLAKE2b-256 sama dengan konfigurasi"
        print("Integritas awal berkas: OK")

        trial_awal = max(info) + 1 if info else 1
        rng = random.Random(f"{seed}-{trial_awal}")
        sesi["rng_seed_efektif"] = f"{seed}-{trial_awal}"
        ctx = {"label": label, "seed": seed, "session_id": sesi["session_id"], "csv": csv_path}
        sesi["percobaan_sesi"] = []
        tidak_valid_sesi = 0

        print("\nJANGAN gunakan laptop sampai selesai. Mulai warm-up...")
        sesi["warmup_ms"] = {a: [] for a in ALGORITMA}
        try:
            for _ in range(WARMUP):
                urutan = list(ALGORITMA)
                rng.shuffle(urutan)
                for nama in urutan:
                    ms, digest, galat = ukur(nama, data)
                    if galat or digest != berkas["ref"][nama]:
                        raise Berhenti(f"Warm-up gagal untuk {nama}: {galat or 'digest tidak cocok'}")
                    sesi["warmup_ms"][nama].append(round(ms, 6))
            print(f"Warm-up selesai ({WARMUP} kali per algoritma, tidak dicatat di CSV).\n")

            trial_no = trial_awal
            for pair_id in kosong:
                while True:
                    valid, hasil = satu_percobaan(data, berkas, rng, pair_id, trial_no, ctx)
                    sesi["percobaan_sesi"].append([pair_id, trial_no])
                    ringkas = " | ".join(f"{h['alg']} {h['ms']:.3f} ms" if h["ms"] is not None
                                         else f"{h['alg']} (gagal)" for h in hasil)
                    print(f"Pasangan {pair_id:>2}/{n_target} percobaan {trial_no:>3}: {ringkas} -> "
                          f"{'valid' if valid else 'TIDAK VALID'}")
                    trial_no += 1
                    if valid:
                        break
                    tidak_valid_sesi += 1
                    for h in hasil:
                        if h["alasan"]:
                            print(f"    alasan: {h['alg']}: {h['alasan']}")
                    if tidak_valid_awal + tidak_valid_sesi > batas:
                        raise Berhenti("Percobaan tidak valid melebihi 3. Berhenti untuk memeriksa penyebabnya "
                                       "(Gate A 9.3 poin 6).")
        except KeyboardInterrupt:
            sesi["catatan_status"].append("Dihentikan operator (Ctrl+C); percobaan yang belum lengkap tidak dicatat")
        except Berhenti as galat:
            sesi["catatan_status"].append(str(galat))
            print(f"\nBERHENTI: {galat}")

        ok_akhir, detail = integritas_akhir(berkas)
        sesi["integritas_akhir"] = ("OK: " if ok_akhir else "GAGAL: ") + detail
        print(f"\nIntegritas akhir berkas: {'OK' if ok_akhir else 'GAGAL'} ({detail})")
        if not ok_akhir:
            sesi["catatan_status"].append("Integritas akhir berkas gagal; seluruh percobaan sesi ini dinyatakan tidak layak")
            try:
                tambah_gangguan(gangguan_path, sesi["percobaan_sesi"], "berkas berubah (integritas akhir sesi gagal)",
                                f"sesi {sesi['session_id']}: {detail}")
                print("Seluruh percobaan sesi ini dicatat tidak layak di gangguan.csv.")
            except Berhenti as galat:
                sesi["catatan_status"].append(f"Anotasi gangguan gagal ditulis: {galat}")
                print(f"PERINGATAN: {galat}")

        print("\n=== AUDIT OTOMATIS ===")
        hasil_audit, info2, sv2, tdk_lengkap, tdk_valid = audit(csv_path, gangguan_path, berkas, n_target, label)
        for teks, ok in hasil_audit:
            print(f"[{'OK' if ok else 'GAGAL'}] {teks}")
        print(f"Info: percobaan tidak valid di CSV = {tdk_valid} (tidak lengkap: {tdk_lengkap})")
        sesi["audit"] = [[t, ok] for t, ok in hasil_audit]
        sesi["tidak_valid_di_csv"] = tdk_valid
        if mode != "utama":
            cetak_ringkasan(info2, sv2, n_target)

        lolos = ok_akhir and all(ok for _, ok in hasil_audit) and not sesi["catatan_status"]
        sesi["status"] = "PASS" if lolos else "GAGAL / TIDAK LAYAK / BELUM LENGKAP"
    except Berhenti as galat:
        sesi["status"] = "BERHENTI SEBELUM PENGUKURAN"
        sesi["catatan_status"].append(str(galat))
        print(f"\nBERHENTI: {galat}")
    except EOFError:
        sesi["status"] = "BERHENTI SEBELUM PENGUKURAN"
        sesi["catatan_status"].append("Input terminal tidak tersedia")
        print("\nBERHENTI: input terminal tidak tersedia. Jalankan dari terminal interaktif.")
    finally:
        sesi["selesai"] = waktu_sekarang()
        if folder_sementara:
            shutil.rmtree(folder_sementara, ignore_errors=True)
        FOLDER_LOG.mkdir(parents=True, exist_ok=True)
        log_path = FOLDER_LOG / f"sesi_{mode.replace('-', '_')}_{sesi['session_id']}.json"
        urut = 2
        while log_path.exists():
            log_path = FOLDER_LOG / f"sesi_{mode.replace('-', '_')}_{sesi['session_id']}_{urut}.json"
            urut += 1
        log_path.write_text(json.dumps(sesi, indent=2, ensure_ascii=False), encoding="utf-8")
        print(f"\nStatus sesi: {sesi['status']}")
        print(f"Log sesi: {log_path}")
    return 0 if sesi["status"] == "PASS" else 1


def main():
    parser = argparse.ArgumentParser(description="Benchmark SHA-256 vs BLAKE2b-256 (desain berpasangan)")
    parser.add_argument("--mode", required=True, choices=list(LABEL_MODE))
    parser.add_argument("--seed", type=int, help="wajib untuk pilot dan utama")
    parser.add_argument("--pasangan", type=int, help="jumlah nomor pasangan (default: uji-kode 3, pilot 15, utama 30)")
    return jalankan(parser.parse_args())


if __name__ == "__main__":
    sys.exit(main())