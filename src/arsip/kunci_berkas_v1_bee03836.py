import hashlib
import json
import platform
import ssl
import sys
from datetime import datetime
from pathlib import Path

BERKAS = Path(r"D:\UAS-STATISTIK\uji\PikabuuSTOP_Demo_version.rar")
UKURAN_DICATAT = 31906530
SHA256_GET_FILEHASH = "82FFDDFFA5AA94A88A9B2B048A07C1EE4AC3DA6299E20A902C32F369F8E4CE75".lower()
KONFIG = Path(__file__).resolve().parent.parent / "config" / "berkas.json"


def periksa(label, kondisi):
    print(f"[{'OK' if kondisi else 'GAGAL'}] {label}")
    return kondisi


def periksa_konfigurasi_lama():
    """Mengembalikan None bila boleh lanjut, atau teks pesan bila harus berhenti."""
    if not KONFIG.exists():
        return None

    try:
        teks = KONFIG.read_text(encoding="utf-8-sig")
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

    print("Catatan: config\\berkas.json lama berstatus 'kandidat' dan akan diperbarui.\n")
    return None


def main():
    pesan = periksa_konfigurasi_lama()
    if pesan:
        print(f"Berhenti: {pesan}")
        return 1

    if not BERKAS.is_file():
        print(f"Berkas tidak ditemukan: {BERKAS}")
        return 1

    ukuran = BERKAS.stat().st_size

    with open(BERKAS, "rb") as f:
        sha256_disk = hashlib.file_digest(f, "sha256").hexdigest()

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
    KONFIG.parent.mkdir(parents=True, exist_ok=True)
    KONFIG.write_text(json.dumps(isi, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"\nSEMUA PEMERIKSAAN OK. Tersimpan: {KONFIG}")
    return 0


if __name__ == "__main__":
    sys.exit(main())