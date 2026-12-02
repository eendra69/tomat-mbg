"""Komponen Streamlit yang dipakai bersama oleh app.py (GA), app_milp.py (MILP), dan app_bandingkan.py."""
import json
import os

import pandas as pd
import streamlit as st

import model_mbg as mm

# Identitas & warna TOMAT MBG (warna tema lengkap ada di .streamlit/config.toml)
NAMA_APLIKASI = "TOMAT MBG"
KEPANJANGAN = "Takar · Optimasi · Menu · Atur dapur · Terpadu"
TAGLINE = "Asisten AI perencana menu & belanja untuk dapur SPPG Makan Bergizi Gratis"
PENYUSUN = "Disusun oleh Indra Cahyadi | Universitas Trunojoyo Madura"
WARNA_TOMAT, WARNA_NAVY, WARNA_DAUN = "#C83A24", "#2F3D4F", "#5B8351"
WARNA_SOROT = "#FBE4DF"  # latar sel yang berbeda
_ASET = os.path.join(os.path.dirname(os.path.abspath(__file__)), "assets")
LOGO, IKON = os.path.join(_ASET, "tomat_logo.png"), os.path.join(_ASET, "tomat_ikon.png")

_CSS = f"""
<style>
.block-container {{ padding-top: 2rem; }}
.tomat-eyebrow {{ color: {WARNA_TOMAT}; font-size: .8rem; font-weight: 600; letter-spacing: .12em;
                  text-transform: uppercase; margin: 0 0 .25rem 0; }}
.tomat-judul {{ color: {WARNA_NAVY}; font-size: 2rem; font-weight: 700; line-height: 1.2; margin: 0 0 .5rem 0; }}
.tomat-sub {{ color: #4A5868; font-size: 1.05rem; line-height: 1.55; margin: 0; max-width: 60rem; }}
.tomat-merek {{ color: {WARNA_NAVY}; font-weight: 700; font-size: 1.15rem; margin: 0; }}
.tomat-kepanjangan {{ color: #5A6878; font-size: .78rem; line-height: 1.4; margin: .1rem 0 0 0; }}
.tomat-penyusun {{ color: #7A8794; font-size: .75rem; line-height: 1.4; margin-top: 1.5rem; }}
.st-key-tomat_header {{ background: #FFFFFF; padding: 1.25rem 1.5rem; }}
[data-testid="stMetric"] {{ background: #FFFFFF; border: 1px solid #DCE3E4; border-radius: .6rem;
                            padding: .9rem 1rem; }}
</style>
"""


def atur_halaman(judul_tab):
    """Panggil paling awal di tiap aplikasi: judul tab, ikon, gaya tambahan, dan merek di sidebar."""
    st.set_page_config(page_title=f"{judul_tab} · {NAMA_APLIKASI}", page_icon=IKON, layout="wide")
    st.markdown(_CSS, unsafe_allow_html=True)
    with st.sidebar:
        c1, c2 = st.columns([1, 3], vertical_alignment="center")
        c1.image(IKON, width=56)
        c2.markdown(f'<div class="tomat-merek">{NAMA_APLIKASI}</div>'
                    f'<div class="tomat-kepanjangan">{KEPANJANGAN}</div>', unsafe_allow_html=True)
        st.divider()


def header(eyebrow, judul, subjudul):
    with st.container(border=True, key="tomat_header"):
        c1, c2 = st.columns([1, 7], vertical_alignment="center")
        c1.image(LOGO, width="stretch")
        c2.markdown(f'<div class="tomat-eyebrow">{eyebrow}</div><div class="tomat-judul">{judul}</div>'
                    f'<div class="tomat-sub">{subjudul}</div>', unsafe_allow_html=True)


DURASI_DEFAULT = 499  # detik; batas waktu awal GA dan MILP


def sidebar_berhenti_ga(cfg):
    """Kriteria berhenti GA: batas waktu (default) atau jumlah generasi. Disimpan di cfg['batas_waktu_ga']."""
    mode = st.sidebar.radio("GA berhenti setelah", ["Batas waktu", "Jumlah generasi"], horizontal=True,
        help="Batas waktu: GA terus berevolusi sampai waktu habis, jadi jumlah generasinya bergantung kecepatan "
             "komputer dan seed yang sama bisa memberi jadwal sedikit berbeda. Jumlah generasi: seed yang sama "
             "selalu memberi jadwal yang sama.")
    if mode == "Batas waktu":
        cfg['batas_waktu_ga'] = int(st.sidebar.number_input("Batas waktu GA (detik)", min_value=10, max_value=3600,
                                                            value=DURASI_DEFAULT, step=10))
    else:
        cfg['batas_waktu_ga'] = None
        cfg['generasi'] = int(st.sidebar.number_input("Jumlah generasi", min_value=10, max_value=100000,
                                                      value=300, step=50))


def teks_progres_ga(cfg, gen, progres):
    if cfg.get('batas_waktu_ga'):
        return f"Generasi {gen:,} · {progres * cfg['batas_waktu_ga']:.0f}/{cfg['batas_waktu_ga']} detik"
    return f"Generasi {gen:,}/{cfg['generasi']:,}"


