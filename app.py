import streamlit as st

import model_mbg as mm
import tampilan_mbg as ui

ui.atur_halaman("Rencana Alternatif")
ui.header("Rencana alternatif · Algoritma Genetika",
          "Susun menu beragam dalam hitungan detik",
          "Dapatkan jadwal menu mingguan yang memenuhi target gizi dan aturan dapur, lengkap dengan daftar belanja "
          "per supplier. Ganti seed untuk melihat alternatif jadwal lain.")

raw = ui.muat_data_atau_berhenti()
cfg = ui.sidebar_parameter()

st.sidebar.subheader("🧬 Pengaturan Algoritma Genetika")
SEED = int(st.sidebar.number_input("Seed", min_value=0, value=42, step=1,
    help="Seed yang sama menghasilkan jadwal yang sama persis. Ganti seed untuk mendapat variasi jadwal lain."))
ui.sidebar_berhenti_ga(cfg)
cfg['populasi'] = int(st.sidebar.number_input("Ukuran populasi", min_value=10, max_value=2000, value=200, step=50))
ui.penyusun_sidebar()

try:
    M = mm.siapkan_model(raw, cfg)
except (IndexError, KeyError) as e:
    st.error(f"❌ Data target gizi tidak lengkap: baris 'Kecil'/'Besar' di kolom 'jenis porsi' sheet nutrition_rules ({e}).")
    st.stop()
ui.tampilkan_peringatan_data(M)
ui.tampilkan_aturan(M)

if st.button("Buat rencana menu", type="primary", icon=":material/restaurant_menu:"):
    progress = st.progress(0)
    status = st.empty()

    def lapor(gen, progres, fitness, biaya):
        progress.progress(progres)
        status.text(f"{ui.teks_progres_ga(cfg, gen, progres)} | Biaya jadwal terbaik sementara: Rp {biaya:,.0f}")

    with st.spinner("Algoritma genetika sedang mencari jadwal terbaik..."):
        hasil = mm.jalankan_ga(M, SEED, callback=lapor, batas_waktu=cfg['batas_waktu_ga'])
    st.session_state['hasil_ga'] = dict(kromosom=hasil['kromosom'], cfg=dict(cfg), seed=SEED, waktu=hasil['waktu'],
                                        generasi=hasil['generasi'])

h = st.session_state.get('hasil_ga')
if h:
    if h['cfg'] != cfg or h['seed'] != SEED:
        st.info("ℹ️ Parameter di sidebar sudah berubah sejak jadwal ini dibuat. Klik tombol untuk menghitung ulang.")
    M_hasil = M if h['cfg'] == cfg else mm.siapkan_model(raw, h['cfg'])
    ui.tampilkan_hasil(
        M_hasil, h['kromosom'],
        judul=f"✨ EVOLUSI SELESAI! Seed {h['seed']}, {h.get('generasi') or h['cfg']['generasi']:,} generasi, {h['waktu']:.0f} detik.",
        catatan="Algoritma genetika mencari jadwal yang baik, tetapi tidak menjamin hasil optimal. "
                "Gunakan App MILP (app_milp.py) untuk jadwal optimal dengan aturan yang sama.")
