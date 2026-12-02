import altair as alt
import pandas as pd
import streamlit as st

import model_mbg as mm
import tampilan_mbg as ui

ui.atur_halaman("Bandingkan Rencana")
ui.header("Bandingkan rencana menu",
          "Pilih rencana menu terbaik untuk minggu ini",
          "Dua mesin perencana menyusun jadwal dari data, target gizi, dan aturan dapur yang sama. "
          "Bandingkan biaya, gizi, dan keragaman menu dalam satu layar. "
          "Skor yang lebih rendah berarti rencana lebih hemat dan lebih patuh aturan.")

raw = ui.muat_data_atau_berhenti()
cfg = ui.sidebar_parameter()

st.sidebar.subheader("⚖️ Pengaturan Perbandingan")
BATAS_WAKTU = int(st.sidebar.number_input("Batas waktu MILP (detik)", min_value=10, max_value=3600,
    value=ui.DURASI_DEFAULT, step=10,
    help="MILP berhenti lebih awal bila optimalitas sudah terbukti (biasanya ±6 menit untuk data ini)."))
SOLVER = st.sidebar.selectbox("Solver MILP", ["highs", "cbc"], index=0)
SEED_AWAL = int(st.sidebar.number_input("Seed GA pertama", min_value=0, value=42, step=1))
JUMLAH_SEED = int(st.sidebar.number_input("Jumlah seed GA", min_value=1, max_value=30, value=1, step=1,
    help="Lebih dari 1 seed menunjukkan variasi jadwal GA. Seed dijalankan bergantian, masing-masing selama batas waktu GA."))
ui.sidebar_berhenti_ga(cfg)
cfg['populasi'] = int(st.sidebar.number_input("Ukuran populasi GA", min_value=10, max_value=2000, value=200, step=50))
ui.penyusun_sidebar()
pengaturan = dict(cfg=dict(cfg), batas_waktu=BATAS_WAKTU, solver=SOLVER, seed_awal=SEED_AWAL, jumlah_seed=JUMLAH_SEED)

try:
    M = mm.siapkan_model(raw, cfg)
except (IndexError, KeyError) as e:
    st.error(f"❌ Data target gizi tidak lengkap: baris 'Kecil'/'Besar' di kolom 'jenis porsi' sheet nutrition_rules ({e}).")
    st.stop()
ui.tampilkan_peringatan_data(M)
ui.tampilkan_aturan(M)

if st.button("Bandingkan rencana", type="primary", icon=":material/compare_arrows:"):
    seeds = list(range(SEED_AWAL, SEED_AWAL + JUMLAH_SEED))
    progress = st.progress(0.0)
    status = st.empty()
    hasil_ga = []
    for i, seed in enumerate(seeds):
        def lapor(gen, progres, fitness, biaya, i=i, seed=seed):
            progress.progress(0.5 * (i + progres) / len(seeds))
            status.text(f"GA seed {seed} ({i + 1}/{len(seeds)}) | {ui.teks_progres_ga(cfg, gen, progres)} | "
                        f"Fitness terbaik sementara: Rp {fitness:,.0f}")
        h = mm.jalankan_ga(M, seed, callback=lapor, batas_waktu=cfg['batas_waktu_ga'])
        hasil_ga.append(dict(seed=seed, kromosom=h['kromosom'], waktu=h['waktu'], generasi=h['generasi']))

    progress.progress(0.5)
    status.text(f"MILP ({SOLVER.upper()}) sedang mencari jadwal optimal (maks. {BATAS_WAKTU} detik)...")
    with st.spinner("Menjalankan MILP..."):
        try:
            hasil_milp = mm.jalankan_milp(M, time_limit=BATAS_WAKTU, solver=SOLVER, log_path=None)
        except RuntimeError as e:
            st.error(f"❌ {e}")
            st.stop()
    progress.progress(1.0)
    status.empty()
    st.session_state['hasil_banding'] = dict(pengaturan=pengaturan, ga=hasil_ga, milp=hasil_milp)

H = st.session_state.get('hasil_banding')
if not H:
    st.info("Klik **Bandingkan rencana** untuk mulai. Waktu tunggu ≈ "
            f"{(JUMLAH_SEED * (cfg['batas_waktu_ga'] or 15) + BATAS_WAKTU) / 60:.0f} menit "
            f"(GA {cfg['batas_waktu_ga'] or '±15'} detik per seed + MILP maks. {BATAS_WAKTU} detik).")
    st.stop()

