"""
ingestao_observatorio_nacional.py
Lê microdados do Censo da Educação Superior (INEP) — arquivo de CADASTRO DE CURSOS —
e agrega por UF os indicadores estruturais do observatório:
  vagas_total, vagas_capital, municipios_total, municipios_oferta, municipios_deserto,
  n_ies, HHI, CR2, CR10 e vagas_avaliadas (vagas dos cursos listados em enade_cursos.csv).

Saída: observatorio_nacional_dados.json

Uso:
    # listar colunas disponíveis no CSV (diagnóstico):
    python ingestao_observatorio_nacional.py --csv MICRODADOS_CADASTRO_CURSOS_2023.CSV --listar-colunas

    # ingestão padrão:
    python ingestao_observatorio_nacional.py --csv MICRODADOS_CADASTRO_CURSOS_2023.CSV --curso "FARMÁCIA"

    # especificar coluna de vagas manualmente (se o script reclamar):
    python ingestao_observatorio_nacional.py --csv MICRODADOS_CADASTRO_CURSOS_2023.CSV \
        --curso "FARMÁCIA" --vagas-col QT_VG_TOTAL

Referência de capitais por UF (IBGE):
"""

import argparse
import json
import sys
from pathlib import Path
import math

try:
    import pandas as pd
except ImportError:
    sys.exit("Instale pandas: pip install pandas")

# Capitais por UF (código IBGE dos municípios)
CAPITAIS = {
    "AC": "Rio Branco",       "AL": "Maceió",          "AM": "Manaus",
    "AP": "Macapá",           "BA": "Salvador",         "CE": "Fortaleza",
    "DF": "Brasília",         "ES": "Vitória",          "GO": "Goiânia",
    "MA": "São Luís",         "MG": "Belo Horizonte",   "MS": "Campo Grande",
    "MT": "Cuiabá",           "PA": "Belém",            "PB": "João Pessoa",
    "PE": "Recife",           "PI": "Teresina",         "PR": "Curitiba",
    "RJ": "Rio de Janeiro",   "RN": "Natal",            "RO": "Porto Velho",
    "RR": "Boa Vista",        "RS": "Porto Alegre",     "SC": "Florianópolis",
    "SE": "Aracaju",          "SP": "São Paulo",        "TO": "Palmas",
}

# Número oficial de municípios por UF (IBGE 2023) — soma = 5570
MUN_TOTAL_UF = {
    "AC": 22,  "AL": 102, "AM": 62,  "AP": 16,  "BA": 417, "CE": 184,
    "DF": 1,   "ES": 78,  "GO": 246, "MA": 217, "MG": 853, "MS": 79,
    "MT": 142, "PA": 144, "PB": 223, "PE": 185, "PI": 224, "PR": 399,
    "RJ": 92,  "RN": 167, "RO": 52,  "RR": 15,  "RS": 497, "SC": 295,
    "SE": 75,  "SP": 645, "TO": 139,
}

# Nomes alternativos de capitais para normalização no CSV
CAPITAIS_NORM = {uf: nome.upper() for uf, nome in CAPITAIS.items()}


def normalizar_nome(nome):
    import unicodedata
    s = unicodedata.normalize("NFD", str(nome).upper())
    return "".join(c for c in s if unicodedata.category(c) != "Mn")


def detectar_coluna_vagas(df, candidatas=None):
    if candidatas is None:
        candidatas = [
            "QT_VG_TOTAL", "QT_VAGAS_AUTORIZADAS", "QT_VG_TOTAL_DIURNO",
            "NU_VAGAS_ANUAIS", "QT_VAGAS",
        ]
    for col in candidatas:
        if col in df.columns:
            return col
    # busca parcial
    for col in df.columns:
        if "VG" in col.upper() or "VAGA" in col.upper():
            return col
    return None


def detectar_coluna_municipio(df):
    for col in ["NO_MUNICIPIO", "NO_MUNICIPIO_CURSO", "NM_MUNICIPIO", "NO_MUN"]:
        if col in df.columns:
            return col
    for col in df.columns:
        if "MUNIC" in col.upper() and "NO" in col.upper():
            return col
    return None


def detectar_coluna_curso(df):
    # NO_CINE_ROTULO é a classificação CINE padronizada — preferida sobre o nome livre
    for col in ["NO_CINE_ROTULO", "NO_CURSO", "DS_NOME_CURSO", "NM_CURSO"]:
        if col in df.columns:
            return col
    return None


def calcular_hhi(vagas_por_ies):
    """HHI = Σ(s_i²) onde s_i = fatia de vagas da IES i."""
    total = sum(vagas_por_ies.values())
    if total == 0:
        return None
    return round(sum((v / total) ** 2 for v in vagas_por_ies.values()), 4)


