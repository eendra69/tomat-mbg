"""
Model optimasi menu MBG yang dipakai bersama oleh:
  - app.py              (Streamlit, diselesaikan dengan Algoritma Genetika)
  - app_milp.py         (Streamlit, diselesaikan dengan MILP)
  - bandingkan_ga_milp.py (perbandingan kedua metode)

Satu model, dua metode: fungsi tujuan MILP = fitness GA, sehingga hasil keduanya
bisa dibandingkan secara adil. Ubah aturan di file ini saja.
"""
import random
import re
import sys
import time
from collections import Counter

import gspread
import pandas as pd
import pulp

SHEET_URL = "https://docs.google.com/spreadsheets/d/1RaGjYtKssJOH6tS1kDH3x4LXM-DNi4jNJn26RZi-5aM/"
# Baca nilai asli sel, bukan teks tampilan. Sheet ber-locale Indonesia menulis "4,8";
# get_all_records() biasa membuang koma itu sehingga terbaca 48.
RENDER = 'UNFORMATTED_VALUE'

HARI_FULL = ["Senin", "Selasa", "Rabu", "Kamis", "Jumat", "Sabtu"]
KATEGORI = ["Menu Pokok", "Protein Hewani", "Protein Nabati", "Sayur", "Buah"]
ZAT_GIZI = ['kcal', 'protein', 'karbo', 'lemak', 'serat']
MULT_KECIL = 0.66   # porsi kecil = 66% porsi besar
MULT_BESAR = 1.00
FRUIT_PORSI_GRAMS = 80
HARGA_BUAH_DEFAULT = 2000  # Rp per porsi bila harga buah tidak tersedia

GIZI_BATAS_BAWAH = 80    # % target; di bawahnya kena penalti defisit
GIZI_BATAS_ATAS = 125    # % target; di atasnya kena penalti surplus
GIZI_DENGAN_BATAS_ATAS = {'kcal', 'karbo', 'lemak'}  # kelebihan protein & serat tidak dipenalti
KARBO_MIN_GRAM = 40      # karbohidrat minimal per porsi (tiap jenis porsi)
METODE_MAKS_PER_HARI = 2  # metode masak yang sama per hari (kecuali "Tanpa Masak")
KATA_UMBI = {"ubi", "singkong", "talas", "kentang"}

# Kelompok bahan protein untuk aturan rotasi. Sumber utama: kolom 'kelompok_bahan' di menu_master.
# Bila kolom itu belum ada, kelompok ditentukan dari bahan protein terberat di resep.
KELOMPOK = ['ayam', 'sapi', 'ikan', 'telur', 'kedelai']
BAHAN_KE_KELOMPOK = {
    'Daging Ayam': 'ayam', 'Chicken Nugget': 'ayam',
    'Daging Sapi': 'sapi', 'Bakso Sapi': 'sapi',
    'Ikan Bandeng': 'ikan', 'Ikan Kembung': 'ikan', 'Ikan Lele': 'ikan', 'Ikan Mujair': 'ikan',
    'Ikan Nila': 'ikan', 'Ikan Pindang': 'ikan',
    'Telur Ayam': 'telur',
    'Tahu': 'kedelai', 'Tempe': 'kedelai',
}
BATAS_KELOMPOK_DEFAULT = {'telur': 2, 'ikan': 2, 'sapi': 1, 'kedelai': 4}  # maks. hari per minggu; ayam: lihat batas_ayam()

# Denda aturan wajib (Rp). Nilainya jauh di atas biaya menu agar pelanggaran hanya
# terjadi bila memang tidak ada jadwal lain yang memenuhi aturan.
DENDA_PER_UNIT = 50_000_000       # per kejadian / gram / kg pelanggaran aturan wajib biasa
DENDA_LEBIH_2X = 250_000_000      # per kemunculan ke-3 dst. menu yang sama dalam seminggu
DENDA_ATURAN_BERAT = 950_000_000  # umbi, telur, ayam, dan lewat budget
PENGALI_BUDGET = 10               # denda tambahan per rupiah di atas budget

# Nama aturan wajib, dipakai di laporan pelanggaran
ATURAN = {
    'ulang_besok': "Menu sama di hari berturut-turut",
    'lebih_2x': "Menu muncul lebih dari 2x seminggu",
    'umbi': "Menu pokok umbi lebih dari 1x",
    'kelompok_ayam': "Kelompok ayam di luar 60% hari",
    'kelompok_telur': "Kelompok telur melebihi batas mingguan",
    'kelompok_ikan': "Kelompok ikan melebihi batas mingguan",
    'kelompok_sapi': "Kelompok sapi melebihi batas mingguan",
    'kelompok_kedelai': "Kelompok kedelai melebihi batas mingguan",
    'metode': f"Metode masak sama lebih dari {METODE_MAKS_PER_HARI}x sehari",
    'pasangan_protein': "Pasangan protein hewani + nabati berulang",
    'karbo_min': f"Karbohidrat di bawah {KARBO_MIN_GRAM} g per porsi (gram)",
    'stok': "Kebutuhan bahan melebihi stok gudang (kg)",
    'budget': "Biaya melebihi budget",
}


