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


def build_comparison_plot_png(df_target, df_ref, ref_name, r_val):
    fig, ax = plt.subplots(figsize=(7.5, 3.6), dpi=150)

    ax.plot(
        df_target["nm"],
        df_target["abs_norm"],
        label="Amostra Alvo (Norm.)",
        color="black",
        linewidth=1.8,
    )
    ax.plot(
        df_ref["nm"],
        df_ref["abs_norm"],
        label=f"Referência: {ref_name} (Norm.)",
        color="#1f77b4",
        linestyle="--",
        linewidth=1.5,
    )

    ax.set_title(f"Amostra vs. {ref_name} | r = {r_val:.4f}", fontsize=10)
    ax.set_xlabel("Comprimento de onda (nm)", fontsize=9)
    ax.set_ylabel("Intensidade Normalizada (0 - 1)", fontsize=9)
    ax.grid(True, linestyle=":", alpha=0.5)
    ax.legend(fontsize=8, loc="best")
    plt.tight_layout()

    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=150)
    plt.close(fig)
    buf.seek(0)
    return buf.getvalue()


def generate_pdf(results_df, target_name, user_comments, plot_images):
    pdf = FPDF()
    pdf.set_auto_page_break(auto=True, margin=15)
    pdf.add_page()

    pdf.set_font("Arial", "B", 16)
    pdf.cell(190, 10, "IFES - Instituto Federal do Espirito Santo", ln=True, align="C")
    pdf.set_font("Arial", "I", 12)
    pdf.cell(190, 10, "Relatorio de Analise Espectroscopica UV-Vis", ln=True, align="C")
    pdf.set_font("Arial", size=10)
    pdf.ln(6)
    pdf.cell(100, 7, f"Data: {datetime.now().strftime('%d/%m/%Y %H:%M:%S')}", ln=True)
    pdf.cell(100, 7, f"Amostra: {target_name}", ln=True)
    pdf.ln(6)

    pdf.set_font("Arial", "B", 11)
    pdf.set_fill_color(230, 230, 230)
    pdf.cell(65, 10, "Referencia", border=1, fill=True)
    pdf.cell(40, 10, "Janela (nm)", border=1, fill=True)
    pdf.cell(30, 10, "Correlacao", border=1, fill=True)
    pdf.cell(35, 10, "Dif. Max (Norm)", border=1, fill=True)
    pdf.cell(20, 10, "LogEps", border=1, fill=True)
    pdf.ln()

    pdf.set_font("Arial", size=10)
    for _, row in results_df.iterrows():
        pdf.cell(65, 10, str(row["Arquivo"])[:32], border=1)
        pdf.cell(40, 10, str(row["Janela (nm)"]), border=1)
        pdf.cell(30, 10, str(row["Correlação"]), border=1)
        pdf.cell(35, 10, str(row["Dif. Máx (Norm)"]), border=1)
        pdf.cell(20, 10, str(row["Conv. Log ε"]), border=1)
        pdf.ln()

    if plot_images:
        pdf.ln(8)
        pdf.set_font("Arial", "B", 12)
        pdf.cell(
            190,
            10,
            "Comparativo Espectral Normalizado: Amostra vs. Referencia",
            ln=True,
            align="C",
        )
        pdf.ln(2)

        for img_bytes in plot_images:
            with tempfile.NamedTemporaryFile(delete=False, suffix=".png") as tmp:
                tmp.write(img_bytes)
                tmp_path = tmp.name

            try:
                if pdf.get_y() > 195:
                    pdf.add_page()
                pdf.image(tmp_path, x=15, w=180)
                pdf.ln(4)
            finally:
                if os.path.exists(tmp_path):
                    os.remove(tmp_path)

    if user_comments:
        pdf.ln(6)
        pdf.set_font("Arial", "B", 12)
        pdf.cell(190, 10, "Conclusoes:", ln=True)
        pdf.set_font("Arial", size=11)
        pdf.multi_cell(190, 8, user_comments)

    pdf.ln(10)
    pdf.set_font("Arial", "B", 10)
    pdf.cell(190, 10, "Instituicao: IFES", align="C", ln=True)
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
        plot_images = []

        fig = go.Figure()
        fig.add_trace(
            go.Scatter(
                x=df_target_full["nm"],
                y=df_target_full["abs_norm"],
                name=f"AMOSTRA ({target_file.name})",
                line=dict(width=3, color="black"),
            )
        )

        for ref_file in reference_files:
            if file_md5(ref_file) == target_hash:
                st.warning(
                    f"⚠️ O arquivo '{ref_file.name}' é idêntico à Amostra Alvo e foi ignorado."
                )
                continue

            df_ref, converted_log_eps = load_data(
                ref_file, auto_convert_log_eps=True
            )
            df_ref["abs_norm"] = normalize_min_max(df_ref["abs"])

            if converted_log_eps:
                st.info(
                    f"🔄 '{ref_file.name}' convertido de log ε para escala linear e normalizado (0–1)."
                )

            threshold_norm = threshold_pct / 100.0
            active_ref = df_ref[df_ref["abs_norm"] > threshold_norm]

            if not active_ref.empty:
                nm_min, nm_max = active_ref["nm"].min(), active_ref["nm"].max()
                mask_target = (df_target_full["nm"] >= nm_min) & (
                    df_target_full["nm"] <= nm_max
                )
                df_target_window = df_target_full[mask_target]

                if len(df_target_window) >= 3:
                    f_interp = interp1d(
                        df_ref["nm"],
                        df_ref["abs_norm"],
                        bounds_error=False,
                        fill_value=0,
                    )
                    abs_ref_aligned = f_interp(df_target_window["nm"])
                    diff_max = float(
                        np.max(
                            np.abs(
                                df_target_window["abs_norm"].values - abs_ref_aligned
                            )
                        )
                    )

                    if (
                        np.std(df_target_window["abs_norm"]) > 0
                        and np.std(abs_ref_aligned) > 0
                    ):
                        correlation = float(
                            np.corrcoef(
                                df_target_window["abs_norm"], abs_ref_aligned
                            )[0, 1]
                        )
                    else:
                        correlation = np.nan

                    results.append(
                        {
                            "Arquivo": ref_file.name,
                            "Janela (nm)": f"{int(nm_min)}-{int(nm_max)}",
                            "Correlação": round(correlation, 4)
                            if not np.isnan(correlation)
                            else None,
                            "Dif. Máx (Norm)": round(diff_max, 4),
                            "Conv. Log ε": "Sim" if converted_log_eps else "Não",
                        }
                    )

                    if not np.isnan(correlation):
                        img_png = build_comparison_plot_png(
                            df_target_full,
                            df_ref,
                            ref_file.name,
                            correlation,
                        )
                        plot_images.append(img_png)

                    fig.add_trace(
                        go.Scatter(
                            x=df_ref["nm"],
                            y=df_ref["abs_norm"],
                            name=f"Ref: {ref_file.name}"
                            + (" (10^log ε)" if converted_log_eps else ""),
                            opacity=0.65,
                        )
                    )

        col1, col2 = st.columns([2, 1])
        if results:
            res_df = pd.DataFrame(results).sort_values(
                by="Correlação", ascending=False, na_position="last"
            )
        else:
            res_df = pd.DataFrame(
                columns=[
                    "Arquivo",
                    "Janela (nm)",
                    "Correlação",
                    "Dif. Máx (Norm)",
                    "Conv. Log ε",
                ]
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
                pdf_bytes = generate_pdf(
                    res_df, target_file.name, user_notes, plot_images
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
