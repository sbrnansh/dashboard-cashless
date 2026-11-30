"""
Dashboard rekap performa cashless per kantor.
Input: data_weekly{N}_cleaned.csv (di folder yang sama dengan app.py)
Data baru ditambahkan lewat upload Excel mingguan.
"""
import hashlib
import io
import re
from datetime import datetime, timedelta
from pathlib import Path

import pandas as pd
import plotly.express as px
import streamlit as st

FOLDER_DATA = Path(__file__).parent
POLA_FILE = "data_weekly*_cleaned.csv"
JUMLAH_HARI = 7

# Urutan ini hanya dipakai untuk mengurutkan dropdown dan legenda.
# Isi dropdown diambil dari data, jadi pilihan KCU selalu ada isinya.
URUTAN_KCU = ["SURABAYA", "MALANG", "MADIUN", "JEMBER", "DENPASAR", "MATARAM", "KUPANG"]
SEMUA_KCU = "Semua KCU"

KOLOM_WAJIB = ["week", "tanggal", "kcu", "kantor", "cashless", "produksi"]
BULAN_ID = ["Jan", "Feb", "Mar", "Apr", "Mei", "Jun", "Jul", "Agu", "Sep", "Okt", "Nov", "Des"]
JUMLAH_WEEK_GRAFIK = 4


def nama_week(w):
    return f"Week{int(w)}"


def format_tanggal(t):
    return f"{t.day} {BULAN_ID[t.month - 1]} {t.year}"


def periode(mulai, selesai):
    return f"{mulai.day} {BULAN_ID[mulai.month - 1]} sampai {format_tanggal(selesai)}"


# ---------------------------------------------------------------
# 1. BACA DAN VALIDASI CSV
# Semua penyesuaian data dilakukan di sini, sekali saja,
# supaya bagian lain tidak perlu memikirkan huruf besar atau kecil.
# ---------------------------------------------------------------
@st.cache_data(show_spinner="Membaca data...")
def baca_csv(file_bytes):
    """Hasilnya (data, pesan_error). Kalau ada masalah, data = None."""
    harian = pd.read_csv(io.BytesIO(file_bytes))

    kurang = [k for k in KOLOM_WAJIB if k not in harian.columns]
    if kurang:
        return None, (
            f"Kolom tidak ditemukan di CSV: {', '.join(kurang)}. "
            f"Kolom yang ada: {', '.join(harian.columns)}."
        )

    harian["tanggal"] = pd.to_datetime(harian["tanggal"], errors="coerce")
    harian["week"] = pd.to_numeric(harian["week"], errors="coerce")
    harian = harian.dropna(subset=["tanggal", "week", "kcu", "kantor"]).copy()
    if harian.empty:
        return None, "CSV tidak punya baris yang valid (tanggal, week, kcu, atau kantor kosong)."

    harian["week"] = harian["week"].astype(int)
    harian["kcu"] = harian["kcu"].astype(str).str.strip().str.upper()
    harian["kantor"] = harian["kantor"].astype(str).str.strip()
    for kolom_angka in ("cashless", "produksi"):
        harian[kolom_angka] = pd.to_numeric(harian[kolom_angka], errors="coerce").fillna(0)

    return harian, None


def daftar_kcu(harian):
    """KCU yang benar-benar ada di data, diurutkan sesuai URUTAN_KCU."""
    ada = harian["kcu"].unique().tolist()
    return sorted(ada, key=lambda k: (URUTAN_KCU.index(k) if k in URUTAN_KCU else len(URUTAN_KCU), k))


# ---------------------------------------------------------------
# 2. REKAP DATA
# Persen selalu dihitung dari total cashless dibagi total produksi.
# Produksi 0 menghasilkan persen kosong (NaN), bukan tak hingga.
# ---------------------------------------------------------------
def hitung_pct(d):
    d["pct"] = d["cashless"] / d["produksi"].where(d["produksi"] > 0)
    return d


