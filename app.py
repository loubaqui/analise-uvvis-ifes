import streamlit as st
import pandas as pd
import numpy as np
import plotly.graph_objects as go
import matplotlib.pyplot as plt
from scipy.interpolate import interp1d
import io
import tempfile
import os
from fpdf import FPDF
from datetime import datetime

st.set_page_config(page_title="Relatório UV-Vis IFES", layout="wide")


def load_data(file):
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
        return df
    except Exception as e:
        raise Exception(f"Erro ao processar {file.name}: {e}")


def build_comparison_plot_png(df_target, df_ref, ref_name, nm_min, nm_max, r_val):
    fig, ax = plt.subplots(figsize=(7.5, 3.8), dpi=150)

    ax.plot(
        df_target["nm"],
        df_target["abs"],
        label="Amostra Alvo",
        color="black",
        linewidth=1.8,
    )
    ax.plot(
        df_ref["nm"],
        df_ref["abs"],
        label=f"Referência: {ref_name}",
        color="#1f77b4",
        linestyle="--",
        linewidth=1.5,
    )
    ax.axvspan(nm_min, nm_max, color="#ff7f0e", alpha=0.15, label=f"Janela ({int(nm_min)}-{int(nm_max)} nm)")

    ax.set_title(f"Amostra vs. {ref_name} | r = {r_val:.4f}", fontsize=10)
    ax.set_xlabel("Comprimento de onda (nm)", fontsize=9)
    ax.set_ylabel("Absorbância (Abs)", fontsize=9)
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
    pdf.ln(8)
    pdf.cell(100, 7, f"Data: {datetime.now().strftime('%d/%m/%Y %H:%M:%S')}", ln=True)
    pdf.cell(100, 7, f"Amostra: {target_name}", ln=True)
    pdf.ln(8)

    pdf.set_font("Arial", "B", 11)
    pdf.set_fill_color(230, 230, 230)
    pdf.cell(80, 10, "Referencia", border=1, fill=True)
    pdf.cell(55, 10, "Janela (nm)", border=1, fill=True)
    pdf.cell(45, 10, "Correlacao (r)", border=1, fill=True)
    pdf.ln()

    pdf.set_font("Arial", size=10)
    for _, row in results_df.iterrows():
        pdf.cell(80, 10, str(row["Arquivo"])[:40], border=1)
        pdf.cell(55, 10, str(row["Janela (nm)"]), border=1)
        pdf.cell(45, 10, str(row["Correlação"]), border=1)
        pdf.ln()

    if user_comments:
        pdf.ln(8)
        pdf.set_font("Arial", "B", 12)
        pdf.cell(190, 10, "Conclusoes:", ln=True)
        pdf.set_font("Arial", size=11)
        pdf.multi_cell(190, 8, user_comments)

    for img_bytes in plot_images:
        pdf.add_page()
        pdf.set_font("Arial", "B", 12)
        pdf.cell(190, 10, "Comparativo Espectral: Amostra vs. Referencia", ln=True, align="C")
        pdf.ln(4)

        with tempfile.NamedTemporaryFile(delete=False, suffix=".png") as tmp:
            tmp.write(img_bytes)
            tmp_path = tmp.name

        try:
            pdf.image(tmp_path, x=10, w=190)
        finally:
            if os.path.exists(tmp_path):
                os.remove(tmp_path)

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
threshold = st.sidebar.slider("Limiar de Atividade", 0.0, 0.1, 0.01)
user_notes = st.sidebar.text_area("Notas do Relatório:")

if target_file and reference_files:
    try:
        df_target_full = load_data(target_file)
        results = []
        plot_images = []

        fig = go.Figure()
        fig.add_trace(
            go.Scatter(
                x=df_target_full["nm"],
                y=df_target_full["abs"],
                name="AMOSTRA",
                line=dict(width=3, color="black"),
            )
        )

        for ref_file in reference_files:
            df_ref = load_data(ref_file)
            active_ref = df_ref[df_ref["abs"] > threshold]
            if not active_ref.empty:
                nm_min, nm_max = active_ref["nm"].min(), active_ref["nm"].max()
                mask_target = (df_target_full["nm"] >= nm_min) & (
                    df_target_full["nm"] <= nm_max
                )
                df_target_window = df_target_full[mask_target]

                if len(df_target_window) >= 3:
                    f_interp = interp1d(
                        df_ref["nm"], df_ref["abs"], bounds_error=False, fill_value=0
                    )
                    abs_ref_aligned = f_interp(df_target_window["nm"])

                    if (
                        np.std(df_target_window["abs"]) > 0
                        and np.std(abs_ref_aligned) > 0
                    ):
                        correlation = float(
                            np.corrcoef(df_target_window["abs"], abs_ref_aligned)[0, 1]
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
                        }
                    )

                    if not np.isnan(correlation):
                        img_png = build_comparison_plot_png(
                            df_target_full,
                            df_ref,
                            ref_file.name,
                            nm_min,
                            nm_max,
                            correlation,
                        )
                        plot_images.append(img_png)

                    fig.add_trace(
                        go.Scatter(
                            x=df_ref["nm"],
                            y=df_ref["abs"],
                            name=f"Ref: {ref_file.name}",
                            opacity=0.5,
                            visible="legendonly",
                        )
                    )

        col1, col2 = st.columns([2, 1])
        if results:
            res_df = pd.DataFrame(results).sort_values(
                by="Correlação", ascending=False, na_position="last"
            )
        else:
            res_df = pd.DataFrame(columns=["Arquivo", "Janela (nm)", "Correlação"])

        with col1:
            fig.update_layout(xaxis_title="nm", yaxis_title="Abs", hovermode="x unified")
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
