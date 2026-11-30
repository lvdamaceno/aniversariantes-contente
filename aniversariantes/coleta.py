"""Coleta os aniversariantes do mês na Sankhya (usada pelo cron e pelo botão do RH)."""

from __future__ import annotations

import logging
import os
from pathlib import Path

from .sankhya import SITUACOES_ATIVAS_PADRAO, Funcionario, SankhyaClient, aniversariantes_do_mes, foto_arquivo_local

RAIZ = Path(__file__).resolve().parent.parent
log = logging.getLogger("aniversariantes")


def env(nome: str, padrao: str | None = None, obrigatorio: bool = False) -> str:
    valor = os.getenv(nome, padrao)
    if obrigatorio and not valor:
        raise SystemExit(f"Variável de ambiente obrigatória ausente: {nome}")
    return valor or ""


def mostrar_fotos() -> bool:
    return env("MOSTRAR_FOTOS", "true").lower() in {"1", "true", "sim", "s", "yes"}


def coletar(mes: int) -> list[Funcionario]:
    central = env("SANKHYA_PROXY_URL")
    cliente = SankhyaClient(
        base_url=env("SANKHYA_BASE_URL", "https://api.sankhya.com.br"),
        client_id=env("SANKHYA_CLIENT_ID", obrigatorio=not central),
        client_secret=env("SANKHYA_CLIENT_SECRET", obrigatorio=not central),
        x_token=env("SANKHYA_X_TOKEN", obrigatorio=not central),
        central_url=central,
        central_chave=env("SANKHYA_PROXY_CHAVE", obrigatorio=bool(central)),
    )
    cod_emp = env("SANKHYA_CODIGO_EMPRESA")
    situacoes = {s.strip() for s in env("SITUACOES_ATIVAS").split(",") if s.strip()} or SITUACOES_ATIVAS_PADRAO
    funcionarios = cliente.listar_funcionarios(int(cod_emp) if cod_emp else None, situacoes)
    aniversariantes = aniversariantes_do_mes(funcionarios, mes, situacoes)
    fantasia = cliente.nomes_fantasia({f.codigo_empresa for f in aniversariantes})
    for f in aniversariantes:
        f.empresa = fantasia.get(f.codigo_empresa) or f.empresa

    if mostrar_fotos():
        fotos = cliente.buscar_fotos([(f.codigo_empresa, f.codigo) for f in aniversariantes])
        pasta = RAIZ / "fotos"
        com_foto = 0
        for f in aniversariantes:
            f.foto = foto_arquivo_local(pasta, f.codigo_empresa, f.codigo) or fotos.get((f.codigo_empresa, f.codigo))
            com_foto += bool(f.foto)
        log.info("Fotos encontradas: %d de %d", com_foto, len(aniversariantes))
    return aniversariantes
