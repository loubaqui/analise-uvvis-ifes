import hashlib
import io
import os
import tempfile
from datetime import datetime

from fpdf import FPDF
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import plotly.graph_objects as go
from scipy.interpolate import interp1d
import streamlit as st

st.set_page_config(page_title="Relatório UV-Vis IFES", layout="wide")


def file_md5(file):
    file.seek(0)
    h = hashlib.md5(file.read()).hexdigest()
    file.seek(0)
    return h


def is_log_epsilon_series(series):
    if series.empty:
        return False
    min_val = float(series.min())
    max_val = float(series.max())
    median_val = float(series.median())
    q10_val = float(series.quantile(0.10))
    return (
        q10_val >= 0.8
        and min_val >= 0.0
        and max_val <= 7.5
        and 1.5 <= median_val <= 6.5
        and (max_val - min_val) <= 6.5
    )


def normalize_min_max(series):
    s_min = float(series.min())
    s_max = float(series.max())
    if s_max - s_min == 0:
        return series * 0.0
    return (series - s_min) / (s_max - s_min)


def load_data(file, auto_convert_log_eps=False):
    try:
        file.seek(0)
        content = file.read()
        try:
            decoded_content = content.decode("utf-8")
        except UnicodeDecodeError:
            decoded_content = content.decode("iso-8859-1")

        df = pd.read_csv(io.StringIO(decoded_content), sep=None, engine="python")
        df = df.iloc[:, [0, 1]].copy()
        df.columns = ["nm", "abs"]

        for col in ["nm", "abs"]:
            df[col] = (
                df[col]
                .astype(str)
                .str.replace(",", ".", regex=False)
                .str.strip()
            )
            df[col] = pd.to_numeric(df[col], errors="coerce")

        df = df.dropna().sort_values(by="nm").reset_index(drop=True)

        converted_log_eps = False
        if auto_convert_log_eps and is_log_epsilon_series(df["abs"]):
            df["abs"] = np.power(10.0, df["abs"])
            converted_log_eps = True

        return df, converted_log_eps
    except Exception as e:
        raise Exception(f"Erro ao processar {file.name}: {e}")


def align_max_wavelength(df_target, df_ref):
    # Desloca o comprimento de onda da referência para que seu valor máximo coincida
    # com o comprimento de onda máximo da amostra alvo.
    nm_target_max = float(df_target["nm"].max())
    nm_ref_max = float(df_ref["nm"].max())
    shift = nm_target_max - nm_ref_max
    df_ref_shifted = df_ref.copy()
    df_ref_shifted["nm"] = df_ref_shifted["nm"] + shift
    return df_ref_shifted


def build_single_plot_png(df_target, aligned_refs):
    fig, ax = plt.subplots(figsize=(7.5, 3.6), dpi=150)

    ax.plot(
        df_target["nm"],
        df_target["abs_norm"],
        label="Amostra",
        color="black",
        linewidth=1.8,
    )

    for ref_name, df_ref_aligned in aligned_refs:
        ax.plot(
            df_ref_aligned["nm"],
            df_ref_aligned["abs_norm"],
            label=ref_name,
            linestyle="--",
            linewidth=1.4,
        )

    ax.set_title("Comparativo Espectral", fontsize=10)
    ax.set_xlabel("Comprimento de onda (nm)", fontsize=9)
    ax.set_ylabel("Intensidade Normalizada", fontsize=9)
    ax.grid(True, linestyle=":", alpha=0.5)
    ax.legend(fontsize=8, loc="best")
    plt.tight_layout()

    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=150)
    plt.close(fig)
    buf.seek(0)
    return buf.getvalue()


def generate_pdf(results_df, target_name, user_comments, plot_png):
    pdf = FPDF()
    pdf.set_auto_page_break(auto=True, margin=15)
    pdf.add_page()

    pdf.set_font("Arial", "B", 15)
    pdf.cell(190, 9, "IFES - Relatorio UV-Vis", ln=True, align="C")
    pdf.set_font("Arial", size=10)
    pdf.ln(4)
    pdf.cell(190, 6, f"Amostra: {target_name}", ln=True)
    pdf.ln(4)

    pdf.set_font("Arial", "B", 10)
    pdf.set_fill_color(230, 230, 230)
    pdf.cell(90, 8, "Amostra / Referencia", border=1, fill=True)
    pdf.cell(50, 8, "Correlacao (r)", border=1, fill=True)
    pdf.cell(50, 8, "Porcentagem (%)", border=1, fill=True)
    pdf.ln()

    pdf.set_font("Arial", size=10)
    for _, row in results_df.iterrows():
        pdf.cell(90, 8, str(row["Amostra"])[:45], border=1)
        pdf.cell(50, 8, str(row["Correlação (r)"]), border=1)
        pdf.cell(50, 8, str(row["Porcentagem (%)"]), border=1)
        pdf.ln()

    if plot_png:
        pdf.ln(6)
        with tempfile.NamedTemporaryFile(delete=False, suffix=".png") as tmp:
            tmp.write(plot_png)
            tmp_path = tmp.name

        try:
            if pdf.get_y() > 185:
                pdf.add_page()
            pdf.image(tmp_path, x=15, w=180)
        finally:
            if os.path.exists(tmp_path):
                os.remove(tmp_path)

    if user_comments:
        pdf.ln(6)
        pdf.set_font("Arial", "B", 11)
        pdf.cell(190, 8, "Notas:", ln=True)
        pdf.set_font("Arial", size=10)
        pdf.multi_cell(190, 7, user_comments)

    return bytes(pdf.output())