HARGA_PORSI_KECIL = 7500   # Rp per porsi, dasar budget default
HARGA_PORSI_BESAR = 9500


def cfg_default(**ubah):
    cfg = dict(hari=6, kecil=100, besar=200, budget=None, penalti_gizi=100000.0, penalti_surplus=50000.0,
               waste=10.0, kerumitan_target=3.0, penalti_kerumitan=500.0, generasi=300, populasi=200,
               batas_kelompok=dict(BATAS_KELOMPOK_DEFAULT), batas_ayam=None)
    cfg.update(ubah)
    if cfg['budget'] is None:
        cfg['budget'] = budget_default(cfg['hari'], cfg['kecil'], cfg['besar'])
    return cfg


def budget_default(hari, kecil, besar):
    return int(hari * (kecil * HARGA_PORSI_KECIL + besar * HARGA_PORSI_BESAR))


# ==========================================
# DATA
# ==========================================
def load_data(credentials):
    """Baca semua sheet yang dibutuhkan. credentials = dict service account."""
    sh = gspread.service_account_from_dict(dict(credentials)).open_by_url(SHEET_URL)
    baca = lambda nama: pd.DataFrame(sh.worksheet(nama).get_all_records(value_render_option=RENDER))
    try:
        prices_fruits = baca('local_prices_fruits')
    except Exception:
        prices_fruits = pd.DataFrame()
    return dict(menu=baca('menu_master'), recipe=baca('recipe_details'), ingredients=baca('ingredients'),
                nutrition=baca('nutrition_rules'), leftover=baca('leftover_history'), prices=baca('local_prices'),
                inventory=baca('inventory_stock'), ingredients_fruits=baca('ingredients_fruits'),
                prices_fruits=prices_fruits)


def _harga_termurah(row):
    """Harga termurah dari tiga sumber, beserta nama sumbernya."""
    pilihan = [(row.get(k), nama) for k, nama in
               [('harga koperasi', 'koperasi'), ('harga pasar', 'pasar'), ('harga vendor lokal', 'vendor lokal')]]
    valid = [(h, s) for h, s in pilihan if pd.notna(h) and h > 0]
    return min(valid, key=lambda v: v[0]) if valid else (0, "tidak tersedia")


