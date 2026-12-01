# TOMAT MBG

Optimasi jadwal menu Makan Bergizi Gratis (MBG) dengan Algoritma Genetika (GA) dan
Mixed Integer Linear Programming (MILP) pada satu model bersama (`model_mbg.py`).

| File | Isi |
|---|---|
| `app_bandingkan.py` | Aplikasi Streamlit perbandingan GA vs MILP (aplikasi yang dideploy) |
| `app.py` | Aplikasi Streamlit GA |
| `app_milp.py` | Aplikasi Streamlit MILP |
| `skrip_mbg.py` | Skrip baris perintah: satu jadwal GA atau MILP, hasil ke Excel |
| `bandingkan_ga_milp.py` | Eksperimen paper: 30 seed GA vs MILP, statistik dan grafik |

Data dibaca dari Google Sheet "Data Smart MBG". Kredensial service account disimpan di
`.streamlit/secrets.toml` (lokal) atau di pengaturan Secrets Streamlit Community Cloud,
dengan bagian `[gcp_service_account]`. File kredensial tidak disimpan di repo ini.

Menjalankan lokal:

    pip install -r requirements.txt
    streamlit run app_bandingkan.py