def rekap_kantor(harian):
    d = harian.groupby(["week", "kcu", "kantor"], as_index=False).agg(
        mulai=("tanggal", "min"), selesai=("tanggal", "max"),
        cashless=("cashless", "sum"), produksi=("produksi", "sum"))
    return hitung_pct(d)


def rekap_kcu(kantor_week):
    d = kantor_week.groupby(["week", "kcu"], as_index=False).agg(
        mulai=("mulai", "min"), cashless=("cashless", "sum"), produksi=("produksi", "sum"))
    return hitung_pct(d)


def rekap_total(kantor_week):
    d = kantor_week.groupby("week", as_index=False).agg(
        mulai=("mulai", "min"), selesai=("selesai", "max"),
        cashless=("cashless", "sum"), produksi=("produksi", "sum"))
    return hitung_pct(d).sort_values("week").reset_index(drop=True)


# ---------------------------------------------------------------
# 3. GRAFIK (satu fungsi untuk ketiga grafik)
# warna=None  : satu garis (seluruh KCU)
# warna="kcu" : satu garis per KCU
# warna="kantor": satu garis per kantor
# ---------------------------------------------------------------
def grafik_garis(d, warna, ticks, tinggi=380):
    d = d.dropna(subset=["pct"]).copy()
    if d.empty:
        return None

    d["pct_tampil"] = d["pct"] * 100
    d["tanggal_label"] = d["mulai"].apply(format_tanggal)

    fig = px.line(
        d, x="week", y="pct_tampil", color=warna, markers=True,
        custom_data=["tanggal_label", "cashless", "produksi"],
        category_orders={"kcu": URUTAN_KCU},
        labels={"week": "Week", "pct_tampil": "% Performa Cashless", "kcu": "KCU", "kantor": "Kantor"},
    )

    nama = "%{fullData.name}" if warna else "Seluruh KCU"
    fig.update_traces(hovertemplate=(
        f"<b>{nama}</b><br>"
        "Week: %{x}<br>"
        "Tanggal: %{customdata[0]}<br>"
        "% Performa Cashless: %{y:.2f}%<br>"
        "Cashless: %{customdata[1]:,.0f}<br>"
        "Produksi: %{customdata[2]:,.0f}"
        "<extra></extra>"
    ))
    if warna is None:
        fig.update_traces(line=dict(color="#d62828", width=2), marker=dict(size=6))

    fig.update_layout(
        template="plotly", height=tinggi, margin=dict(l=20, r=20, t=30, b=40),
        hovermode="closest", showlegend=warna is not None,
        xaxis_title="Week", yaxis_title="% Performa Cashless",
        hoverlabel=dict(bgcolor="white", font_size=12, font_color="#222222"),
    )
    fig.update_xaxes(tickmode="array", tickvals=ticks, ticktext=[nama_week(w) for w in ticks])
    fig.update_yaxes(ticksuffix="%", showgrid=True, zeroline=False)
    return fig


def lebar_penuh(fungsi, *args, **kw):
    """Menyesuaikan parameter lebar untuk berbagai versi Streamlit."""
    for opsi in ({"width": "stretch"}, {"use_container_width": True}, {"use_column_width": True}):
        try:
            return fungsi(*args, **opsi, **kw)
        except Exception:
            continue
    return fungsi(*args, **kw)


def tampil_grafik(fig):
    if fig is None:
        st.info("Tidak ada data untuk ditampilkan pada pilihan ini.")
        return
    lebar_penuh(st.plotly_chart, fig, config={"displayModeBar": False})


# ---------------------------------------------------------------
# 4. TABEL DAN EXCEL
# ---------------------------------------------------------------
def tampil(d, kolom):
    """Menyiapkan tabel dengan nama kolom yang rapi."""
    out = d[kolom].copy()
    if "pct" in out:
        out["pct"] = (out["pct"] * 100).round(2)
    nama = {"kcu": "KCU", "kantor": "Kantor", "cashless": "Cashless",
            "produksi": "Produksi", "pct": "% Performa Cashless"}
    return out.rename(columns=nama).reset_index(drop=True)


