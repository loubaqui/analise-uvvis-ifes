import io
from datetime import datetime

import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st
from fpdf import FPDF
from scipy.interpolate import interp1d

# Configuração inicial da página Web no Streamlit (deve ser o primeiro comando Streamlit)
st.set_page_config(page_title="IC Física - IFES", layout="wide")


# ==============================================================================
# 1. FUNÇÃO DE TRATAMENTO E CARREGAMENTO DOS DADOS CSV
# ==============================================================================
def load_data(file):
    """
    Lê o arquivo CSV enviado, trata encoding, converte números decimais
    e retorna um DataFrame com as colunas 'nm' (comprimento de onda) e 'abs' (absorbância).
    """
    try:
        # Lê os bytes brutos do arquivo em memória
        content = file.read()
        
        # Tenta decodificar o arquivo como UTF-8; se falhar, tenta ISO-8859-1 (comum em SOs em PT-BR)
        try:
            decoded_content = content.decode("utf-8")
        except UnicodeDecodeError:
            decoded_content = content.decode("iso-8859-1")

        # Lê o CSV detectando automaticamente o separador (vírgula, ponto e vírgula, tabulação)
        df = pd.read_csv(
            io.StringIO(decoded_content), sep=None, engine="python"
        )
        
        # Seleciona apenas as duas primeiras colunas (espera-se: comprimento de onda e absorbância)
        df = df.iloc[:, [0, 1]]
        df.columns = ["nm", "abs"]

        # Trata separadores decimais (substitui vírgulas por pontos) e converte para tipo numérico
        for col in ["nm", "abs"]:
            if df[col].dtype == "object":
                df[col] = df[col].astype(str).str.replace(",", ".")
            df[col] = pd.to_numeric(df[col], errors="coerce")

        # Remove linhas que apresentem valores nulos após a conversão
        df = df.dropna()
        return df

    except Exception as e:
        raise Exception(f"Erro ao processar {file.name}: {e}")


# ==============================================================================
# 2. FUNÇÃO DE GERAÇÃO DO RELATÓRIO PDF
# ==============================================================================
def generate_pdf(results_df, target_name, user_comments, fig_plotly):
    """
    Exporta os resultados numéricos e a imagem do gráfico Plotly
    para um documento PDF estilizado via biblioteca FPDF.
    """
    pdf = FPDF()
    pdf.add_page()

    # --- Cabeçalho Institucional ---
    pdf.set_font("Arial", "B", 16)
    pdf.cell(
        190,
        10,
        "IFES - Instituto Federal do Espírito Santo",
        ln=True,
        align="C",
    )
    pdf.set_font("Arial", "I", 11)
    pdf.cell(
        190,
        10,
        "Relatorio de Iniciação Científica - Física",
        ln=True,
        align="C",
    )

    # --- Metadados da Análise ---
    pdf.set_font("Arial", size=10)
    pdf.ln(5)
    pdf.cell(
        100,
        7,
        f"Data: {datetime.now().strftime('%d/%m/%Y %H:%M:%S')}",
        ln=True,
    )
    pdf.cell(100, 7, f"Amostra Analisada: {target_name}", ln=True)
    pdf.ln(5)

    # --- Inserção da Imagem do Gráfico ---
    # Renderiza o gráfico do Plotly para formato de imagem PNG em memória em vez de salvar no disco
    img_bytes = fig_plotly.to_image(format="png", width=800, height=450)
    img_stream = io.BytesIO(img_bytes)

    # Desenha a imagem dentro do PDF (posição x=15, y=50, largura=180mm)
    pdf.image(img_stream, x=15, y=50, w=180)
    pdf.ln(95)  # Espaçamento vertical para que a tabela não sobreponha o gráfico

    # --- Tabela de Resultados (Cabeçalho) ---
    pdf.set_font("Arial", "B", 11)
    pdf.set_fill_color(230, 230, 230)  # Fundo cinza claro para os títulos
    pdf.cell(80, 10, "Referência", border=1, fill=True)
    pdf.cell(55, 10, "Janela (nm)", border=1, fill=True)
    pdf.cell(45, 10, "Correlacao (r)", border=1, fill=True)
    pdf.ln()

    # --- Tabela de Resultados (Linhas) ---
    pdf.set_font("Arial", size=10)
    for _, row in results_df.iterrows():
        pdf.cell(80, 10, str(row["Arquivo"])[:40], border=1)
        pdf.cell(55, 10, str(row["Janela (nm)"]), border=1)
        pdf.cell(45, 10, str(row["Correlação"]), border=1)
        pdf.ln()

    # --- Seção de Notas do Pesquisador (Opcional) ---
    if user_comments:
        pdf.ln(5)
        pdf.set_font("Arial", "B", 11)
        pdf.cell(190, 10, "Observações:", ln=True)
        pdf.set_font("Arial", size=10)
        pdf.multi_cell(190, 7, user_comments)

    # --- Rodapé ---
    pdf.ln(10)
    pdf.set_font("Arial", "B", 10)
    pdf.cell(190, 10, "Instituição: IFES", align="C", ln=True)

    # Retorna os bytes do PDF gerado para download no browser
    return bytes(pdf.output())