def siapkan_model(raw, cfg):
    """Pra-pemrosesan data menjadi parameter model (semua berupa dict biasa, aman untuk multiprocessing)."""
    peringatan = []
    df_menu, df_recipe = raw['menu'].copy(), raw['recipe'].copy()
    id_ke_nama = df_menu.set_index('id_menu')['nama_menu'].to_dict()

    # Bahan yang tercatat dobel di sheet: pakai baris pertama (bukan dijumlah)
    harga = {r['nama bahan']: _harga_termurah(r) for _, r in raw['prices'].drop_duplicates('nama bahan').iterrows()}
    kolom_gizi = {'kcal': 'kandungan kcal per 100g', 'protein': 'kandungan protein per 100 g',
                  'karbo': 'kandungan karbohidrat per 100g', 'lemak': 'kandungan lemak per 100g',
                  'serat': 'kandungan serat per 100g'}
    ing = raw['ingredients'].drop_duplicates('nama bahan').set_index('nama bahan')

    # Resep, biaya, dan gizi per menu (non-buah dari recipe_details + ingredients)
    resep, biaya, gizi, berat = {}, {}, {}, {}
    for id_menu, grup in df_recipe.groupby('id_menu', sort=False):
        nama = id_ke_nama.get(id_menu)
        if nama is None:
            continue
        rows, total_biaya, total_gizi = [], 0.0, dict.fromkeys(ZAT_GIZI, 0.0)
        for _, r in grup.iterrows():
            h, sumber = harga.get(r['nama_bahan'], (0, "tidak tersedia"))
            h = 0 if pd.isna(h) else h
            rows.append((r['nama_bahan'], float(r['berat_per_porsi']), float(h), sumber))
            total_biaya += r['berat_per_porsi'] / 1000 * h
            if r['nama_bahan'] in ing.index:
                for k, c in kolom_gizi.items():
                    v = ing.at[r['nama_bahan'], c]
                    total_gizi[k] += 0 if pd.isna(v) else r['berat_per_porsi'] / 100 * v
        resep[nama], biaya[nama], gizi[nama] = rows, total_biaya, total_gizi
        berat[nama] = sum(r[1] for r in rows)

    # Buah: gizi dari ingredients_fruits (porsi 80 g), harga dari local_prices_fruits bila ada
    fr = raw['ingredients_fruits'].drop_duplicates('nama bahan').set_index('nama bahan')
    pf = raw['prices_fruits']
    pf = pf.drop_duplicates('nama bahan').set_index('nama bahan') if not pf.empty else pf
    buah_tanpa_harga = []
    for nama in df_menu[df_menu['kategori'] == 'Buah']['nama_menu']:
        if nama in fr.index:
            gizi[nama] = {k: FRUIT_PORSI_GRAMS / 100 * (0 if pd.isna(fr.at[nama, c]) else fr.at[nama, c])
                          for k, c in kolom_gizi.items()}
        else:
            gizi[nama] = dict.fromkeys(ZAT_GIZI, 0.0)
            peringatan.append(f"Buah '{nama}' tidak ada di ingredients_fruits; gizinya dianggap 0.")
        h, sumber = _harga_termurah(pf.loc[nama]) if not pf.empty and nama in pf.index else (0, "")
        if h <= 0 and nama in harga:  # harga buah di sheet local_prices
            h, sumber = harga[nama]
        if h > 0:
            biaya[nama] = FRUIT_PORSI_GRAMS / 1000 * h
            harga_kg = h
        else:
            biaya[nama], sumber = HARGA_BUAH_DEFAULT, "harga default"
            harga_kg = HARGA_BUAH_DEFAULT / FRUIT_PORSI_GRAMS * 1000
            buah_tanpa_harga.append(nama)
        resep[nama] = [(nama, float(FRUIT_PORSI_GRAMS), float(harga_kg), sumber)]
        berat[nama] = float(FRUIT_PORSI_GRAMS)
    if buah_tanpa_harga:
        peringatan.append(f"{len(buah_tanpa_harga)} buah belum punya harga di local_prices; dianggap "
                          f"Rp {HARGA_BUAH_DEFAULT:,} per porsi: {', '.join(buah_tanpa_harga)}.")

    menu_list = list(df_menu['nama_menu'])
    for nama in menu_list:
        if nama not in biaya:
            biaya[nama], gizi[nama], resep[nama], berat[nama] = HARGA_BUAH_DEFAULT, dict.fromkeys(ZAT_GIZI, 0.0), [], 0.0
            peringatan.append(f"Menu '{nama}' tidak punya resep di recipe_details; biaya dianggap "
                              f"Rp {HARGA_BUAH_DEFAULT:,} per porsi dan gizinya 0.")

    lo = raw['leftover'].set_index('nama_menu')['persentase_leftover_Li'].to_dict()  # pecahan 0-1

    def target(jenis):
        r = raw['nutrition'][raw['nutrition']['jenis porsi'] == jenis].iloc[0]
        return {'kcal': r['kebutuhan kcal'], 'protein': r['kebutuhan protein'], 'karbo': r['kebutuhan karbohidrat'],
                'lemak': r['kebutuhan lemak'], 'serat': r.get('kebutuhan serat pangan', 10 if jenis == 'Kecil' else 15)}

    n_siswa = cfg['kecil'] + cfg['besar']
    grup = [(n / max(n_siswa, 1), mult, target(nama), nama) for n, mult, nama in
            [(cfg['kecil'], MULT_KECIL, 'Kecil'), (cfg['besar'], MULT_BESAR, 'Besar')] if n > 0]

    idx = df_menu.drop_duplicates('nama_menu', keep='last').set_index('nama_menu')
    kategori = idx['kategori'].to_dict()
    kata = {m: set(re.findall(r"[a-z]+", str(m).lower())) for m in idx.index}

    # Kelompok bahan protein (rotasi mingguan)
    kelompok = {m: '' for m in menu_list}
    if 'kelompok_bahan' in df_menu.columns:
        for m, k in df_menu.drop_duplicates('nama_menu', keep='last').set_index('nama_menu')['kelompok_bahan'].items():
            k = str(k).strip().lower() if pd.notna(k) else ''
            if k and k not in KELOMPOK:
                peringatan.append(f"Kelompok '{k}' untuk menu '{m}' tidak dikenal (pilihan: {', '.join(KELOMPOK)}); diabaikan.")
                k = ''
            kelompok[m] = k
    else:
        peringatan.append("Kolom 'kelompok_bahan' belum ada di menu_master; kelompok ditentukan otomatis "
                          "dari bahan protein terberat di resep.")
        for m in menu_list:
            if kategori.get(m) not in ("Protein Hewani", "Protein Nabati"):
                continue
            berat_kel = {}
            for bahan, gram, _, _ in resep[m]:
                if bahan in BAHAN_KE_KELOMPOK:
                    g = BAHAN_KE_KELOMPOK[bahan]
                    berat_kel[g] = berat_kel.get(g, 0) + gram
            if berat_kel:
                kelompok[m] = max(berat_kel, key=berat_kel.get)

    # Stok: batas pemakaian per bahan (kg/liter) = stok_saat_ini - buffer_stock (baris pertama bila dobel)
    inv = raw['inventory'].drop_duplicates('nama_bahan')
    batas_stok = {r['nama_bahan']: float(r['stok_saat_ini']) - float(r['buffer_stock']) for _, r in inv.iterrows()}
    pakai_stok = {m: {} for m in menu_list}  # kg per porsi besar, hanya bahan yang tercatat di gudang
    for m in menu_list:
        for bahan, gram, _, _ in resep[m]:
            if bahan in batas_stok:
                pakai_stok[m][bahan] = pakai_stok[m].get(bahan, 0) + gram / 1000

    return dict(
        cfg=cfg, hari=HARI_FULL[:cfg['hari']], grup=grup,
        n_efektif=cfg['kecil'] * MULT_KECIL + cfg['besar'] * MULT_BESAR,
        biaya=biaya, gizi=gizi, resep=resep, berat=berat,
        leftover={m: float(lo.get(m, 0) or 0) for m in menu_list},
        kategori=kategori,
        kerumitan={m: float(v) for m, v in idx['skor_kerumitan'].to_dict().items()},
        metode=idx['metode_masak'].to_dict(),
        kategori_menu={k: list(df_menu[df_menu['kategori'] == k]['nama_menu'].unique()) for k in KATEGORI},
        umbi={m: kategori[m] == "Menu Pokok" and bool(kata[m] & KATA_UMBI) for m in idx.index},
        kelompok=kelompok,
        batas_stok=batas_stok, pakai_stok=pakai_stok, peringatan=peringatan,
    )