def penyusun_sidebar():
    st.sidebar.markdown(f'<div class="tomat-penyusun">{TAGLINE}<br>{PENYUSUN}</div>', unsafe_allow_html=True)


@st.cache_data(ttl=600)
def muat_data(_v="v7-kelompok-bahan"):  # ganti _v untuk membuang cache lama
    raw = st.secrets["gcp_service_account"]
    credentials = dict(raw) if hasattr(raw, "items") else json.loads(str(raw))
    return mm.load_data(credentials)


def muat_data_atau_berhenti():
    try:
        with st.spinner('Memuat data dapur dari Google Sheets...'):
            raw = muat_data()
        st.caption(":material/check_circle: Data menu, resep, harga, dan target gizi terbaru sudah dimuat.")
        return raw
    except Exception as e:
        st.error(f"Gagal mengambil data: {e}")
        st.stop()


def sidebar_parameter():
    """Input model yang sama untuk GA dan MILP. Mengembalikan cfg untuk model_mbg."""
    st.sidebar.header("⚙️ Parameter Optimasi")
    hari = st.sidebar.selectbox("Jumlah Hari Penyajian", [4, 5, 6], index=2,
                                help="Pilih berapa hari menu disajikan dalam seminggu.")
    kecil = st.sidebar.number_input("Jumlah Porsi Kecil", min_value=0, value=100,
                                    help="Siswa dengan porsi kecil (misal: kelas 1-3 SD)")
    besar = st.sidebar.number_input("Jumlah Porsi Besar", min_value=0, value=200,
                                    help="Siswa dengan porsi besar (misal: kelas 4-6 SD)")
    budget = st.sidebar.number_input(f"Budget {hari} Hari (Rp)", min_value=100000,
                                     value=mm.budget_default(hari, kecil, besar), step=100000)
    penalti_gizi = st.sidebar.number_input(
        "Penalti per 1% defisit gizi (Rp)", min_value=0.0, value=100000.0, step=1000.0,
        help=f"Per zat gizi (kcal, protein, karbo, lemak, serat), tiap % di bawah {mm.GIZI_BATAS_BAWAH}% target harian.")
    penalti_surplus = st.sidebar.number_input(
        "Penalti per 1% surplus gizi (Rp)", min_value=0.0, value=50000.0, step=1000.0,
        help=f"Untuk kcal, karbo, dan lemak tiap % di atas {mm.GIZI_BATAS_ATAS}% target harian.")
    waste = st.sidebar.slider("Penalti Sisa Makanan (% dari biaya makanan)", min_value=0, max_value=100, value=10, step=1)

    st.sidebar.subheader("👨‍🍳 Batasan Kerja Dapur")
    kerumitan_target = st.sidebar.slider("Target Maksimal Rata-Rata Kerumitan Harian",
                                         min_value=1.0, max_value=5.0, value=3.0, step=0.1)
    penalti_kerumitan = st.sidebar.number_input("Penalti per 1 poin kelebihan kerumitan (Rp)", min_value=0.0, value=500.0)

    st.sidebar.subheader("🔄 Rotasi Kelompok Bahan")
    st.sidebar.caption("Jumlah hari per minggu. Nilai awal ayam = 60% hari penyajian.")
    a_min, a_max = mm.batas_ayam(hari)
    c1, c2 = st.sidebar.columns(2)
    ayam_min = int(c1.number_input("Min. ayam", min_value=0, max_value=hari, value=min(a_min, hari), step=1, key=f"ayam_min_{hari}"))
    ayam_max = int(c2.number_input("Maks. ayam", min_value=0, max_value=hari, value=min(a_max, hari), step=1, key=f"ayam_max_{hari}"))
    if ayam_min > ayam_max:
        st.sidebar.warning("Min. ayam lebih besar dari Maks. ayam; tidak ada jadwal yang bisa memenuhi keduanya.")
    batas_kelompok = {g: int(st.sidebar.number_input(f"Maks. {g}", min_value=0, max_value=6, value=v, step=1))
                      for g, v in mm.BATAS_KELOMPOK_DEFAULT.items()}

    return mm.cfg_default(hari=hari, kecil=int(kecil), besar=int(besar), budget=float(budget),
                          penalti_gizi=penalti_gizi, penalti_surplus=penalti_surplus, waste=float(waste),
                          kerumitan_target=kerumitan_target, penalti_kerumitan=penalti_kerumitan,
                          batas_kelompok=batas_kelompok, batas_ayam=(ayam_min, ayam_max))