# ==============================================================================
# 3. INTERFACE DO USUÁRIO E FLUXO PRINCIPAL (STREAMLIT)
# ==============================================================================
st.title("🧪 Analisador UV-Vis IFES")

# --- Painel Lateral (Sidebar) para Uploads e Parâmetros ---
st.sidebar.header("1. Dados")
target_file = st.sidebar.file_uploader("Amostra Alvo", type=["csv"])
reference_files = st.sidebar.file_uploader(
    "Referências", type=["csv"], accept_multiple_files=True
)

# Filtro para ignorar ruídos/absorbâncias muito baixas nas amostras de referência
threshold = st.sidebar.slider("Limiar de Atividade", 0.0, 0.1, 0.01)

# Campo de texto para o usuário incluir anotações manuais no relatório
user_notes = st.sidebar.text_area("Notas do Pesquisador:")

# --- Processamento dos Arquivos (Executado apenas quando os dados são fornecidos) ---
if target_file and reference_files:
    try:
        # Carrega os dados da amostra alvo principal
        df_target_full = load_data(target_file)
        results = []
        fig = go.Figure()

        # Adiciona a curva da amostra principal ao gráfico Plotly
        fig.add_trace(
            go.Scatter(
                x=df_target_full["nm"],
                y=df_target_full["abs"],
                name="AMOSTRA",
                line=dict(width=3, color="black"),
            )
        )

        # --- Comparação de Cada Referência com a Amostra Alvo ---
        for ref_file in reference_files:
            df_ref = load_data(ref_file)
            
            # Filtra a faixa de comprimento de onda onde a referência tem absorbância > limiar
            active_ref = df_ref[df_ref["abs"] > threshold]

            if not active_ref.empty:
                # Define a janela do espectro de análise (limite mínimo e máximo de nm)
                nm_min, nm_max = (
                    active_ref["nm"].min(),
                    active_ref["nm"].max(),
                )
                
                # Recorta a amostra alvo para bater com a mesma janela de comprimento de onda da referência
                mask_target = (df_target_full["nm"] >= nm_min) & (
                    df_target_full["nm"] <= nm_max
                )
                df_target_window = df_target_full[mask_target]

                if not df_target_window.empty:
                    # Interpola a curva de referência para alinhar exatamente os mesmos pontos de 'nm' da amostra
                    f_interp = interp1d(
                        df_ref["nm"],
                        df_ref["abs"],
                        bounds_error=False,
                        fill_value=0,
                    )
                    abs_ref_aligned = f_interp(df_target_window["nm"])

                    # Calcula a Correlação de Pearson entre o espectro da amostra e da referência
                    correlation = np.corrcoef(
                        df_target_window["abs"], abs_ref_aligned
                    )[0, 1]

                    # Armazena os resultados numéricos
                    results.append({
                        "Arquivo": ref_file.name,
                        "Janela (nm)": f"{int(nm_min)}-{int(nm_max)}",
                        "Correlação": round(correlation, 4),
                    })
                    
                    # Adiciona a linha do espectro de referência ao gráfico
                    fig.add_trace(
                        go.Scatter(
                            x=df_ref["nm"],
                            y=df_ref["abs"],
                            name=f"Ref: {ref_file.name}",
                            opacity=0.6,
                        )
                    )

        # Ajustes de visualização do gráfico Plotly
        fig.update_layout(
            xaxis_title="Comprimento de Onda (nm)",
            yaxis_title="Absorbância",
            template="plotly_white",
            legend=dict(orientation="h", y=-0.2),
        )

        # --- Exibição na Tela Principal ---
        col1, col2 = st.columns([2, 1])
        res_df = pd.DataFrame(results).sort_values(
            by="Correlação", ascending=False
        )

        # Coluna da esquerda: Exibe o gráfico interativo
        with col1:
            st.plotly_chart(fig, use_container_width=True)

        # Coluna da direita: Exibe a tabela ordenada e o botão de PDF
        with col2:
            st.subheader("Análise")
            st.dataframe(res_df, use_container_width=True, hide_index=True)
            
            if not res_df.empty:
                st.divider()
                # Botão para geração e download do arquivo PDF
                with st.spinner("Gerando PDF com gráfico..."):
                    pdf_bytes = generate_pdf(
                        res_df, target_file.name, user_notes, fig
                    )
                    st.download_button(
                        "Baixar Relatório Completo (PDF)",
                        data=pdf_bytes,
                        file_name="relatório_correlação.pdf",
                        mime="application/pdf",
                        use_container_width=True,
                    )

    except Exception as e:
        st.error(f"Erro no processamento: {e}")

else:
    # Mensagem exibida enquanto o usuário ainda não enviou os arquivos CSV
    st.info("Aguardando arquivos para gerar análise e gráfico...")
