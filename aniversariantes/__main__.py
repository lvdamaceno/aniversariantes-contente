"""Envia o PDF dos aniversariantes do mês para o RH.

Uso:
    python -m aniversariantes                 # envia os aniversariantes do mês atual (agendado todo dia 1º)
    python -m aniversariantes --mes 12 --ano 2026 --sem-email   # só gera o PDF
    python -m aniversariantes --exemplo --sem-email             # PDF com dados fictícios (sem Sankhya)
    python -m aniversariantes --para voce@empresa.com.br         # teste: envia o PDF real só para esse e-mail
"""

from __future__ import annotations

import argparse
import logging
import os
from datetime import date, datetime
from zoneinfo import ZoneInfo

from dotenv import load_dotenv

from .coleta import RAIZ, env
from .db import Banco
from .job import rodar_mensal
from .sankhya import Funcionario

log = logging.getLogger("aniversariantes")


def dados_exemplo(mes: int) -> list[Funcionario]:
    nomes = [
        (3, "Ana Paula Ferreira", "Analista Financeiro", "Financeiro"),
        (7, "Bruno Henrique Costa", "Vendedor", "Comercial"),
        (12, "Carla Souza Lima", "Coordenadora", "Recursos Humanos"),
        (12, "Diego Martins", "Auxiliar de Logística", "Logística"),
        (18, "Eduarda Ribeiro Alves", "Designer", "Marketing"),
        (21, "Fernando Oliveira", "Desenvolvedor", "TI"),
        (25, "Gabriela Nunes", "Assistente Administrativa", "Administrativo"),
        (29, "Heitor dos Santos Pereira", "Supervisor de Loja", "Varejo"),
    ]
    return [
        Funcionario(1, i, n, date(1990, mes, d), dep, cargo, ["CASA CONTENTE - MATRIZ", "CASA CONTENTE - PEDREIRA"][i % 2])
        for i, (d, n, cargo, dep) in enumerate(nomes, start=1)
    ]


def main() -> int:
    load_dotenv(RAIZ / ".env")
    logging.basicConfig(level=env("LOG_LEVEL", "INFO"), format="%(asctime)s %(levelname)s %(message)s")
    for ruidoso in ("fontTools", "weasyprint"):
        logging.getLogger(ruidoso).setLevel(logging.WARNING)

    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--mes", type=int)
    ap.add_argument("--ano", type=int)
    ap.add_argument("--sem-email", action="store_true", help="apenas gera o PDF")
    ap.add_argument("--para", action="append", metavar="EMAIL", help="envia somente para este e-mail (teste); pode repetir")
    ap.add_argument("--exemplo", action="store_true", help="usa dados fictícios (não acessa a Sankhya)")
    args = ap.parse_args()

    hoje = datetime.now(ZoneInfo(env("TZ_EMPRESA", "America/Sao_Paulo"))).date()
    ano = args.ano or hoje.year
    mes = args.mes or hoje.month

    if args.para:
        destinatarios = [d.strip() for d in args.para if d.strip()]
        log.info("Modo teste: enviando apenas para %s", ", ".join(destinatarios))
    else:
        destinatarios = None
    rodar_mensal(
        ano, mes,
        aniversariantes=dados_exemplo(mes) if args.exemplo else None,
        destinatarios=destinatarios,
        enviar=not args.sem_email,
        banco=Banco() if (not args.exemplo and os.getenv("DATABASE_URL")) else None,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
