"""
etl/enade_cursos.py
Gera etl/enade_cursos.csv: os codigos dos cursos de Farmacia com Conceito Enade, a partir
da planilha do CPC publicada pelo INEP.

Uso:
    python etl/enade_cursos.py --cpc caminho/CPC_2023.xlsx

A lista alimenta `vagas_avaliadas` (ingestao_observatorio_nacional.py), que e a soma das
VAGAS desses cursos no Censo. Ate 2026-12-07 o campo era digitado em qualidade_uf.csv e
guardava o numero de CONCLUINTES PARTICIPANTES do exame, dividido por vagas no IAF.

Curso listado sem Conceito Enade (0 ou 1 participante em 2023) nao conta como avaliado.
"""
import argparse
import unicodedata
from pathlib import Path

import pandas as pd

SAIDA = Path(__file__).with_name("enade_cursos.csv")


def norm(texto):
    sem_acento = unicodedata.normalize("NFKD", str(texto)).encode("ascii", "ignore").decode()
    return " ".join(sem_acento.upper().split())


def main():
    ap = argparse.ArgumentParser(description="Gera etl/enade_cursos.csv")
    ap.add_argument("--cpc", required=True, help="Planilha CPC_AAAA.xlsx do INEP")
    ap.add_argument("--area", default="FARMACIA", help="Area de avaliacao na planilha")
    a = ap.parse_args()

    df = pd.read_excel(a.cpc, sheet_name=0, dtype=str)
    df.columns = [norm(c) for c in df.columns]
    df = df[df["AREA DE AVALIACAO"].map(norm) == norm(a.area)]
    conceito = pd.to_numeric(df["CONCEITO ENADE (CONTINUO)"].str.replace(",", "."), errors="coerce")
    df = df[conceito.notna()]
    if df.empty:
        raise SystemExit(f"[ERRO] Nenhum curso de {a.area} com Conceito Enade na planilha.")

    saida = pd.DataFrame({"CO_CURSO": df["CODIGO DO CURSO"].str.strip(),
                          "UF": df["SIGLA DA UF"].str.strip()})
    saida = saida.sort_values(["UF", "CO_CURSO"])
    saida.to_csv(SAIDA, sep=";", index=False, lineterminator="\r\n")
    print(f"[OK] {SAIDA.name}: {len(saida)} cursos com Conceito Enade.")


if __name__ == "__main__":
    main()
