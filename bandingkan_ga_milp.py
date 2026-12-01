"""
Perbandingan Algoritma Genetika (GA) vs Mixed Integer Linear Programming (MILP)
pada model menu MBG yang SAMA (model_mbg.py, dipakai juga oleh app.py dan app_milp.py).

- GA: seed 1..N, hasil identik dengan app.py untuk seed yang sama.
- MILP: fungsi tujuan = fitness GA; solver membuktikan optimalitas (atau memberi batas bawah).

Contoh (jalankan dari folder yang berisi .streamlit/secrets.toml):
    python bandingkan_ga_milp.py
    python bandingkan_ga_milp.py --seeds 10 --generasi 300 --time-limit 900
    python bandingkan_ga_milp.py --secrets "C:/path/.streamlit/secrets.toml"

Hasil disimpan di folder hasil_perbandingan/ (CSV + grafik PNG).
"""
import argparse
import os
import time
from concurrent.futures import ProcessPoolExecutor

import pandas as pd

import model_mbg as mm

_M = None


def _init_worker(M):
    global _M
    _M = M


def _ga_worker(seed):
    return mm.jalankan_ga(_M, seed)


def baris_hasil(M, kromosom, metode, seed, status, waktu, acuan, batas_bawah):
    """acuan = (fitness, biaya_riil) jadwal MILP terbaik; gap Type-A pada fitness, Type-B pada biaya riil."""
    d = mm.metrik_jadwal(M, kromosom)
    return dict(metode=metode, seed=seed, status=status, waktu_dtk=round(waktu, 2), **d,
                **{"gap_A_%": (d['fitness'] / acuan[0] - 1) * 100,
                   "gap_B_%": (d['biaya_riil'] / acuan[1] - 1) * 100,
                   "gap_A_batas_bawah_%": (d['fitness'] / batas_bawah - 1) * 100 if batas_bawah else float('nan')})


def keragaman_antar_jadwal(daftar_kromosom):
    """Rata-rata proporsi posisi (hari x kategori) yang berbeda antar pasangan jadwal, dan jumlah jadwal unik."""
    n = len(daftar_kromosom)
    beda = [sum(a != b for a, b in zip(daftar_kromosom[i], daftar_kromosom[j])) / len(daftar_kromosom[i])
            for i in range(n) for j in range(i + 1, n)]
    return (sum(beda) / len(beda) * 100 if beda else 0.0), len({tuple(k) for k in daftar_kromosom})


def tabel_jadwal_csv(M, kromosom):
    t = mm.susun_tabel(M, kromosom)
    df = t['utama'].copy()
    for nama, det in t['detail'].items():
        for _, mult, tgt, n in M['grup']:
            if n != nama:
                continue
            for kol, k in [("Kcal", 'kcal'), ("Karbo (g)", 'karbo'), ("Protein (g)", 'protein'),
                           ("Lemak (g)", 'lemak'), ("Serat (g)", 'serat')]:
                df[f"{k} {nama} (% target)"] = (det[kol] / tgt[k] * 100).round(0)
    return df


LABEL_GRAFIK = {
    "id": dict(opt="MILP = optimum (terbukti)", terbaik="MILP (solusi terbaik)", lb="batas bawah optimum",
               seed="GA, {n} seed", y1="Gap Type-A terhadap solusi MILP (%)", t1="Kualitas solusi akhir GA",
               band="Rentang min–maks antar seed", med="Median GA", x2="Generasi",
               y2="Selisih dari solusi MILP (%, skala log)", t2="Konvergensi GA menuju solusi MILP", sep="."),
    "en": dict(opt="MILP = proven optimum", terbaik="MILP (best solution)", lb="optimum lower bound",
               seed="GA, {n} seeds", y1="Type-A gap to MILP solution (%)", t1="(a) Final GA solution quality",
               band="Min–max range across seeds", med="GA median", x2="Generation",
               y2="Gap to MILP solution (%, log scale)", t2="(b) GA convergence toward the MILP solution", sep=","),
}