def tampil_tabel(df, height=None):
    config = {}
    if "% Performa Cashless" in df:
        config["% Performa Cashless"] = st.column_config.NumberColumn(format="%.2f")
    kw = {"height": height} if height else {}
    lebar_penuh(st.dataframe, df, hide_index=True, column_config=config, **kw)


def buat_excel(ranking, week, kcu_pilih, semua_kcu):
    """Satu file Excel berisi peringkat, lengkap dengan periode dan KCU."""
    buf = io.BytesIO()
    nama_kcu = ", ".join(semua_kcu) if kcu_pilih == SEMUA_KCU else kcu_pilih

    with pd.ExcelWriter(buf, engine="openpyxl") as xw:
        ranking.to_excel(xw, sheet_name="Peringkat Kantor", index=False, startrow=4)
        ws = xw.sheets["Peringkat Kantor"]
        ws.cell(row=1, column=1, value="Peringkat Kantor berdasarkan % Performa Cashless")
        ws.cell(row=2, column=1, value=f"Periode: {nama_week(week)}")
        ws.cell(row=3, column=1, value=f"KCU: {nama_kcu}")
        for huruf, lebar in zip("ABCDEF", (10, 30, 25, 15, 15, 25)):
            ws.column_dimensions[huruf].width = lebar

    return buf.getvalue()


# ---------------------------------------------------------------
# 5. KOMPONEN TAMPILAN
# ---------------------------------------------------------------
CSS = """
<style>
.block-container, [data-testid="stMainBlockContainer"] {
    padding-top: 0 !important;
    padding-left: 2rem !important;
    padding-right: 2rem !important;
    padding-bottom: 3rem !important;
    max-width: 100% !important;
}
header[data-testid="stHeader"] { background: transparent; }
.banner {
    color: inherit;
    margin: 0;
    padding: 3rem 0 0 0;
    font-size: 3rem;
    font-weight: 700;
    letter-spacing: -0.01em;
    line-height: 1.2;
}
[data-testid="stMarkdownContainer"]:has(> .judul-seksi, > .kartu, > .keterangan, > hr) {
    margin-bottom: 0 !important;
}
.judul-seksi { font-size: 1.3rem; font-weight: 600; line-height: 1.4; margin: 0; }
hr.pemisah {
    margin: 1rem 0 !important;
    border: none;
    border-top: 1px solid rgba(127,127,127,0.35);
}
.keterangan { font-size: 0.8rem; opacity: 0.65; margin: 0; }
.kartu {
    background: rgba(127,127,127,0.08);
    border: 1px solid rgba(127,127,127,0.25);
    border-radius: 10px;
    padding: 12px 16px;
}
.kartu .label { font-size: 0.78rem; opacity: 0.7; }
.kartu .nilai { font-size: 1.5rem; font-weight: 600; line-height: 1.3; }
.kartu .nama { font-size: 1.25rem; font-weight: 600; line-height: 1.3; margin-top: 2px; }
.kartu .ket { font-size: 0.8rem; opacity: 0.7; margin-top: 2px; }
.kartu-week { padding: 16px 20px; }
.kartu-week .nilai { font-size: 2.2rem; font-weight: 700; line-height: 1.15; }
.kartu-tinggi { background: rgba(34,197,94,0.08); border-color: rgba(34,197,94,0.35); }
.kartu-rendah { background: rgba(239,68,68,0.08); border-color: rgba(239,68,68,0.35); }
.kartu-tinggi .label { color: #16a34a; opacity: 1; font-weight: 600; }
.kartu-rendah .label { color: #ef4444; opacity: 1; font-weight: 600; }
</style>
"""


def kolom(spec, **kw):
    try:
        return st.columns(spec, **kw)
    except TypeError:  # Streamlit lama belum punya vertical_alignment
        kw.pop("vertical_alignment", None)
        return st.columns(spec, **kw)


def judul(teks):
    st.markdown(f'<div class="judul-seksi">{teks}</div>', unsafe_allow_html=True)


def pemisah():
    st.markdown('<hr class="pemisah">', unsafe_allow_html=True)