st.title("🧪 Analisador UV-Vis | IFES")
st.sidebar.header("1. Upload")
target_file = st.sidebar.file_uploader("Amostra Alvo", type=["csv"])
reference_files = st.sidebar.file_uploader(
    "Referências", type=["csv"], accept_multiple_files=True
)
threshold_pct = st.sidebar.slider(
    "Limiar de Atividade (% do pico da referência)", 0, 50, 5
)
user_notes = st.sidebar.text_area("Notas do Relatório:")

if target_file and reference_files:
    try:
        target_hash = file_md5(target_file)
        df_target_full, _ = load_data(target_file, auto_convert_log_eps=False)
        df_target_full["abs_norm"] = normalize_min_max(df_target_full["abs"])

        results = []
        aligned_refs = []

        fig = go.Figure()
        fig.add_trace(
            go.Scatter(
                x=df_target_full["nm"],
                y=df_target_full["abs_norm"],
                name=f"Amostra ({target_file.name})",
                line=dict(width=3, color="black"),
            )
        )

        threshold_norm = threshold_pct / 100.0

        for ref_file in reference_files:
            if file_md5(ref_file) == target_hash:
                st.warning(
                    f"⚠️ O arquivo '{ref_file.name}' é idêntico à Amostra Alvo e foi ignorado."
                )
                continue

            df_ref_raw, _ = load_data(ref_file, auto_convert_log_eps=True)
            df_ref_aligned = align_max_wavelength(df_target_full, df_ref_raw)
            df_ref_aligned["abs_norm"] = normalize_min_max(df_ref_aligned["abs"])

            active_ref = df_ref_aligned[df_ref_aligned["abs_norm"] > threshold_norm]
            if not active_ref.empty:
                nm_min, nm_max = active_ref["nm"].min(), active_ref["nm"].max()
                mask_target = (df_target_full["nm"] >= nm_min) & (
                    df_target_full["nm"] <= nm_max
                )
                df_target_window = df_target_full[mask_target]

                if len(df_target_window) >= 3:
                    f_interp = interp1d(
                        df_ref_aligned["nm"],
                        df_ref_aligned["abs_norm"],
                        bounds_error=False,
                        fill_value=0,
                    )
                    abs_ref_interp = f_interp(df_target_window["nm"])

                    if (
                        np.std(df_target_window["abs_norm"]) > 0
                        and np.std(abs_ref_interp) > 0
                    ):
                        r_val = float(
                            np.corrcoef(df_target_window["abs_norm"], abs_ref_interp)[
                                0, 1
                            ]
                        )
                        pct_val = max(0.0, min(100.0, r_val * 100.0))
                        results.append(
                            {
                                "Amostra": ref_file.name,
                                "Correlação (r)": round(r_val, 4),
                                "Porcentagem (%)": round(pct_val, 2),
                            }
                        )
                        aligned_refs.append((ref_file.name, df_ref_aligned))

                        fig.add_trace(
                            go.Scatter(
                                x=df_ref_aligned["nm"],
                                y=df_ref_aligned["abs_norm"],
                                name=ref_file.name,
                                opacity=0.75,
                            )
                        )

        col1, col2 = st.columns([2, 1])
        if results:
            res_df = pd.DataFrame(results).sort_values(
                by="Correlação (r)", ascending=False
            )
        else:
            res_df = pd.DataFrame(
                columns=["Amostra", "Correlação (r)", "Porcentagem (%)"]
            )

        with col1:
            fig.update_layout(
                xaxis_title="nm",
                yaxis_title="Intensidade Normalizada (0 - 1)",
                hovermode="x unified",
            )
            st.plotly_chart(fig, use_container_width=True)

        with col2:
            st.subheader("Resultados")
            st.dataframe(res_df, use_container_width=True, hide_index=True)
            if not res_df.empty:
                plot_png = build_single_plot_png(df_target_full, aligned_refs)
                pdf_bytes = generate_pdf(
                    res_df, target_file.name, user_notes, plot_png
                )
                st.download_button(
                    "Baixar Relatório IFES (PDF)",
                    data=pdf_bytes,
                    file_name="relatorio_ifes.pdf",
                    mime="application/pdf",
                    use_container_width=True,
                )
    except Exception as e:
        st.error(f"Erro: {e}")