def buat_grafik(path, df_ga, milp_obj, riwayat, lb_pct=None, bahasa="id"):
    L = LABEL_GRAFIK[bahasa]
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import numpy as np

    # Palet referensi (light): seri 1 biru untuk GA; tinta utama untuk garis acuan MILP
    GA, INK, INK2, GRID, SURF = "#2a78d6", "#0b0b0b", "#52514e", "#e4e3df", "#fcfcfb"
    plt.rcParams.update({"font.size": 10, "axes.edgecolor": INK2, "axes.labelcolor": INK2,
                         "xtick.color": INK2, "ytick.color": INK2, "axes.titlecolor": INK,
                         "figure.facecolor": SURF, "axes.facecolor": SURF})
    fig, (a1, a2) = plt.subplots(1, 2, figsize=(12, 4.6), gridspec_kw={"width_ratios": [1, 1.4]})

    # Panel 1: gap tiap seed GA terhadap solusi MILP
    gap = df_ga['gap_A_%'].values
    jitter = np.random.default_rng(0).uniform(-0.12, 0.12, len(gap))
    a1.axhline(0, color=INK, lw=1.5, ls="--")
    label_milp = L["opt"] if lb_pct is not None and lb_pct > -1e-6 else L["terbaik"]
    a1.annotate(label_milp, (1.05, 0), xytext=(0, 4), textcoords="offset points",
                va="bottom", ha="right", color=INK, fontsize=9)
    if lb_pct is not None and lb_pct < -1e-6:
        a1.axhline(lb_pct, color=INK2, lw=1, ls=":")
        a1.annotate(L["lb"], (1.05, lb_pct), xytext=(0, -4), textcoords="offset points",
                    va="top", ha="right", color=INK2, fontsize=9)
    a1.scatter(jitter, gap, s=42, color=GA, edgecolor=SURF, linewidth=1.5, zorder=3)
    a1.hlines(np.median(gap), -0.25, 0.25, color=INK2, lw=2, zorder=4)
    a1.text(0.27, np.median(gap), f"median {np.median(gap):.2f}%", va="center", color=INK2, fontsize=9)
    a1.set_xlim(-0.5, 1.1); a1.set_xticks([])
    a1.set_xlabel(L["seed"].format(n=len(gap)))
    a1.set_ylabel(L["y1"])
    a1.set_title(L["t1"], loc="left", fontweight="bold")
    a1.grid(axis="y", color=GRID, lw=0.8); a1.set_axisbelow(True)
    for s in ("top", "right", "bottom"):
        a1.spines[s].set_visible(False)

    # Panel 2: konvergensi (median & rentang min-max antar seed)
    R = np.clip((np.array(riwayat) / milp_obj - 1) * 100, 0.01, None)  # skala log: 0% tampil sebagai 0,01%
    g = np.arange(1, R.shape[1] + 1)
    a2.fill_between(g, R.min(0), R.max(0), color=GA, alpha=0.18, lw=0, label=L["band"])
    a2.plot(g, np.median(R, 0), color=GA, lw=2, label=L["med"])
    a2.set_yscale("log")
    tik = [t for t in (0.1, 0.2, 0.5, 1, 2, 5, 10, 20, 50, 100, 200, 500, 1000, 2000, 5000, 10000, 20000, 50000)
           if R.min() / 1.5 <= t <= R.max() * 1.5]
    a2.set_yticks(tik)
    a2.set_yticklabels([f"{t:,g}%".replace(",", L["sep"]) for t in tik])
    a2.minorticks_off()
    a2.set_xlabel(L["x2"]); a2.set_ylabel(L["y2"])
    a2.set_title(L["t2"], loc="left", fontweight="bold")
    a2.grid(color=GRID, lw=0.8, which="major"); a2.set_axisbelow(True)
    for s in ("top", "right"):
        a2.spines[s].set_visible(False)
    a2.legend(frameon=False, loc="upper right", labelcolor=INK2)

    fig.tight_layout()
    fig.savefig(path, dpi=200)
    plt.close(fig)


