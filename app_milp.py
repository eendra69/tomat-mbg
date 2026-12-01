import streamlit as st

import model_mbg as mm
import tampilan_mbg as ui

# Konfigurasi Halaman Streamlit
st.set_page_config(page_title="TOMAT MBG (MILP)", layout="wide")
st.title("🍲 TOMAT MBG - Optimasi Menu MBG dengan MILP")

raw = ui.muat_data_atau_berhenti()
cfg = ui.sidebar_parameter()

st.sidebar.subheader("🧮 Pengaturan Solver MILP")
SOLVER = st.sidebar.selectbox("Solver", ["highs", "cbc"], index=0,
    help="HiGHS (paket highspy) umumnya jauh lebih cepat. Bila highspy tidak terpasang, otomatis memakai CBC.")
BATAS_WAKTU = int(st.sidebar.number_input("Batas waktu solver (detik)", min_value=10, max_value=3600, value=300, step=30,
    help="Bila batas waktu tercapai, jadwal terbaik yang sudah ditemukan tetap ditampilkan beserta selisih maksimalnya dari optimum."))

try:
    M = mm.siapkan_model(raw, cfg)
except (IndexError, KeyError) as e:
    st.error(f"❌ Data target gizi tidak lengkap: baris 'Kecil'/'Besar' di kolom 'jenis porsi' sheet nutrition_rules ({e}).")
    st.stop()
ui.tampilkan_peringatan_data(M)
ui.tampilkan_aturan(M)

if st.button("🧮 Hitung Jadwal Optimal (MILP)", type="primary"):
    with st.spinner(f"Solver {SOLVER.upper()} sedang mencari jadwal optimal (maks. {BATAS_WAKTU} detik)..."):
        try:
            hasil = mm.jalankan_milp(M, time_limit=BATAS_WAKTU, solver=SOLVER, log_path=None)
        except RuntimeError as e:
            st.error(f"❌ {e}")
            st.stop()
    st.session_state['hasil_milp'] = dict(hasil, cfg=dict(cfg))

h = st.session_state.get('hasil_milp')
if h:
    if h['cfg'] != cfg:
        st.info("ℹ️ Parameter di sidebar sudah berubah sejak jadwal ini dibuat. Klik tombol untuk menghitung ulang.")
    M_hasil = M if h['cfg'] == cfg else mm.siapkan_model(raw, h['cfg'])
    judul = (f"✨ JADWAL OPTIMAL DITEMUKAN ({h['solver'].upper()}, {h['waktu']:.0f} detik)." if h['terbukti_optimal']
             else f"✨ Jadwal ditemukan ({h['solver'].upper()}, {h['waktu']:.0f} detik) — {h['status']}.")
    catatan = (f"Model: {h['n_variabel']:,} variabel, {h['n_kendala']:,} kendala. "
               + ("Solver membuktikan tidak ada jadwal lain dengan nilai fitness lebih rendah."
                  if h['terbukti_optimal'] else
                  "Naikkan batas waktu solver untuk membuktikan optimalitas."))
    ui.tampilkan_hasil(M_hasil, h['kromosom'], judul=judul, catatan=catatan)