def batas_ayam(hari):
    minimal = int(hari * 0.6)  # 60% hari penyajian
    return minimal, minimal + 1


def batas_kelompok(cfg):
    """(minimal, maksimal) jumlah hari per minggu untuk tiap kelompok bahan.
    Ayam: cfg['batas_ayam'] = (min, maks); bila tidak diisi, 60% hari penyajian (lihat batas_ayam)."""
    batas = {'ayam': tuple(cfg.get('batas_ayam') or batas_ayam(cfg['hari']))}
    for g in KELOMPOK:
        if g != 'ayam':
            batas[g] = (0, cfg['batas_kelompok'].get(g, cfg['hari']))
    return batas


# ==========================================
# FITNESS (fungsi tujuan bersama GA & MILP)
# ==========================================
def hitung_fitness(M, kromosom, rinci=False):
    """Kromosom = daftar nama menu, 5 per hari dengan urutan KATEGORI.
    Mengembalikan (fitness, biaya, penalti) atau rincian lengkap bila rinci=True."""
    cfg = M['cfg']
    ne = M['n_efektif']
    waste_rate = cfg['waste'] / 100.0
    skor_biaya = 0.0
    lunak = dict(leftover=0.0, kerumitan=0.0, gizi_defisit=0.0, gizi_surplus=0.0)
    langgar = dict.fromkeys(ATURAN, 0.0)   # jumlah unit pelanggaran
    denda = dict.fromkeys(ATURAN, 0.0)
    gizi_luar = 0

    jadwal = [kromosom[i:i + 5] for i in range(0, len(kromosom), 5)]
    muncul = Counter(kromosom)
    pasangan = Counter()
    pakai = Counter()

    for h, harian in enumerate(jadwal):
        total_gizi = dict.fromkeys(ZAT_GIZI, 0.0)
        kerumitan = 0.0
        for menu in harian:
            b = M['biaya'][menu] * ne
            skor_biaya += b
            lunak['leftover'] += M['leftover'][menu] * waste_rate * b
            for k in ZAT_GIZI:
                total_gizi[k] += M['gizi'][menu][k]
            kerumitan += M['kerumitan'].get(menu, 0)
            for bahan, kg in M['pakai_stok'][menu].items():
                pakai[bahan] += kg * ne
            if h > 0 and menu in jadwal[h - 1]:
                langgar['ulang_besok'] += 1

        rata = kerumitan / 5.0
        if rata > cfg['kerumitan_target']:
            lunak['kerumitan'] += (rata - cfg['kerumitan_target']) * cfg['penalti_kerumitan'] * 1000

        for bobot, mult, tgt, _ in M['grup']:
            for k in ZAT_GIZI:
                if not tgt[k] or tgt[k] <= 0:
                    continue
                persen = total_gizi[k] * mult / tgt[k] * 100
                if persen < GIZI_BATAS_BAWAH:
                    lunak['gizi_defisit'] += (GIZI_BATAS_BAWAH - persen) * cfg['penalti_gizi'] * bobot
                    gizi_luar += 1
                elif k in GIZI_DENGAN_BATAS_ATAS and persen > GIZI_BATAS_ATAS:
                    lunak['gizi_surplus'] += (persen - GIZI_BATAS_ATAS) * cfg['penalti_surplus'] * bobot
                    gizi_luar += 1
            karbo = total_gizi['karbo'] * mult
            if karbo < KARBO_MIN_GRAM:
                langgar['karbo_min'] += KARBO_MIN_GRAM - karbo

        for metode, n in Counter(M['metode'][m] for m in harian).items():
            if metode != "Tanpa Masak" and n > METODE_MAKS_PER_HARI:
                langgar['metode'] += n - METODE_MAKS_PER_HARI
        pasangan[(harian[1], harian[2])] += 1  # (protein hewani, protein nabati)

    langgar['lebih_2x'] = sum(n - 2 for n in muncul.values() if n > 2)
    langgar['pasangan_protein'] = sum(n - 1 for n in pasangan.values() if n > 1)
    langgar['umbi'] = max(0, sum(M['umbi'][m] for m in kromosom) - 1)
    n_kelompok = Counter(M['kelompok'][m] for m in kromosom)
    for g, (bawah, atas) in batas_kelompok(cfg).items():
        langgar[f'kelompok_{g}'] = max(0, bawah - n_kelompok[g]) + max(0, n_kelompok[g] - atas)
    langgar['stok'] = sum(max(0.0, kg - M['batas_stok'][b]) for b, kg in pakai.items())
    lewat_budget = max(0.0, skor_biaya - cfg['budget'])
    langgar['budget'] = lewat_budget

    for k in ('ulang_besok', 'metode', 'pasangan_protein', 'karbo_min', 'stok'):
        denda[k] = langgar[k] * DENDA_PER_UNIT
    denda['lebih_2x'] = langgar['lebih_2x'] * DENDA_LEBIH_2X
    for k in ['umbi'] + [f'kelompok_{g}' for g in KELOMPOK]:
        denda[k] = langgar[k] * DENDA_ATURAN_BERAT
    denda['budget'] = (DENDA_ATURAN_BERAT + lewat_budget * PENGALI_BUDGET) if lewat_budget > 0 else 0.0

    skor_penalti = sum(lunak.values()) + sum(denda.values())
    fitness = skor_biaya + skor_penalti
    if not rinci:
        return fitness, skor_biaya, skor_penalti
    return dict(fitness=fitness, biaya=skor_biaya, penalti=skor_penalti, gizi_di_luar_rentang=gizi_luar,
                **{f"penalti_{k}": v for k, v in lunak.items()},
                **{f"denda_{k}": v for k, v in denda.items()},
                pelanggaran={k: v for k, v in langgar.items() if v > 1e-9})