def main():
    d = mm.cfg_default()
    ap = argparse.ArgumentParser(description="Bandingkan GA dan MILP pada model menu MBG yang sama.")
    ap.add_argument("--seeds", type=int, default=30, help="Jumlah run GA, seed 1..N (default 30)")
    ap.add_argument("--hari", type=int, default=d['hari'], choices=[4, 5, 6])
    ap.add_argument("--kecil", type=int, default=d['kecil'])
    ap.add_argument("--besar", type=int, default=d['besar'])
    ap.add_argument("--budget", type=float, default=None, help="Default sama dengan aplikasi")
    ap.add_argument("--penalti-gizi", type=float, default=d['penalti_gizi'])
    ap.add_argument("--penalti-surplus", type=float, default=d['penalti_surplus'])
    ap.add_argument("--waste", type=float, default=d['waste'], help="Penalti sisa makanan, %% dari biaya")
    ap.add_argument("--kerumitan-target", type=float, default=d['kerumitan_target'])
    ap.add_argument("--penalti-kerumitan", type=float, default=d['penalti_kerumitan'])
    ap.add_argument("--generasi", type=int, default=d['generasi'])
    ap.add_argument("--populasi", type=int, default=d['populasi'])
    ap.add_argument("--workers", type=int, default=max(1, (os.cpu_count() or 2) - 1))
    ap.add_argument("--time-limit", type=int, default=600, help="Batas waktu MILP (detik)")
    ap.add_argument("--milp-cepat", default="10,30,60",
                    help="Batas waktu MILP tambahan (detik, dipisah koma) untuk perbandingan kecepatan; kosongkan untuk melewati")
    ap.add_argument("--solver", choices=["highs", "cbc"], default="highs",
                    help="highs (butuh: pip install highspy) umumnya jauh lebih cepat dari cbc")
    ap.add_argument("--secrets", default=None, help="Path ke secrets.toml")
    ap.add_argument("--out", default=os.path.join(os.path.dirname(os.path.abspath(__file__)), "hasil_perbandingan"))
    a = ap.parse_args()

    cfg = mm.cfg_default(hari=a.hari, kecil=a.kecil, besar=a.besar, budget=a.budget, penalti_gizi=a.penalti_gizi,
                         penalti_surplus=a.penalti_surplus, waste=a.waste, kerumitan_target=a.kerumitan_target,
                         penalti_kerumitan=a.penalti_kerumitan, generasi=a.generasi, populasi=a.populasi)
    os.makedirs(a.out, exist_ok=True)

    print("Memuat data dari Google Sheets...")
    M = mm.siapkan_model(mm.load_data(mm.cari_secrets_toml(a.secrets)), cfg)
    for p in M['peringatan']:
        print("  catatan data:", p)
    print(f"Parameter: {cfg}")

    print(f"\n[MILP] Menyelesaikan dengan {a.solver.upper()} (batas waktu {a.time_limit} dtk)...", flush=True)
    milp = mm.jalankan_milp(M, a.time_limit, a.solver, os.path.join(a.out, "milp_solver.log"))
    opt = mm.hitung_fitness(M, milp['kromosom'])[0]
    lb = milp['batas_bawah']
    print(f"[MILP] {milp['status']} | objektif={milp['objektif']:,.0f} | fitness jadwal={opt:,.0f} | "
          f"batas bawah={lb:,.0f} | {milp['waktu']:.1f} dtk | {milp['n_variabel']:,} variabel, "
          f"{milp['n_kendala']:,} kendala" if lb is not None else
          f"[MILP] {milp['status']} | objektif={milp['objektif']:,.0f} | {milp['waktu']:.1f} dtk")
    if abs(opt - milp['objektif']) > 1e-6 * max(1, abs(opt)) + 1:
        print("PERINGATAN: objektif MILP tidak sama dengan fitness GA untuk jadwal yang sama. "
              "Periksa kesetaraan model sebelum memakai hasil ini.")
    acuan = (opt, mm.metrik_jadwal(M, milp['kromosom'])['biaya_riil'])

    milp_cepat = []
    for tl in [int(v) for v in a.milp_cepat.split(",") if v.strip()]:
        print(f"[MILP] batas waktu {tl} dtk...", flush=True)
        milp_cepat.append((tl, mm.jalankan_milp(M, tl, a.solver, os.path.join(a.out, f"milp_solver_{tl}s.log"))))
        print(f"       {milp_cepat[-1][1]['status']} | fitness {mm.hitung_fitness(M, milp_cepat[-1][1]['kromosom'])[0]:,.0f}")

    print(f"\n[GA] {a.seeds} run (seed 1..{a.seeds}), {a.generasi} generasi, populasi {a.populasi}, "
          f"{a.workers} proses paralel...", flush=True)
    t0 = time.perf_counter()
    hasil_ga = []
    with ProcessPoolExecutor(max_workers=a.workers, initializer=_init_worker, initargs=(M,)) as ex:
        for r in ex.map(_ga_worker, range(1, a.seeds + 1)):
            hasil_ga.append(r)
            print(f"  seed {r['seed']:>3}: fitness {r['fitness']:,.0f} (gap {(r['fitness'] / opt - 1) * 100:.2f}%) "
                  f"| {r['waktu']:.1f} dtk", flush=True)
    print(f"[GA] selesai dalam {time.perf_counter() - t0:.0f} dtk (waktu dinding)")

    # --- Tabel per run ---
    rows = [baris_hasil(M, milp['kromosom'], "MILP", "", milp['status'], milp['waktu'], acuan, lb)]
    rows += [baris_hasil(M, h['kromosom'], f"MILP {tl} dtk", "", h['status'], h['waktu'], acuan, lb)
             for tl, h in milp_cepat]
    rows += [baris_hasil(M, r['kromosom'], "GA", r['seed'], "", r['waktu'], acuan, lb) for r in hasil_ga]
    df = pd.DataFrame(rows)
    df.to_csv(os.path.join(a.out, "ringkasan_per_run.csv"), index=False)
    df_ga = df[df.metode == "GA"]

    # --- Statistik GA (dengan interval kepercayaan 95%, distribusi t) ---
    from scipy import stats as sps
    kolom = ['fitness', 'biaya_bahan', 'biaya_sisa_makanan', 'biaya_riil', 'gap_A_%', 'gap_B_%',
             'sisa_makanan_rata2_%', 'gizi_rata2_%_target', 'gizi_di_luar_rentang', 'menu_unik',
             'aturan_wajib_dilanggar', 'waktu_dtk']
    s = df_ga[kolom].agg(['mean', 'std', 'min', 'median', 'max']).T
    n = len(df_ga)
    tkrit = sps.t.ppf(0.975, n - 1) if n > 1 else float('nan')
    s['CI95_bawah'] = s['mean'] - tkrit * s['std'] / n ** 0.5
    s['CI95_atas'] = s['mean'] + tkrit * s['std'] / n ** 0.5
    for _, row in df[df.metode != "GA"].iterrows():
        s[row['metode']] = row[kolom].values
    s.to_csv(os.path.join(a.out, "statistik.csv"))

    beda_pct, n_unik = keragaman_antar_jadwal([r['kromosom'] for r in hasil_ga])
    g = df_ga['gap_A_%']
    tambahan = {
        "Status MILP": milp['status'],
        "Run GA menyamai/melampaui solusi MILP (gap <= 0)": f"{(g <= 1e-9).sum()}/{len(g)}",
        "Run GA dengan gap Type-A < 5%": f"{(g < 5).sum()}/{len(g)}",
        "Run GA tanpa pelanggaran aturan wajib (feasibility rate)": f"{(df_ga['aturan_wajib_dilanggar'] == 0).sum()}/{len(g)}",
        "Jadwal GA berbeda antar-seed": f"{n_unik}/{len(g)}",
        "Rata-rata posisi berbeda antar jadwal GA": f"{beda_pct:.1f}%",
    }

    # --- Tabel 2 paper: MILP vs rata-rata GA ---
    mr = df[df.metode == "MILP"].iloc[0]
    fmt_rp = lambda v: f"{v:,.0f}"
    tabel2 = pd.DataFrame([
        ["Penalized objective (IDR)", fmt_rp(mr.fitness),
         f"{fmt_rp(s.at['fitness', 'mean'])} ± {fmt_rp(s.at['fitness', 'std'])} (+{s.at['gap_A_%', 'mean']:.2f}%)"],
        ["Real operational cost: food + waste (IDR)", fmt_rp(mr.biaya_riil),
         f"{fmt_rp(s.at['biaya_riil', 'mean'])} ± {fmt_rp(s.at['biaya_riil', 'std'])} (+{s.at['gap_B_%', 'mean']:.2f}%)"],
        ["Food cost (IDR)", fmt_rp(mr.biaya_bahan), fmt_rp(s.at['biaya_bahan', 'mean'])],
        ["Mean nutrient attainment (% of target)", f"{mr['gizi_rata2_%_target']:.1f}", f"{s.at['gizi_rata2_%_target', 'mean']:.1f}"],
        ["Nutrient values outside 80-125% (of 60)", f"{mr.gizi_di_luar_rentang:.0f}", f"{s.at['gizi_di_luar_rentang', 'mean']:.2f}"],
        ["Average historical leftover of selected menus (%)", f"{mr['sisa_makanan_rata2_%']:.1f}", f"{s.at['sisa_makanan_rata2_%', 'mean']:.1f}"],
        ["Distinct menu items per schedule (of 30)", f"{mr.menu_unik:.0f}", f"{s.at['menu_unik', 'mean']:.1f}"],
        ["Feasibility rate (no mandatory-rule violation)", "1/1", tambahan["Run GA tanpa pelanggaran aturan wajib (feasibility rate)"]],
        ["Independent runs", "1", str(len(g))],
        ["Runtime per run (s)", f"{mr.waktu_dtk:.1f} ({milp['status']})", f"{s.at['waktu_dtk', 'mean']:.1f}"],
    ], columns=["Performance metric", "MILP (PuLP/HiGHS)", f"GA (mean ± sd, n={len(g)})"])
    tabel2.to_csv(os.path.join(a.out, "tabel2_paper.csv"), index=False, encoding="utf-8-sig")

    # --- Jadwal & konvergensi ---
    tabel_jadwal_csv(M, milp['kromosom']).to_csv(os.path.join(a.out, "jadwal_milp.csv"), index=False)
    terbaik = min(hasil_ga, key=lambda r: r['fitness'])
    tabel_jadwal_csv(M, terbaik['kromosom']).to_csv(
        os.path.join(a.out, f"jadwal_ga_terbaik_seed{terbaik['seed']}.csv"), index=False)
    pd.DataFrame({f"seed_{r['seed']}": r['riwayat'] for r in hasil_ga}).rename_axis("generasi").to_csv(
        os.path.join(a.out, "konvergensi_ga.csv"))
    for bahasa, nama in [("id", "grafik_perbandingan.png"), ("en", "fig3_ga_vs_milp_en.png")]:
        buat_grafik(os.path.join(a.out, nama), df_ga, opt, [r['riwayat'] for r in hasil_ga],
                    (lb / opt - 1) * 100 if lb else None, bahasa)

    pd.set_option('display.width', 200)
    pd.set_option('display.float_format', lambda v: f"{v:,.2f}")
    print("\n=========== RINGKASAN ===========")
    print(s.to_string())
    print("\n=========== TABEL 2 (paper) ===========")
    print(tabel2.to_string(index=False))
    for k, v in tambahan.items():
        print(f"{k}: {v}")
    print(f"\nFile hasil: {a.out}")


if __name__ == "__main__":
    main()