def calcular_cr(vagas_por_ies, n):
    """CR_n = soma das n maiores fatias."""
    total = sum(vagas_por_ies.values())
    if total == 0 or not vagas_por_ies:
        return None
    top = sorted(vagas_por_ies.values(), reverse=True)[:n]
    return round(sum(top) / total, 4)


def main():
    parser = argparse.ArgumentParser(description="Ingestão Censo INEP → observatorio_nacional_dados.json")
    parser.add_argument("--csv", required=True, help="Caminho do MICRODADOS_CADASTRO_CURSOS_AAAA.CSV")
    parser.add_argument("--curso", default="FARMÁCIA", help="Nome do curso a filtrar (default: FARMÁCIA)")
    parser.add_argument("--vagas-col", dest="vagas_col", default=None, help="Coluna de vagas (auto-detectada se omitida)")
    parser.add_argument("--saida", default="observatorio_nacional_dados.json")
    parser.add_argument("--listar-colunas", action="store_true", help="Lista colunas do CSV e sai")
    parser.add_argument("--uf-col", default=None, help="Coluna de UF (auto-detectada se omitida)")
    parser.add_argument("--ies-col", default=None, help="Coluna de código IES (auto-detectada se omitida)")
    parser.add_argument("--enade-cursos", default=str(Path(__file__).with_name("enade_cursos.csv")),
                        help="Cursos com Conceito Enade (gerado por etl/enade_cursos.py)")
    args = parser.parse_args()

    print(f"[INFO] Lendo {args.csv} ...")
    df = pd.read_csv(args.csv, sep=";", encoding="latin-1", dtype=str, low_memory=False)
    print(f"[INFO] {len(df)} linhas, {len(df.columns)} colunas.")

    if args.listar_colunas:
        for c in sorted(df.columns):
            print(f"  {c}")
        sys.exit(0)

    # --- detectar colunas ---
    col_curso = detectar_coluna_curso(df)
    if col_curso is None:
        sys.exit("Não encontrei coluna de nome do curso. Use --listar-colunas para inspecionar.")

    col_uf = args.uf_col or next(
        (c for c in ["SG_UF", "CO_UF", "SG_UF_IES", "UF_CURSO"] if c in df.columns), None
    )
    if col_uf is None:
        sys.exit("Não encontrei coluna de UF. Use --uf-col.")

    col_mun = detectar_coluna_municipio(df)
    if col_mun is None:
        sys.exit("Não encontrei coluna de município. Use --listar-colunas.")

    col_vagas = args.vagas_col or detectar_coluna_vagas(df)
    if col_vagas is None:
        sys.exit("Não encontrei coluna de vagas. Use --vagas-col NOME_DA_COLUNA.")

    col_ies = args.ies_col or next(
        (c for c in ["CO_IES", "NU_IES", "CO_ENTIDADE"] if c in df.columns), None
    )

    print(f"[INFO] Usando: curso={col_curso}, UF={col_uf}, mun={col_mun}, vagas={col_vagas}, IES={col_ies}")

    if "CO_CURSO" not in df.columns:
        sys.exit("Não encontrei CO_CURSO: sem ele não há como somar as vagas dos cursos avaliados.")
    avaliados = set(pd.read_csv(args.enade_cursos, sep=";", dtype=str)["CO_CURSO"])

    # --- filtrar curso ---
    curso_norm = normalizar_nome(args.curso)
    mask = df[col_curso].apply(lambda x: normalizar_nome(str(x))).str.contains(curso_norm, na=False)
    df = df[mask].copy()
    df[col_vagas] = pd.to_numeric(df[col_vagas], errors="coerce").fillna(0).astype(int)

    # SITUACAO DO CURSO: coluna que so existe de 2025 em diante.
    #
    # VAGA de curso em extincao nao e capacidade: e oferta que a regulacao
    # encerrou. Sem esta separacao, `vagas_total` somava os dois e a serie por
    # UF passou a discordar do publicado (SP: 26.515 contra 26.745) — foi assim
    # que a divergencia apareceu.
    #
    # Municipio com oferta, deserto e IES tambem sao capacidade (decisao do
    # mantenedor em 2026-12-07): contam so curso EM ATIVIDADE, porque dizem onde
    # se pode ingressar. Com os polos de EaD em extincao dentro, o site afirmava
    # 2.008 municipios com oferta quando eram 610. Quem so tem curso em extincao
    # sai em `municipios_so_extincao`; os estudantes continuam nas matriculas.
    #
    # A ausencia da coluna vira "tudo em atividade", que e o que as edicoes
    # anteriores a 2025 significavam: elas nao distinguiam situacao.
    if "TP_SITUACAO" in df.columns:
        situacao = df["TP_SITUACAO"].astype(str).str.strip().replace("", "1")
    else:
        situacao = pd.Series("1", index=df.index)
    df["_ATIVO"] = situacao == "1"
    print(f"[INFO] {len(df)} registros de {args.curso} encontrados.")

    if len(df) == 0:
        sys.exit("Nenhum registro encontrado. Verifique --curso e a codificação do arquivo.")

    # --- detectar coluna de capital (flag nativo do Censo INEP) ---
    col_capital = "IN_CAPITAL" if "IN_CAPITAL" in df.columns else None

    # --- agregar por UF ---
    resultado = {}
    for uf, grp in df.groupby(col_uf):
        uf = str(uf).strip().upper()
        if uf not in MUN_TOTAL_UF:
            continue  # ignora UFs inválidas

        ativos = grp[grp["_ATIVO"]]
        vagas_total = int(ativos[col_vagas].sum())
        vagas_em_extincao = int(grp[~grp["_ATIVO"]][col_vagas].sum())
        muns = ativos[col_mun].apply(normalizar_nome).unique().tolist()
        so_extincao = set(grp[col_mun].apply(normalizar_nome)) - set(muns)

        # VAGAS dos cursos avaliados, no mesmo recorte de `vagas_total`: o IAF divide
        # uma pela outra. Nenhum curso avaliado no Censo -> None, nunca zero.
        vagas_avaliadas = None
        if grp["CO_CURSO"].isin(avaliados).any():
            vagas_avaliadas = int(ativos[ativos["CO_CURSO"].isin(avaliados)][col_vagas].sum())

        # usa flag IN_CAPITAL se disponível, senão match por nome
        if col_capital:
            vagas_capital = int(ativos[ativos[col_capital] == "1"][col_vagas].sum())
        else:
            capital_norm = normalizar_nome(CAPITAIS.get(uf, ""))
            vagas_capital = int(
                ativos[ativos[col_mun].apply(normalizar_nome) == capital_norm][col_vagas].sum()
            )
        mun_com_oferta = len(muns)
        mun_total = MUN_TOTAL_UF[uf]
        mun_deserto = mun_total - mun_com_oferta

        # concentração por IES
        # `n_ies` e concentracao sao sobre CAPACIDADE: medir o mercado incluindo
        # oferta que a regulacao encerrou descreve um mercado que nao existe mais.
        # `ies_codigos` permite contar instituicoes distintas no pais: somar o
        # `n_ies` das UFs conta a mesma instituicao uma vez por estado.
        vagas_ativas_por_ies = {}
        if col_ies:
            for ies, sub in grp.groupby(col_ies):
                vagas_ativas_por_ies[str(ies)] = int(sub[sub["_ATIVO"]][col_vagas].sum())
        ies_codigos = sorted(ativos[col_ies].dropna().astype(str).unique()) if col_ies else []
        n_ies = len(ies_codigos)
        hhi = calcular_hhi(vagas_ativas_por_ies) if vagas_ativas_por_ies else None
        cr2 = calcular_cr(vagas_ativas_por_ies, 2) if vagas_ativas_por_ies else None
        cr10 = calcular_cr(vagas_ativas_por_ies, 10) if vagas_ativas_por_ies else None

        resultado[uf] = {
            "vagas_total": vagas_total,
            # Fora da capacidade, publicada ao lado dela.
            "vagas_em_extincao": vagas_em_extincao,
            "vagas_capital": vagas_capital,
            "vagas_avaliadas": vagas_avaliadas,
            "municipios_total": mun_total,
            "municipios_oferta": mun_com_oferta,
            "municipios_deserto": mun_deserto,
            "municipios_com_oferta_lista": sorted(muns),
            "n_ies": n_ies,
            "ies_codigos": ies_codigos,
            "municipios_so_extincao": len(so_extincao),
            "HHI": hhi,
            "CR2": cr2,
            "CR10": cr10,
        }

    # --- CHECK: soma de municípios ---
    soma = sum(v["municipios_total"] for v in resultado.values())
    ufs_presentes = len(resultado)
    soma_esperada = sum(MUN_TOTAL_UF[uf] for uf in resultado)
    print(f"[CHECK] UFs encontradas: {ufs_presentes}. Soma municípios: {soma} (referência parcial: {soma_esperada})")
    if ufs_presentes == 27:
        print(f"[CHECK] Soma total 27 UFs: {soma} (esperado: 5570)")

    with open(args.saida, "w", encoding="utf-8") as f:
        json.dump(resultado, f, ensure_ascii=False, indent=2)
    print(f"[OK] {args.saida} gerado com {len(resultado)} UFs.")


if __name__ == "__main__":
    main()