def keterangan(teks):
    st.markdown(f'<div class="keterangan">{teks}</div>', unsafe_allow_html=True)


def baris_judul(teks, key, opsi):
    """Judul seksi di kiri, dropdown KCU di kanan."""
    a, b = kolom([3, 1], vertical_alignment="center")
    with a:
        judul(teks)
    return b.selectbox(
        "KCU", opsi, key=key,
        format_func=lambda x: x if x == SEMUA_KCU else f"KCU {x}",
        label_visibility="collapsed",
    )


def kartu_angka(parent, label, nilai):
    parent.markdown(
        f'<div class="kartu"><div class="label">{label}</div>'
        f'<div class="nilai">{nilai}</div></div>',
        unsafe_allow_html=True)


def kartu_peringkat(parent, label, baris, jenis):
    parent.markdown(
        f'<div class="kartu kartu-{jenis}"><div class="label">{label}</div>'
        f'<div class="nama">{baris["kantor"]} ({baris["pct"] * 100:.1f}%)</div>'
        f'<div class="ket">{baris["kcu"]}</div></div>',
        unsafe_allow_html=True)


# ---------------------------------------------------------------
# 6. DASHBOARD UTAMA
# ---------------------------------------------------------------
def tampilkan_dashboard(harian):
    kantor_w = rekap_kantor(harian)
    kcu_w = rekap_kcu(kantor_w)
    total_w = rekap_total(kantor_w)

    info_week = total_w.set_index("week")
    daftar_week = total_w["week"].tolist()
    semua_kcu = daftar_kcu(harian)
    opsi_kcu = [SEMUA_KCU] + semua_kcu

    st.markdown(CSS, unsafe_allow_html=True)
    st.markdown('<div class="banner">Dashboard Performa Tunai vs Cashless</div>', unsafe_allow_html=True)
    keterangan(f"Periode Data: {format_tanggal(harian['tanggal'].min())} sampai "
               f"{format_tanggal(harian['tanggal'].max())}")
    pemisah()

    # ---- Tren seluruh periode dan ringkasan week ----
    kiri, kanan = kolom([1, 1], gap="large")
    with kanan:
        _, pojok = kolom([1.6, 1])
        week = pojok.selectbox("Week", daftar_week, index=len(daftar_week) - 1,
                               format_func=nama_week, label_visibility="collapsed")
        w = info_week.loc[week]
        st.markdown(
            f'<div class="kartu kartu-week"><div class="nilai">Minggu ke-{int(week)}</div>'
            f'<div class="ket">{periode(w["mulai"], w["selesai"])}</div></div>',
            unsafe_allow_html=True)
        m1, m2, m3 = st.columns(3)
        kartu_angka(m1, "Cashless", f"{w['cashless']:,.0f}")
        kartu_angka(m2, "Produksi", f"{w['produksi']:,.0f}")
        kartu_angka(m3, "% Performa Cashless", f"{w['pct'] * 100:.2f}%")

    with kiri:
        judul("Tren % Performa Cashless Mingguan, seluruh periode")
        tampil_grafik(grafik_garis(total_w, warna=None, ticks=daftar_week[::2], tinggi=340))

    # ---- Tren beberapa week terakhir (mengikuti dropdown KCU) ----
    pemisah()
    pilih = baris_judul(
        f"Tren % Performa Cashless Mingguan, {JUMLAH_WEEK_GRAFIK} minggu terakhir",
        key="kcu_tren", opsi=opsi_kcu)

    daftar_tren = [x for x in daftar_week if x <= week][-JUMLAH_WEEK_GRAFIK:]
    if pilih == SEMUA_KCU:
        d = kcu_w[kcu_w["week"].isin(daftar_tren)]
        tampil_grafik(grafik_garis(d, warna="kcu", ticks=daftar_tren))
    else:
        d = kantor_w[(kantor_w["kcu"] == pilih) & (kantor_w["week"].isin(daftar_tren))]
        tampil_grafik(grafik_garis(d, warna="kantor", ticks=daftar_tren))

    # ---- Data kantor untuk week dan KCU yang dipilih ----
    r = kantor_w[kantor_w["week"] == week].dropna(subset=["pct"])
    if pilih != SEMUA_KCU:
        r = r[r["kcu"] == pilih]
    r = r.sort_values("pct", ascending=False).copy()

    if r.empty:
        st.info("Tidak ada data kantor untuk week dan KCU yang dipilih.")
        return

    r.insert(0, "Rank", range(1, len(r) + 1))
    ranking = tampil(r, ["Rank", "kantor", "kcu", "cashless", "produksi", "pct"])

    # ---- Top 3 dan Bottom 3 ----
    top = r.head(3)
    bottom = r.tail(3).iloc[::-1]
    kolom_tb = (["kcu"] if pilih == SEMUA_KCU else []) + ["kantor", "cashless", "produksi", "pct"]

    ka, ki = st.columns(2, gap="large")
    with ka:
        judul(f"Top 3 Kantor {pilih if pilih != SEMUA_KCU else SEMUA_KCU}")
        tampil_tabel(tampil(top, kolom_tb))
    with ki:
        judul(f"Bottom 3 Kantor {pilih if pilih != SEMUA_KCU else SEMUA_KCU}")
        tampil_tabel(tampil(bottom, kolom_tb))

    # ---- Peringkat lengkap ----
    st.divider()
    judul("Peringkat Kantor berdasarkan % Performa Cashless")
    c1, c2 = st.columns(2, gap="small")
    kartu_peringkat(c1, "Tertinggi", r.iloc[0], "tinggi")
    kartu_peringkat(c2, "Terendah", r.iloc[-1], "rendah")
    tampil_tabel(ranking, height=460)

    # ---- Download Excel ----
    st.sidebar.download_button(
        "Download Excel",
        buat_excel(ranking, week, pilih, semua_kcu),
        file_name=f"peringkat_cashless_week_{int(week)}.xlsx",
        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")

# ---------------------------------------------------------------
# 6B. UPLOAD DATA MINGGUAN
# Excel format lebar (kantor di baris, tanggal di kolom) diubah ke
# format panjang, dicek urutannya, lalu ditambahkan ke CSV cleaned.
# ---------------------------------------------------------------
def cari_file_data():
    """File data_weekly{N}_cleaned.csv dengan angka week terbesar."""
    kandidat = []
    for p in FOLDER_DATA.glob(POLA_FILE):
        m = re.fullmatch(r"data_weekly(\d+)_cleaned\.csv", p.name)
        if m:
            kandidat.append((int(m.group(1)), p))
    return max(kandidat)[1] if kandidat else None


def _ke_tanggal(v):
    if isinstance(v, (str, datetime)):
        return pd.to_datetime(v, errors="coerce").normalize()
    return pd.NaT


def baca_excel_mingguan(file_bytes):
    """Excel format lebar jadi tabel panjang. Kalau gagal dibaca, hasilnya None."""
    try:
        mentah = pd.read_excel(io.BytesIO(file_bytes), header=None, sheet_name=0)
    except Exception:
        return None

    # Cari baris header tanggal (minimal 3 sel yang terbaca sebagai tanggal)
    baris_tgl = None
    for i in range(min(10, len(mentah))):
        if mentah.iloc[i].apply(_ke_tanggal).notna().sum() >= 3:
            baris_tgl = i
            break
    if baris_tgl is None or len(mentah) < baris_tgl + 3:
        return None

    # Tanggal di-merge, jadi sel kosong diisi dari tanggal di sebelah kirinya
    tanggal = mentah.iloc[baris_tgl].apply(_ke_tanggal).ffill()
    sub = mentah.iloc[baris_tgl + 1].astype(str).str.lower()
    data = mentah.iloc[baris_tgl + 2:]
    data = data[data.iloc[:, 0].notna()]
    nama = data.iloc[:, 0].astype(str).str.strip().values

    potongan = []
    for tgl in sorted(set(tanggal.dropna())):
        idx = [i for i in range(len(tanggal)) if tanggal.iloc[i] == tgl]
        ic = next((i for i in idx if "cashless" in sub.iloc[i] and "%" not in sub.iloc[i]), None)
        ip = next((i for i in idx
                   if "produksi" in sub.iloc[i] and "cashless" not in sub.iloc[i]), None)
        if ic is None or ip is None:
            return None
        potongan.append(pd.DataFrame({
            "tanggal": tgl,
            "kantor": nama,
            "cashless": pd.to_numeric(data.iloc[:, ic], errors="coerce").fillna(0).values,
            "produksi": pd.to_numeric(data.iloc[:, ip], errors="coerce").fillna(0).values,
        }))
    return pd.concat(potongan, ignore_index=True) if potongan else None


def rapikan_angka(s):
    """Angka bulat disimpan sebagai int supaya di CSV tidak jadi 7.0"""
    s = pd.to_numeric(s, errors="coerce").fillna(0)
    return s.astype("int64") if (s % 1 == 0).all() else s


def tambah_data_mingguan(file_bytes, nama_excel):
    """Hasilnya (ok, pesan, daftar_peringatan)."""
    path_lama = cari_file_data()
    if path_lama is None:
        return False, "File data CSV tidak ditemukan di folder aplikasi.", []

    lama = pd.read_csv(path_lama)
    kurang = [k for k in KOLOM_WAJIB if k not in lama.columns]
    if kurang:
        return False, f"CSV cleaned kekurangan kolom: {', '.join(kurang)}.", []

    tgl_lama = pd.to_datetime(lama["tanggal"], errors="coerce")
    week_lama = pd.to_numeric(lama["week"], errors="coerce")
    terakhir = tgl_lama.max()
    week_terakhir = int(week_lama.max())

    baru = baca_excel_mingguan(file_bytes)
    if baru is None:
        return False, "Format Excel tidak sesuai template.", []

    # Cek 1: harus 7 tanggal berurutan
    daftar_tgl = sorted(baru["tanggal"].drop_duplicates())
    mulai, selesai = daftar_tgl[0], daftar_tgl[-1]
    berurutan = all((b - a).days == 1 for a, b in zip(daftar_tgl, daftar_tgl[1:]))
    if len(daftar_tgl) != JUMLAH_HARI or not berurutan:
        return False, (
            f"File harus berisi {JUMLAH_HARI} tanggal berurutan. "
            f"Yang terbaca: {len(daftar_tgl)} tanggal ({periode(mulai, selesai)})."
        ), []

    # Cek 2: tanggal sudah ada di CSV
    ada = set(tgl_lama.dropna())
    sudah = [t for t in daftar_tgl if t in ada]
    if len(sudah) == len(daftar_tgl):
        w = int(week_lama[tgl_lama == mulai].iloc[0])
        return False, (
            f"Data {periode(mulai, selesai)} sudah ada di sistem (Week {w}). "
            "Tidak ada yang ditambahkan."
        ), []
    if sudah:
        return False, (
            f"Sebagian tanggal sudah ada di sistem: {periode(sudah[0], sudah[-1])}. "
            "Upload dibatalkan. Cek kembali file Excel."
        ), []

    # Cek 3: tanggal pertama harus tepat sehari setelah tanggal terakhir CSV
    harapan = terakhir + timedelta(days=1)
    if mulai > harapan:
        return False, (
            f"Ada minggu yang terlewat. Data berikutnya harus mulai {format_tanggal(harapan)}."
        ), []
    if mulai != harapan:
        return False, (
            f"Tanggal tidak berurutan dengan data terakhir ({format_tanggal(terakhir)}). "
            f"Data berikutnya harus mulai {format_tanggal(harapan)}."
        ), []

    # Cek 4: kantor harus sudah ada di CSV (untuk mengambil KCU-nya)
    ref = lama[["kantor", "kcu"]].copy()
    ref["kantor"] = ref["kantor"].astype(str).str.strip()
    ref = ref.drop_duplicates("kantor", keep="last")
    peta = {k.lower(): (k, kcu) for k, kcu in zip(ref["kantor"], ref["kcu"])}

    baru["kunci"] = baru["kantor"].str.lower()
    belum = sorted(baru.loc[~baru["kunci"].isin(peta), "kantor"].unique())
    if belum:
        return False, (
            f"Kantor belum terdaftar di CSV: {', '.join(belum)}. Tambahkan dulu KCU-nya."
        ), []

    # Peringatan: kantor di week terakhir tapi tidak ada di Excel baru
    kantor_terakhir = set(
        lama.loc[week_lama == week_terakhir, "kantor"].astype(str).str.strip().str.lower())
    hilang = sorted(kantor_terakhir - set(baru["kunci"]))
    peringatan = []
    if hilang:
        nama_hilang = ", ".join(peta[k][0] for k in hilang if k in peta)
        peringatan.append(f"{len(hilang)} kantor tidak ada di file ini: {nama_hilang}.")

    # Susun baris baru dengan format yang sama seperti CSV cleaned
    week_baru = week_terakhir + 1
    baru["kcu"] = baru["kunci"].map(lambda k: peta[k][1])
    baru["kantor"] = baru["kunci"].map(lambda k: peta[k][0])
    baru["week"] = week_baru
    baru["tanggal"] = baru["tanggal"].dt.strftime("%Y-%m-%d")
    baru["cashless"] = rapikan_angka(baru["cashless"])
    baru["produksi"] = rapikan_angka(baru["produksi"])
    baru = baru[KOLOM_WAJIB]

    gabung = pd.concat([lama, baru], ignore_index=True)

    # Simpan ke file sementara dulu, lalu ganti nama, lalu hapus file lama
    path_baru = FOLDER_DATA / f"data_weekly{week_baru}_cleaned.csv"
    try:
        sementara = path_baru.with_suffix(".tmp")
        gabung.to_csv(sementara, index=False)
        sementara.replace(path_baru)
        if path_baru != path_lama:
            path_lama.unlink()
    except OSError as e:
        return False, f"Gagal menyimpan file: {e}", peringatan

    return True, (
        f"Berhasil menambahkan Week {week_baru} ({periode(mulai, selesai)}), "
        f"{baru['kantor'].nunique()} kantor dari file {nama_excel}. "
        f"File sekarang {path_baru.name}."
    ), peringatan

# ---------------------------------------------------------------
# 7. MAIN
# ---------------------------------------------------------------
def main():
    st.set_page_config(page_title="Rekap Cashless", layout="wide")

    file = st.sidebar.file_uploader("Upload data mingguan (Excel)", type=["xlsx"])

    # Hasil upload disimpan di session_state supaya tidak diproses ulang
    # setiap Streamlit rerun (kalau diproses ulang, hasilnya jadi "sudah ada").
    if file is None:
        st.session_state.pop("kunci_upload", None)
        st.session_state.pop("hasil_upload", None)
    else:
        isi = file.getvalue()
        kunci = hashlib.md5(isi).hexdigest()
        if st.session_state.get("kunci_upload") != kunci:
            st.session_state["kunci_upload"] = kunci
            st.session_state["hasil_upload"] = tambah_data_mingguan(isi, file.name)

    hasil = st.session_state.get("hasil_upload")
    if hasil:
        ok, pesan_upload, peringatan = hasil
        if ok:
            st.sidebar.success(pesan_upload)
        else:
            st.sidebar.error(pesan_upload)
        for p in peringatan:
            st.sidebar.warning(p)

    # Dashboard selalu membaca CSV terbaru, termasuk yang baru saja diupdate
    path_data = cari_file_data()
    if path_data is None:
        st.error(f"File {POLA_FILE} tidak ditemukan di folder: {FOLDER_DATA}")
        return

    harian, pesan_csv = baca_csv(path_data.read_bytes())
    if pesan_csv:
        st.error(pesan_csv)
        return

    st.sidebar.caption(f"Sumber data:\\\n{path_data.name}")
    tampilkan_dashboard(harian)

if __name__ == "__main__":
    main()