if H['pengaturan'] != pengaturan:
    st.info("ℹ️ Pengaturan di sidebar sudah berubah sejak perbandingan ini dibuat. Klik tombol untuk menghitung ulang.")
M = M if H['pengaturan']['cfg'] == cfg else mm.siapkan_model(raw, H['pengaturan']['cfg'])
milp = H['milp']
m_milp = mm.metrik_jadwal(M, milp['kromosom'])


def gap(nilai, acuan):
    return (nilai - acuan) / acuan * 100


# ---------- Ringkasan semua seed GA ----------
baris_seed = []
for g in H['ga']:
    m = mm.metrik_jadwal(M, g['kromosom'])
    g['metrik'] = m
    baris_seed.append({"Seed": g['seed'], "Fitness (Rp)": m['fitness'], "Gap fitness (%)": gap(m['fitness'], m_milp['fitness']),
                       "Biaya riil (Rp)": m['biaya_riil'], "Gap biaya riil (%)": gap(m['biaya_riil'], m_milp['biaya_riil']),
                       "Menu unik": m['menu_unik'], "Gizi di luar rentang": m['gizi_di_luar_rentang'],
                       "Aturan wajib dilanggar": m['aturan_wajib_dilanggar'], "Generasi": g.get('generasi'), "Waktu (detik)": g['waktu']})
df_seed = pd.DataFrame(baris_seed)
i_terbaik = int(df_seed["Fitness (Rp)"].idxmin())

label_milp = ("MILP (optimal terbukti)" if milp['terbukti_optimal']
              else f"MILP (terbaik dalam {milp['waktu']:.0f} dtk)")
if milp['terbukti_optimal']:
    st.success(f"✨ MILP menemukan jadwal optimal dalam {milp['waktu']:.0f} detik: tidak ada jadwal lain dengan fitness lebih rendah.")
else:
    st.warning(f"⏱️ MILP berhenti di batas waktu ({milp['waktu']:.0f} detik) — {milp['status']}. "
               "Gap GA di bawah dihitung terhadap jadwal MILP terbaik ini.")

# ---------- Pilih GA yang dibandingkan ----------
if len(H['ga']) > 1:
    pilihan = st.radio("Jadwal GA yang dibandingkan", ["Seed terbaik"] + [f"Seed {g['seed']}" for g in H['ga']],
                       horizontal=True)
    idx = i_terbaik if pilihan == "Seed terbaik" else [f"Seed {g['seed']}" for g in H['ga']].index(pilihan)
else:
    idx = 0
ga = H['ga'][idx]
m_ga = ga['metrik']
label_ga = f"GA (seed {ga['seed']})"

# ---------- Kartu ringkas ----------
st.subheader("📊 Ringkasan")
k1, k2, k3, k4 = st.columns(4)
k1.metric(f"Fitness {label_milp}", f"Rp {m_milp['fitness']:,.0f}")
k2.metric(f"Fitness {label_ga}", f"Rp {m_ga['fitness']:,.0f}",
          delta=f"{gap(m_ga['fitness'], m_milp['fitness']):+.1f}% vs MILP", delta_color="inverse")
k3.metric("Selisih biaya riil per minggu", f"Rp {m_ga['biaya_riil'] - m_milp['biaya_riil']:,.0f}",
          delta=f"{gap(m_ga['biaya_riil'], m_milp['biaya_riil']):+.1f}% (GA − MILP)", delta_color="inverse",
          help="Biaya riil = biaya bahan + biaya sisa makanan, tanpa penalti dan denda.")
k4.metric("Menu unik: GA vs MILP", f"{m_ga['menu_unik']} vs {m_milp['menu_unik']}",
          help="Jumlah menu unik dalam satu jadwal (keragaman).")

n_gizi = len(M['hari']) * 5 * len(M['grup'])
ringkas = pd.DataFrame([
    ("Fitness (biaya + penalti)", f"Rp {m_milp['fitness']:,.0f}", f"Rp {m_ga['fitness']:,.0f}"),
    ("Biaya riil (bahan + sisa makanan)", f"Rp {m_milp['biaya_riil']:,.0f}", f"Rp {m_ga['biaya_riil']:,.0f}"),
    ("Biaya bahan", f"Rp {m_milp['biaya_bahan']:,.0f}", f"Rp {m_ga['biaya_bahan']:,.0f}"),
    (f"Nilai gizi di luar rentang (dari {n_gizi})", m_milp['gizi_di_luar_rentang'], m_ga['gizi_di_luar_rentang']),
    ("Rata-rata gizi (% target)", f"{m_milp['gizi_rata2_%_target']:.1f}%", f"{m_ga['gizi_rata2_%_target']:.1f}%"),
    ("Sisa makanan historis rata-rata", f"{m_milp['sisa_makanan_rata2_%']:.1f}%", f"{m_ga['sisa_makanan_rata2_%']:.1f}%"),
    ("Menu unik", m_milp['menu_unik'], m_ga['menu_unik']),
    ("Aturan wajib dilanggar", m_milp['aturan_wajib_dilanggar'], m_ga['aturan_wajib_dilanggar']),
    ("Waktu hitung", f"{milp['waktu']:.1f} detik", f"{ga['waktu']:.1f} detik"),
], columns=["Aspek", label_milp, label_ga]).astype(str)
st.dataframe(ringkas, width="stretch", hide_index=True)

