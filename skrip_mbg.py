"""
Skrip baris perintah untuk menyusun jadwal menu MBG tanpa Streamlit.
Memakai model yang sama dengan app.py (GA) dan app_milp.py (MILP), sehingga hasilnya identik
dengan aplikasi untuk parameter dan seed yang sama.

Contoh (jalankan dari folder yang berisi .streamlit/secrets.toml):
    python skrip_mbg.py ga                         # GA, seed 42, berhenti setelah 499 detik
    python skrip_mbg.py ga --batas-waktu 0         # GA berhenti setelah --generasi (default 300)
    python skrip_mbg.py ga --seed 42,43,44         # GA, tiga jadwal alternatif
    python skrip_mbg.py milp                       # MILP, batas waktu 499 detik
    python skrip_mbg.py milp --time-limit 600 --kecil 120 --besar 250
    python skrip_mbg.py ga --help                  # semua parameter

Hasil: satu file Excel per jadwal di folder hasil_skrip/ (Ringkasan, Jadwal, Gizi Kecil,
Gizi Besar, Belanja per supplier, Pelanggaran aturan).
"""
import argparse
import os
import time

import pandas as pd

import model_mbg as mm


def baca_argumen():
    induk = argparse.ArgumentParser(add_help=False)
    p = induk.add_argument_group("Parameter optimasi (sama dengan sidebar aplikasi)")
    p.add_argument("--hari", type=int, default=6, choices=[4, 5, 6], help="Jumlah hari penyajian (default 6)")
    p.add_argument("--kecil", type=int, default=100, help="Jumlah porsi kecil (default 100)")
    p.add_argument("--besar", type=int, default=200, help="Jumlah porsi besar (default 200)")
    p.add_argument("--budget", type=float, default=None,
                   help=f"Budget seluruh hari (Rp). Default: hari x (kecil x {mm.HARGA_PORSI_KECIL} + besar x {mm.HARGA_PORSI_BESAR})")
    p.add_argument("--penalti-gizi", type=float, default=100000, help="Penalti per 1%% defisit gizi (Rp)")
    p.add_argument("--penalti-surplus", type=float, default=50000, help="Penalti per 1%% surplus gizi (Rp)")
    p.add_argument("--waste", type=float, default=10, help="Penalti sisa makanan (%% dari biaya makanan)")
    p.add_argument("--kerumitan-target", type=float, default=3.0, help="Target maks. rata-rata kerumitan harian")
    p.add_argument("--penalti-kerumitan", type=float, default=500, help="Penalti per 1 poin kelebihan kerumitan (Rp)")
    p.add_argument("--ayam-min", type=int, default=None, help="Min. hari ayam per minggu (default 60%% hari)")
    p.add_argument("--ayam-max", type=int, default=None, help="Maks. hari ayam per minggu (default 60%% hari + 1)")
    for g, v in mm.BATAS_KELOMPOK_DEFAULT.items():
        p.add_argument(f"--maks-{g}", type=int, default=v, help=f"Maks. hari {g} per minggu (default {v})")
    p.add_argument("--secrets", default=None, help="Path secrets.toml (default: .streamlit/secrets.toml)")
    p.add_argument("--output", default="hasil_skrip", help="Folder hasil (default hasil_skrip)")

    parser = argparse.ArgumentParser(description="Susun jadwal menu MBG dengan GA atau MILP.")
    sub = parser.add_subparsers(dest="metode", required=True)
    ga = sub.add_parser("ga", parents=[induk], help="Algoritma Genetika")
    ga.add_argument("--seed", default="42", help="Satu seed atau daftar dipisah koma, mis. 42,43,44 (default 42)")
    ga.add_argument("--batas-waktu", type=int, default=499,
                    help="GA berhenti setelah sekian detik (default 499). 0 = berhenti setelah --generasi")
    ga.add_argument("--generasi", type=int, default=300, help="Jumlah generasi bila --batas-waktu 0 (default 300)")
    ga.add_argument("--populasi", type=int, default=200, help="Ukuran populasi (default 200)")
    milp = sub.add_parser("milp", parents=[induk], help="Mixed Integer Linear Programming")
    milp.add_argument("--solver", default="highs", choices=["highs", "cbc"], help="Solver (default highs)")
    milp.add_argument("--time-limit", type=int, default=499, help="Batas waktu solver dalam detik (default 499)")
    return parser.parse_args()


def buat_cfg(a):
    a_min, a_max = mm.batas_ayam(a.hari)
    return mm.cfg_default(
        hari=a.hari, kecil=a.kecil, besar=a.besar, budget=a.budget,
        penalti_gizi=a.penalti_gizi, penalti_surplus=a.penalti_surplus, waste=a.waste,
        kerumitan_target=a.kerumitan_target, penalti_kerumitan=a.penalti_kerumitan,
        generasi=getattr(a, "generasi", 300), populasi=getattr(a, "populasi", 200),
        batas_kelompok={g: getattr(a, f"maks_{g}") for g in mm.BATAS_KELOMPOK_DEFAULT},
        batas_ayam=(a.ayam_min if a.ayam_min is not None else a_min,
                    a.ayam_max if a.ayam_max is not None else a_max))