def tampilkan_aturan(M):
    with st.expander("📜 Aturan yang dipakai model"):
        batas = ", ".join(f"{g} {lo}–{hi}" if lo else f"{g} ≤ {hi}" for g, (lo, hi) in mm.batas_kelompok(M['cfg']).items())
        per_kelompok = {g: sorted(m for m, k in M['kelompok'].items() if k == g) for g in mm.KELOMPOK}
        st.markdown(
            f"- Tiap hari: 1 menu pokok, 1 protein hewani, 1 protein nabati, 1 sayur, 1 buah.\n"
            f"- **Gizi** (kcal, karbo, protein, lemak, serat) tiap jenis porsi dijaga {mm.GIZI_BATAS_BAWAH}–"
            f"{mm.GIZI_BATAS_ATAS}% target (kelebihan protein & serat tidak dipenalti); penalti sesuai input sidebar.\n"
            f"- **Aturan wajib** (dikenai denda sangat besar):\n"
            + "\n".join(f"  - {v}" for v in mm.ATURAN.values())
            + f"\n- **Batas kelompok bahan** (hari per minggu): {batas}; umbi ≤ 1."
        )
        st.markdown("**Anggota kelompok bahan:**\n" + "\n".join(
            f"- **{g}** ({len(v)}): {', '.join(v)}" for g, v in per_kelompok.items()))


def tampilkan_hasil(M, kromosom, judul, catatan=None):
    rinci = mm.hitung_fitness(M, kromosom, rinci=True)
    tabel = mm.susun_tabel(M, kromosom)
    st.success(judul)
    if catatan:
        st.caption(catatan)

    pel = mm.tabel_pelanggaran(rinci)
    if len(pel):
        st.warning("⚠️ Jadwal ini masih melanggar aturan wajib:\n\n" + "\n".join(
            f"- {r['Aturan wajib']}: {r['Jumlah pelanggaran']:,.1f}" for _, r in pel.iterrows()))
    else:
        st.info("✔️ Semua aturan wajib terpenuhi.")

    c1, c2, c3 = st.columns(3)
    c1.metric(f"Total Biaya {len(M['hari'])} Hari", f"Rp {rinci['biaya']:,.0f}")
    c2.metric("Nilai Fitness (biaya + penalti)", f"Rp {rinci['fitness']:,.0f}")
    c3.metric("Nilai gizi di luar rentang", f"{rinci['gizi_di_luar_rentang']} dari {len(M['hari']) * 5 * len(M['grup'])}")

    st.subheader("📋 Tabel 1: Daftar Menu dan Biaya Harian")
    utama = tabel['utama'].copy()
    utama["Biaya Harian"] = utama["Biaya Harian"].map(lambda v: f"Rp {v:,.0f}")
    st.dataframe(utama, width="stretch", hide_index=True)

    jumlah = {'Kecil': M['cfg']['kecil'], 'Besar': M['cfg']['besar']}
    for huruf, (nama, df) in zip("AB", tabel['detail'].items()):
        st.subheader(f"⚖️ Tabel 2{huruf}: Detail Gizi Porsi {nama} ({jumlah[nama]} Penerima Manfaat)")
        st.dataframe(df.style.format({c: "{:.1f}" for c in ["Kcal", "Karbo (g)", "Protein (g)", "Lemak (g)", "Serat (g)"]}),
                     width="stretch", hide_index=True)

    st.subheader("🛒 Tabel 3: Kebutuhan Belanja per Sumber Supplier")
    belanja = tabel['belanja']
    for sumber in belanja['Sumber'].dropna().unique():
        st.markdown(f"### 📦 Supplier: {sumber.upper()}")
        df_sup = belanja[belanja['Sumber'] == sumber]
        pivot = df_sup.groupby(['Nama Bahan', 'Hari'])['Kebutuhan (Kg)'].sum().unstack(fill_value=0)
        pivot = pivot[[h for h in M['hari'] if h in pivot.columns]]
        pivot['Total (Kg)'] = pivot.sum(axis=1)
        st.dataframe(pivot.style.format("{:.2f}"), width="stretch")
        st.markdown(f"💰 **Total Biaya dari {sumber.upper()}: Rp {df_sup['Total Biaya (Rp)'].sum():,.0f}**")

    with st.expander("🔄 Rotasi kelompok bahan minggu ini"):
        hitung = pd.Series([M['kelompok'][m] for m in kromosom]).value_counts()
        st.dataframe(pd.DataFrame([{"Kelompok": g, "Jumlah hari": int(hitung.get(g, 0)),
                                    "Batas": f"{lo}–{hi}" if lo else f"≤ {hi}"}
                                   for g, (lo, hi) in mm.batas_kelompok(M['cfg']).items()]), hide_index=True)

    with st.expander("🔍 Rincian fitness"):
        komponen = {"Biaya bahan": rinci['biaya'], "Penalti sisa makanan": rinci['penalti_leftover'],
                    "Penalti kerumitan": rinci['penalti_kerumitan'], "Penalti defisit gizi": rinci['penalti_gizi_defisit'],
                    "Penalti surplus gizi": rinci['penalti_gizi_surplus'],
                    "Denda aturan wajib": sum(v for k, v in rinci.items() if k.startswith("denda_"))}
        st.dataframe(pd.DataFrame({"Komponen": komponen.keys(), "Rp": [f"{v:,.0f}" for v in komponen.values()]}),
                     hide_index=True)


def tampilkan_peringatan_data(M):
    if M['peringatan']:
        with st.expander(f"⚠️ {len(M['peringatan'])} catatan data"):
            for p in M['peringatan']:
                st.markdown(f"- {p}")