# ---------- Grafik biaya per hari ----------
st.subheader("💰 Biaya Bahan per Hari")
t_milp, t_ga = mm.susun_tabel(M, milp['kromosom']), mm.susun_tabel(M, ga['kromosom'])
biaya_harian = pd.concat([t_milp['utama'][["Hari", "Biaya Harian"]].assign(Metode=label_milp),
                          t_ga['utama'][["Hari", "Biaya Harian"]].assign(Metode=label_ga)])
grafik = alt.Chart(biaya_harian).mark_bar().encode(
    x=alt.X("Hari:N", sort=M["hari"], title=None, axis=alt.Axis(labelAngle=0)),
    xOffset=alt.XOffset("Metode:N", sort=[label_milp, label_ga]),
    y=alt.Y("Biaya Harian:Q", title="Rp"),
    color=alt.Color("Metode:N", sort=[label_milp, label_ga],
                    scale=alt.Scale(range=[ui.WARNA_NAVY, ui.WARNA_TOMAT]), legend=alt.Legend(orient="top", title=None, labelLimit=0)),
    tooltip=["Metode", "Hari", alt.Tooltip("Biaya Harian:Q", format=",.0f")],
).properties(height=320)
st.altair_chart(grafik, width="stretch")

# ---------- Jadwal berdampingan ----------
st.subheader("📋 Jadwal Menu Berdampingan")
st.caption("Sel berwarna = menu GA berbeda dari menu MILP pada hari dan kategori yang sama.")
j_milp = t_milp['utama'].drop(columns="Biaya Harian").set_index("Hari")
j_ga = t_ga['utama'].drop(columns="Biaya Harian").set_index("Hari")
beda = j_ga != j_milp
kiri, kanan = st.columns(2)
kiri.markdown(f"**{label_milp}**")
kiri.dataframe(j_milp, width="stretch")
kanan.markdown(f"**{label_ga}** — {int(beda.values.sum())} dari {beda.size} menu berbeda")
kanan.dataframe(j_ga.style.apply(lambda _: beda.replace({True: f"background-color: {ui.WARNA_SOROT}", False: ""}), axis=None),
                width="stretch")

# ---------- Variasi beberapa seed ----------
if len(H['ga']) > 1:
    st.subheader(f"🎲 Variasi {len(H['ga'])} Seed GA")
    gf = df_seed["Gap fitness (%)"]
    c1, c2, c3 = st.columns(3)
    c1.metric("Gap fitness rata-rata", f"{gf.mean():.1f}%", help="Terhadap jadwal MILP.")
    c2.metric("Gap fitness terbaik – terburuk", f"{gf.min():.1f}% – {gf.max():.1f}%")
    c3.metric("Jadwal GA berbeda", f"{len({tuple(g['kromosom']) for g in H['ga']})} dari {len(H['ga'])}")
    st.dataframe(df_seed.style.format({"Fitness (Rp)": "{:,.0f}", "Biaya riil (Rp)": "{:,.0f}",
                                       "Gap fitness (%)": "{:.1f}", "Gap biaya riil (%)": "{:.1f}",
                                       "Waktu (detik)": "{:.1f}"}),
                 width="stretch", hide_index=True)

# ---------- Detail lengkap ----------
st.subheader("🔍 Detail Lengkap")
tab_milp, tab_ga = st.tabs([label_milp, label_ga])
with tab_milp:
    ui.tampilkan_hasil(M, milp['kromosom'], judul=f"{label_milp} — {milp['status']}",
                       catatan=f"Model: {milp['n_variabel']:,} variabel, {milp['n_kendala']:,} kendala.")
with tab_ga:
    ui.tampilkan_hasil(M, ga['kromosom'], judul=f"{label_ga} — {ga.get('generasi') or M['cfg']['generasi']:,} generasi, {ga['waktu']:.0f} detik")