def simpan_excel(path, M, kromosom, info):
    """info = baris tambahan untuk sheet Ringkasan (metode, seed/status, waktu, ...)."""
    tabel = mm.susun_tabel(M, kromosom)
    metrik = mm.metrik_jadwal(M, kromosom)
    rinci = mm.hitung_fitness(M, kromosom, rinci=True)
    ringkasan = {**info,
                 "Hari": M['cfg']['hari'], "Porsi kecil": M['cfg']['kecil'], "Porsi besar": M['cfg']['besar'],
                 "Budget (Rp)": M['cfg']['budget'],
                 "Fitness (Rp)": round(metrik['fitness']), "Biaya bahan (Rp)": round(metrik['biaya_bahan']),
                 "Biaya sisa makanan (Rp)": round(metrik['biaya_sisa_makanan']), "Biaya riil (Rp)": round(metrik['biaya_riil']),
                 "Rata-rata gizi (% target)": round(metrik['gizi_rata2_%_target'], 1),
                 "Nilai gizi di luar rentang": f"{metrik['gizi_di_luar_rentang']} dari {M['cfg']['hari'] * 5 * len(M['grup'])}",
                 "Sisa makanan historis (%)": round(metrik['sisa_makanan_rata2_%'], 1),
                 "Menu unik": metrik['menu_unik'], "Aturan wajib dilanggar": metrik['aturan_wajib_dilanggar']}
    belanja = tabel['belanja']
    rekap = (belanja.groupby(['Sumber', 'Nama Bahan'])
             .agg(**{"Kebutuhan (Kg)": ("Kebutuhan (Kg)", "sum"), "Harga per Kg": ("Harga per Kg", "first"),
                     "Total Biaya (Rp)": ("Total Biaya (Rp)", "sum")}).reset_index())
    with pd.ExcelWriter(path) as xl:
        pd.DataFrame({"Aspek": ringkasan.keys(), "Nilai": ringkasan.values()}).to_excel(xl, sheet_name="Ringkasan", index=False)
        tabel['utama'].to_excel(xl, sheet_name="Jadwal", index=False)
        for nama, df in tabel['detail'].items():
            df.to_excel(xl, sheet_name=f"Gizi {nama}", index=False)
        rekap.to_excel(xl, sheet_name="Belanja per Supplier", index=False)
        belanja.to_excel(xl, sheet_name="Belanja per Hari", index=False)
        mm.tabel_pelanggaran(rinci).to_excel(xl, sheet_name="Pelanggaran", index=False)
    return metrik


def cetak(judul, M, kromosom, metrik, path):
    print(f"\n=== {judul} ===")
    print(mm.susun_tabel(M, kromosom)['utama'].to_string(
        index=False, formatters={"Biaya Harian": lambda v: f"Rp {v:,.0f}"}))
    print(f"Fitness Rp {metrik['fitness']:,.0f} | Biaya riil Rp {metrik['biaya_riil']:,.0f} | "
          f"Gizi di luar rentang {metrik['gizi_di_luar_rentang']} | Menu unik {metrik['menu_unik']} | "
          f"Aturan wajib dilanggar {metrik['aturan_wajib_dilanggar']}")
    print(f"Disimpan: {os.path.abspath(path)}")


def main():
    a = baca_argumen()
    cfg = buat_cfg(a)
    print("Membaca data dari Google Sheets...")
    M = mm.siapkan_model(mm.load_data(mm.cari_secrets_toml(a.secrets)), cfg)
    for w in M.get('peringatan', []):
        print(f"Peringatan data: {w}")
    os.makedirs(a.output, exist_ok=True)
    stempel = time.strftime("%Y%m%d_%H%M%S")

    if a.metode == "ga":
        for seed in [int(s) for s in a.seed.split(",") if s.strip()]:
            batas = a.batas_waktu or None
            tercetak = [-1]

            def lapor(gen, progres, fitness, biaya):
                langkah = int(progres * 10)  # cetak tiap 10%
                if langkah > tercetak[0]:
                    tercetak[0] = langkah
                    print(f"  seed {seed}: {progres:.0%}, generasi {gen:,}, fitness terbaik Rp {fitness:,.0f}")
            h = mm.jalankan_ga(M, seed, callback=lapor, batas_waktu=batas)
            path = os.path.join(a.output, f"jadwal_ga_seed{seed}_{stempel}.xlsx")
            metrik = simpan_excel(path, M, h['kromosom'], {
                "Metode": "Algoritma Genetika", "Seed": seed, "Batas waktu (detik)": batas or "-", "Generasi": h['generasi'],
                "Populasi": cfg['populasi'], "Waktu (detik)": round(h['waktu'], 1)})
            cetak(f"GA seed {seed} ({h['waktu']:.1f} detik)", M, h['kromosom'], metrik, path)
    else:
        print(f"Solver {a.solver.upper()} berjalan (maks. {a.time_limit} detik)...")
        h = mm.jalankan_milp(M, time_limit=a.time_limit, solver=a.solver, log_path=None)
        path = os.path.join(a.output, f"jadwal_milp_{stempel}.xlsx")
        metrik = simpan_excel(path, M, h['kromosom'], {
            "Metode": f"MILP ({h['solver'].upper()})", "Status": h['status'],
            "Optimal terbukti": "Ya" if h['terbukti_optimal'] else "Tidak",
            "Batas bawah optimum (Rp)": round(h['batas_bawah']) if h['batas_bawah'] else "-", "Waktu (detik)": round(h['waktu'], 1),
            "Variabel / kendala": f"{h['n_variabel']:,} / {h['n_kendala']:,}"})
        cetak(f"MILP {h['solver'].upper()}: {h['status']} ({h['waktu']:.1f} detik)", M, h['kromosom'], metrik, path)


if __name__ == "__main__":
    main()