# ==========================================
# ALGORITMA GENETIKA
# ==========================================
def jalankan_ga(M, seed, callback=None, batas_waktu=None):
    """GA: seleksi turnamen (k=3), crossover satu titik di batas hari (p=0,8),
    mutasi per gen dalam kategori yang sama (p=0,1), elitisme 1 individu.
    Berhenti setelah cfg['generasi'] generasi, atau bila batas_waktu (detik) diisi,
    setelah waktu itu habis (jumlah generasi lalu bergantung kecepatan komputer).
    callback(generasi, progres_0_sampai_1, fitness_terbaik, biaya_terbaik) dipanggil tiap generasi."""
    cfg = M['cfg']
    km = M['kategori_menu']
    rng = random.Random(int(seed))
    t0 = time.perf_counter()

    def individu_acak():
        return [rng.choice(km[kat]) for _ in range(cfg['hari']) for kat in KATEGORI]

    def turnamen(populasi, nilai, k=3):
        return min(rng.sample(list(zip(populasi, nilai)), k), key=lambda x: x[1][0])[0]

    def crossover(a, b):
        if cfg['hari'] > 1:
            titik = rng.randint(1, cfg['hari'] - 1) * 5
            return a[:titik] + b[titik:], b[:titik] + a[titik:]
        return a[:], b[:]

    def mutasi(kromosom, p=0.1):
        for i in range(len(kromosom)):
            if rng.random() < p:
                kromosom[i] = rng.choice(km[KATEGORI[i % 5]])
        return kromosom

    populasi = [individu_acak() for _ in range(cfg['populasi'])]
    terbaik, fit_terbaik, biaya_terbaik = None, float('inf'), 0.0
    riwayat = []
    gen = 0
    while True:
        lewat = time.perf_counter() - t0
        if (gen >= cfg['generasi']) if batas_waktu is None else (gen > 0 and lewat >= batas_waktu):
            break
        nilai = [hitung_fitness(M, ind) for ind in populasi]
        for ind, (fit, biaya, _) in zip(populasi, nilai):
            if fit < fit_terbaik:
                terbaik, fit_terbaik, biaya_terbaik = ind, fit, biaya
        riwayat.append(fit_terbaik)
        gen += 1
        if callback:
            progres = (gen / cfg['generasi'] if batas_waktu is None
                       else min((time.perf_counter() - t0) / batas_waktu, 1.0))
            callback(gen, progres, fit_terbaik, biaya_terbaik)
        baru = [terbaik]
        while len(baru) < cfg['populasi']:
            i1, i2 = turnamen(populasi, nilai), turnamen(populasi, nilai)
            a1, a2 = crossover(i1, i2) if rng.random() < 0.8 else (i1[:], i2[:])
            a1, a2 = mutasi(a1), mutasi(a2)
            baru.append(a1)
            if len(baru) < cfg['populasi']:
                baru.append(a2)
        populasi = baru

    return dict(seed=seed, kromosom=list(terbaik), fitness=fit_terbaik, riwayat=riwayat,
                generasi=gen, waktu=time.perf_counter() - t0)


