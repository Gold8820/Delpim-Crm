"""Gera clientes/regioes_cep.py a partir da tabela oficial de regiões por CEP.

Uso:  python scripts/gerar_regioes_cep.py [caminho_do_csv]
      (padrão: dados/base_cep_regioes_bairros_atendidos.csv)

O CSV tem as colunas CEP_PREFIXO_5, REGIAO_DA_PLANILHA e BAIRROS_ATENDIDOS. Os nomes são copiados exatamente
como estão. Prefixos consecutivos com a mesma região e os mesmos bairros viram uma faixa (o módulo fica pequeno).
Uma linha com faixa escrita ("08200 a 08299") vale para os prefixos da faixa que não têm linha própria.
"""
from __future__ import annotations

import csv
import re
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
PADRAO = RAIZ / "dados" / "base_cep_regioes_bairros_atendidos.csv"
SAIDA = RAIZ / "clientes" / "regioes_cep.py"


def ler(caminho: Path) -> dict[int, tuple[str, str]]:
    with open(caminho, encoding="utf-8-sig", newline="") as f:
        linhas = list(csv.DictReader(f))
    exigidas = {"CEP_PREFIXO_5", "REGIAO_DA_PLANILHA", "BAIRROS_ATENDIDOS"}
    if not linhas or not exigidas <= set(linhas[0]):
        raise SystemExit(f"O CSV precisa das colunas {sorted(exigidas)}.")
    proprios: dict[int, tuple[str, str]] = {}
    faixas: list[tuple[int, int, tuple[str, str]]] = []
    for n, l in enumerate(linhas, 2):
        prefixo = l["CEP_PREFIXO_5"].strip()
        valor = (l["REGIAO_DA_PLANILHA"].strip(), l["BAIRROS_ATENDIDOS"].strip())
        if not valor[0]:
            raise SystemExit(f"Linha {n}: região vazia.")
        if re.fullmatch(r"\d{5}", prefixo):
            if int(prefixo) in proprios and proprios[int(prefixo)] != valor:
                raise SystemExit(f"Linha {n}: prefixo {prefixo} repetido com outra região.")
            proprios[int(prefixo)] = valor
        elif (m := re.fullmatch(r"(\d{5})\s*a\s*(\d{5})", prefixo)):
            faixas.append((int(m.group(1)), int(m.group(2)), valor))
        else:
            raise SystemExit(f"Linha {n}: prefixo inválido “{prefixo}”.")
    tabela = dict(proprios)
    for ini, fim, valor in faixas:
        for p in range(ini, fim + 1):
            tabela.setdefault(p, valor)
    return tabela


def gerar(tabela: dict[int, tuple[str, str]]) -> str:
    regioes = sorted({v[0] for v in tabela.values()})
    bairros = sorted({v[1] for v in tabela.values()})
    ri = {r: i for i, r in enumerate(regioes)}
    bi = {b: i for i, b in enumerate(bairros)}
    faixas: list[list[int]] = []
    for p in sorted(tabela):
        r, b = ri[tabela[p][0]], bi[tabela[p][1]]
        if faixas and faixas[-1][1] == p - 1 and faixas[-1][2:] == [r, b]:
            faixas[-1][1] = p
        else:
            faixas.append([p, p, r, b])
    out = ['"""Tabela oficial de regiões por CEP (gerada por scripts/gerar_regioes_cep.py; não editar à mão).',
           "",
           "Fonte: dados/base_cep_regioes_bairros_atendidos.csv (CEP_PREFIXO_5, REGIAO_DA_PLANILHA, BAIRROS_ATENDIDOS).",
           f"{len(tabela)} prefixos de CEP, {len(regioes)} regiões. FAIXAS = (primeiro prefixo, último prefixo,",
           'índice em REGIOES, índice em BAIRROS), em ordem crescente."""', "",
           f"TOTAL_PREFIXOS = {len(tabela)}", "", "REGIOES = ("]
    out += [f"    {r!r}," for r in regioes]
    out += [")", "", "BAIRROS = ("]
    out += [f"    {b!r}," for b in bairros]
    out += [")", "", "FAIXAS = ("]
    out += [f"    ({a}, {z}, {r}, {b})," for a, z, r, b in faixas]
    out += [")", ""]
    return "\n".join(out)


if __name__ == "__main__":
    origem = Path(sys.argv[1]) if len(sys.argv) > 1 else PADRAO
    tabela = ler(origem)
    SAIDA.write_text(gerar(tabela), encoding="utf-8", newline="\n")
    print(f"{SAIDA.relative_to(RAIZ)}: {len(tabela)} prefixos")
