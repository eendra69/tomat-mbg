import streamlit as st

import model_mbg as mm
import tampilan_mbg as ui

# Konfigurasi Halaman Streamlit
st.set_page_config(page_title="TOMAT MBG (GA)", layout="wide")
st.title("🍲 TOMAT MBG - Optimasi Menu MBG dengan Algoritma Genetika")

raw = ui.muat_data_atau_berhenti()
cfg = ui.sidebar_parameter()

st.sidebar.subheader("🧬 Pengaturan Algoritma Genetika")
SEED = int(st.sidebar.number_input("Seed", min_value=0, value=42, step=1,
    help="Seed yang sama menghasilkan jadwal yang sama persis. Ganti seed untuk mendapat variasi jadwal lain."))
cfg['generasi'] = int(st.sidebar.number_input("Jumlah generasi", min_value=10, max_value=5000, value=300, step=50))
cfg['populasi'] = int(st.sidebar.number_input("Ukuran populasi", min_value=10, max_value=2000, value=200, step=50))

try:
    M = mm.siapkan_model(raw, cfg)
except (IndexError, KeyError) as e:
    st.error(f"❌ Data target gizi tidak lengkap: baris 'Kecil'/'Besar' di kolom 'jenis porsi' sheet nutrition_rules ({e}).")
    st.stop()
ui.tampilkan_peringatan_data(M)
ui.tampilkan_aturan(M)

if st.button("🧬 Evolusikan Jadwal Menu MBG!", type="primary"):
    progress = st.progress(0)
    status = st.empty()

    def lapor(gen, total, fitness, biaya):
        progress.progress(gen / total)
        status.text(f"Mengevolusikan Generasi {gen}/{total} | Biaya jadwal terbaik sementara: Rp {biaya:,.0f}")

    with st.spinner("Algoritma genetika sedang mencari jadwal terbaik..."):
        hasil = mm.jalankan_ga(M, SEED, callback=lapor)
    st.session_state['hasil_ga'] = dict(kromosom=hasil['kromosom'], cfg=dict(cfg), seed=SEED, waktu=hasil['waktu'])

h = st.session_state.get('hasil_ga')
if h:
    if h['cfg'] != cfg or h['seed'] != SEED:
        st.info("ℹ️ Parameter di sidebar sudah berubah sejak jadwal ini dibuat. Klik tombol untuk menghitung ulang.")
    M_hasil = M if h['cfg'] == cfg else mm.siapkan_model(raw, h['cfg'])
    ui.tampilkan_hasil(
        M_hasil, h['kromosom'],
        judul=f"✨ EVOLUSI SELESAI! Seed {h['seed']}, {h['cfg']['generasi']} generasi, {h['waktu']:.0f} detik.",
        catatan="Algoritma genetika mencari jadwal yang baik, tetapi tidak menjamin hasil optimal. "
                "Gunakan App MILP (app_milp.py) untuk jadwal optimal dengan aturan yang sama.")