# ==========================================
# MILP (fungsi tujuan = hitung_fitness, ditulis linear)
# ==========================================
def _solver(nama, time_limit, log_path):
    if nama == "highs":
        try:
            import highspy  # noqa: F401  (dibutuhkan pulp.HiGHS)
            return pulp.HiGHS(msg=False, timeLimit=time_limit, gapRel=0), "highs"
        except ImportError:
            pass
    return pulp.PULP_CBC_CMD(msg=False, timeLimit=time_limit, gapRel=0, logPath=log_path), "cbc"


def _batas_bawah(prob, log_path):
    model = getattr(prob, "solverModel", None)
    if model is not None and hasattr(model, "getInfo"):
        return model.getInfo().mip_dual_bound
    try:
        for baris in open(log_path, encoding="utf-8", errors="ignore"):
            if baris.startswith("Lower bound:"):
                return float(baris.split(":")[1])
    except (OSError, TypeError):
        pass
    return None


def jalankan_milp(M, time_limit=300, solver="highs", log_path="milp_solver.log", kunci_jadwal=None):
    """kunci_jadwal: kromosom yang dipaksakan (untuk menguji bahwa objektif MILP = fitness GA)."""
    cfg = M['cfg']
    H = range(cfg['hari'])
    km = M['kategori_menu']
    menus = [m for kat in KATEGORI for m in km[kat]]
    no = {m: i for i, m in enumerate(menus)}
    ne = M['n_efektif']
    biaya = {m: M['biaya'][m] * ne for m in menus}
    t0 = time.perf_counter()

    prob = pulp.LpProblem("MBG", pulp.LpMinimize)
    x = pulp.LpVariable.dicts("x", (menus, H), cat="Binary")
    nonneg = lambda nama: pulp.LpVariable(nama, lowBound=0)
    obj = []

    for t in H:  # satu menu per kategori per hari (struktur kromosom GA)
        for kat in KATEGORI:
            prob += pulp.lpSum(x[m][t] for m in km[kat]) == 1
    if kunci_jadwal:
        for i, m in enumerate(kunci_jadwal):
            prob += x[m][i // 5] == 1

    total_biaya = pulp.lpSum(biaya[m] * x[m][t] for m in menus for t in H)
    obj.append(total_biaya)
    obj.append(pulp.lpSum(M['leftover'][m] * cfg['waste'] / 100.0 * biaya[m] * x[m][t] for m in menus for t in H))

    for t in H:
        if t > 0:  # menu sama di hari berikutnya
            for m in menus:
                y = nonneg(f"ulang_{no[m]}_{t}")
                prob += y >= x[m][t] + x[m][t - 1] - 1
                obj.append(DENDA_PER_UNIT * y)

        ek = nonneg(f"kerumitan_{t}")
        prob += ek >= pulp.lpSum(M['kerumitan'].get(m, 0) * x[m][t] for m in menus) / 5.0 - cfg['kerumitan_target']
        obj.append(ek * cfg['penalti_kerumitan'] * 1000)

        for bobot, mult, tgt, nama in M['grup']:
            for k in ZAT_GIZI:
                if not tgt[k] or tgt[k] <= 0:
                    continue
                persen = pulp.lpSum(M['gizi'][m][k] * x[m][t] for m in menus) * (mult / tgt[k] * 100)
                d = nonneg(f"defisit_{nama}_{k}_{t}")
                prob += d >= GIZI_BATAS_BAWAH - persen
                obj.append(d * cfg['penalti_gizi'] * bobot)
                if k in GIZI_DENGAN_BATAS_ATAS:
                    s = nonneg(f"surplus_{nama}_{k}_{t}")
                    prob += s >= persen - GIZI_BATAS_ATAS
                    obj.append(s * cfg['penalti_surplus'] * bobot)
            kk = nonneg(f"karbo_kurang_{nama}_{t}")
            prob += kk >= KARBO_MIN_GRAM - mult * pulp.lpSum(M['gizi'][m]['karbo'] * x[m][t] for m in menus)
            obj.append(DENDA_PER_UNIT * kk)

        for j, metode in enumerate(sorted(set(M['metode'][m] for m in menus))):
            if metode == "Tanpa Masak":
                continue
            e = nonneg(f"metode_{j}_{t}")
            prob += e >= pulp.lpSum(x[m][t] for m in menus if M['metode'][m] == metode) - METODE_MAKS_PER_HARI
            obj.append(DENDA_PER_UNIT * e)

    for m in menus:  # menu > 2x seminggu
        o = nonneg(f"lebih2x_{no[m]}")
        prob += o >= pulp.lpSum(x[m][t] for t in H) - 2
        obj.append(DENDA_LEBIH_2X * o)

    # Pasangan protein hewani + nabati yang sama tidak boleh muncul lagi di hari lain
    for h in km["Protein Hewani"]:
        for n in km["Protein Nabati"]:
            z = [nonneg(f"pasangan_{no[h]}_{no[n]}_{t}") for t in H]
            for t in H:
                prob += z[t] >= x[h][t] + x[n][t] - 1
            r = nonneg(f"pasangan_ulang_{no[h]}_{no[n]}")
            prob += r >= pulp.lpSum(z) - 1
            obj.append(DENDA_PER_UNIT * r)

    o = nonneg("lebih_umbi")
    prob += o >= pulp.lpSum(x[m][t] for m in menus if M['umbi'][m] for t in H) - 1
    obj.append(DENDA_ATURAN_BERAT * o)
    for g, (bawah, atas) in batas_kelompok(cfg).items():  # rotasi kelompok bahan
        n = pulp.lpSum(x[m][t] for m in menus if M['kelompok'][m] == g for t in H)
        lebih = nonneg(f"kelompok_{g}_lebih")
        prob += lebih >= n - atas
        obj.append(DENDA_ATURAN_BERAT * lebih)
        if bawah > 0:
            kurang = nonneg(f"kelompok_{g}_kurang")
            prob += kurang >= bawah - n
            obj.append(DENDA_ATURAN_BERAT * kurang)

    for j, (bahan, batas) in enumerate(M['batas_stok'].items()):  # stok gudang
        pakai = [(m, M['pakai_stok'][m][bahan]) for m in menus if bahan in M['pakai_stok'][m]]
        if not pakai:
            continue
        s = nonneg(f"stok_kurang_{j}")
        prob += s >= pulp.lpSum(kg * ne * x[m][t] for m, kg in pakai for t in H) - batas
        obj.append(DENDA_PER_UNIT * s)

    big_m = cfg['hari'] * sum(max(biaya[m] for m in km[kat]) for kat in KATEGORI)
    lewat, b = nonneg("lewat_budget"), pulp.LpVariable("budget_terlampaui", cat="Binary")
    prob += lewat >= total_biaya - cfg['budget']
    prob += lewat <= big_m * b
    obj.append(DENDA_ATURAN_BERAT * b + PENGALI_BUDGET * lewat)

    prob += pulp.lpSum(obj)
    s, nama_solver = _solver(solver, time_limit, log_path)
    prob.solve(s)
    waktu = time.perf_counter() - t0
    if prob.sol_status not in (pulp.LpSolutionOptimal, pulp.LpSolutionIntegerFeasible):
        raise RuntimeError(f"MILP tidak menemukan solusi (status: {pulp.LpSolution[prob.sol_status]}).")

    kromosom = [max(km[kat], key=lambda m: x[m][t].value() or 0) for t in H for kat in KATEGORI]
    objektif = pulp.value(prob.objective)
    bound = _batas_bawah(prob, log_path)
    gap = (objektif - bound) / abs(objektif) * 100 if bound is not None else None
    # PuLP juga melaporkan "Optimal" saat solver berhenti karena batas waktu; pakai gap dari solver
    if gap is not None and gap <= 1e-4:
        status = "Optimal (terbukti)"
    elif gap is not None:
        status = f"Batas waktu tercapai, maks. {gap:.3f}% dari optimum"
    else:
        status = "Solusi ditemukan (optimalitas tidak diketahui)"
    return dict(status=status, terbukti_optimal=gap is not None and gap <= 1e-4, objektif=objektif,
                batas_bawah=bound, gap_solver=gap, solver=nama_solver, kromosom=kromosom, waktu=waktu,
                n_variabel=len(prob.variables()), n_kendala=len(prob.constraints))


# ==========================================
# TABEL HASIL
# ==========================================
def susun_tabel(M, kromosom):
    """Tabel menu & biaya harian, detail gizi per jenis porsi, dan daftar belanja."""
    ne = M['n_efektif']
    utama, belanja = [], []
    detail = {nama: [] for _, _, _, nama in M['grup']}
    for t, hari in enumerate(M['hari']):
        harian = kromosom[t * 5:(t + 1) * 5]
        utama.append({"Hari": hari, **dict(zip(KATEGORI, harian)),
                      "Biaya Harian": sum(M['biaya'][m] for m in harian) * ne})
        base = {k: sum(M['gizi'][m][k] for m in harian) for k in ZAT_GIZI}
        for _, mult, tgt, nama in M['grup']:
            row = {"Hari": hari}
            for kat, m in zip(KATEGORI, harian):
                row[f"Berat {kat}"] = f"{M['berat'][m] * mult:.0f}g"
            row.update({"Kcal": base['kcal'] * mult, "Karbo (g)": base['karbo'] * mult,
                        "Protein (g)": base['protein'] * mult, "Lemak (g)": base['lemak'] * mult,
                        "Serat (g)": base['serat'] * mult,
                        "% Kcal Target": f"{base['kcal'] * mult / max(tgt['kcal'], 1) * 100:.0f}%"})
            detail[nama].append(row)
        for m in harian:
            for bahan, gram, harga_kg, sumber in M['resep'][m]:
                kg = gram * ne / 1000
                belanja.append({"Nama Bahan": bahan, "Hari": hari, "Sumber": sumber,
                                "Kebutuhan (Kg)": kg, "Harga per Kg": harga_kg, "Total Biaya (Rp)": kg * harga_kg})
    return dict(utama=pd.DataFrame(utama), detail={k: pd.DataFrame(v) for k, v in detail.items()},
                belanja=pd.DataFrame(belanja))


def metrik_jadwal(M, kromosom):
    """Metrik pelaporan (untuk paper):
    - biaya_riil: biaya bahan + biaya sisa makanan (tanpa penalti/denda) -> dasar gap Type-B
    - sisa_makanan_rata2_%: rata-rata persentase sisa makanan historis menu terpilih
    - gizi_rata2_%_target: rata-rata % target seluruh zat gizi x hari x jenis porsi
    - gizi_di_luar_rentang: jumlah nilai gizi di luar 80-125% (protein & serat hanya batas bawah)
    - menu_unik: jumlah menu berbeda dalam satu jadwal (keragaman)"""
    r = hitung_fitness(M, kromosom, rinci=True)
    persen = []
    for t in range(len(kromosom) // 5):
        harian = kromosom[t * 5:(t + 1) * 5]
        for _, mult, tgt, _ in M['grup']:
            for k in ZAT_GIZI:
                if tgt[k] and tgt[k] > 0:
                    persen.append(sum(M['gizi'][m][k] for m in harian) * mult / tgt[k] * 100)
    return {
        'fitness': r['fitness'], 'biaya_bahan': r['biaya'],
        'biaya_sisa_makanan': r['penalti_leftover'], 'biaya_riil': r['biaya'] + r['penalti_leftover'],
        'sisa_makanan_rata2_%': sum(M['leftover'][m] for m in kromosom) / len(kromosom) * 100,
        'gizi_rata2_%_target': sum(persen) / len(persen),
        'gizi_di_luar_rentang': r['gizi_di_luar_rentang'],
        'menu_unik': len(set(kromosom)),
        'aturan_wajib_dilanggar': len(r['pelanggaran']),
    }


def tabel_pelanggaran(rincian):
    rows = [{"Aturan wajib": ATURAN[k], "Jumlah pelanggaran": v, "Denda (Rp)": rincian[f"denda_{k}"]}
            for k, v in rincian['pelanggaran'].items()]
    return pd.DataFrame(rows, columns=["Aturan wajib", "Jumlah pelanggaran", "Denda (Rp)"])


def cari_secrets_toml(path=None):
    """Untuk script non-Streamlit: cari .streamlit/secrets.toml dan kembalikan kredensialnya."""
    import os
    import tomllib
    kandidat = [path] if path else [
        os.path.join(os.path.dirname(os.path.abspath(__file__)), ".streamlit", "secrets.toml"),
        os.path.join(os.getcwd(), ".streamlit", "secrets.toml"),
        os.path.join(os.path.expanduser("~"), ".streamlit", "secrets.toml"),
    ]
    for p in kandidat:
        if p and os.path.isfile(p):
            raw = tomllib.load(open(p, "rb"))["gcp_service_account"]
            return dict(raw) if hasattr(raw, "items") else __import__("json").loads(str(raw))
    sys.exit("secrets.toml tidak ditemukan. Jalankan dari folder yang berisi .streamlit/secrets.toml "
             "atau berikan path-nya.")
