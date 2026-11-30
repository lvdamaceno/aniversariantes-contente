"""Rotina mensal: coleta na Sankhya, grava o mês no banco, gera o PDF e envia o e-mail ao RH."""

from __future__ import annotations

import logging

from .coleta import RAIZ, coletar, env, mostrar_fotos
from .db import Banco
from .email_sender import enviar_email
from .pdf import MESES, gerar_pdf
from .sankhya import Funcionario

log = logging.getLogger("aniversariantes")


def rodar_mensal(
    ano: int,
    mes: int,
    aniversariantes: list[Funcionario] | None = None,
    destinatarios: list[str] | None = None,
    enviar: bool = True,
    banco: Banco | None = None,
    token: str | None = None,
    assunto_prefixo: str = "",
) -> None:
    """destinatarios=None usa EMAIL_DESTINATARIOS. Com banco, grava o mês e usa o link dele no e-mail;
    sem banco, só põe o link se `token` for informado."""
    if aniversariantes is None:
        aniversariantes = coletar(mes)

    if banco:
        token = banco.salvar_mes(ano, mes, aniversariantes)
        log.info("Mês salvo no banco")
    log.info("%d aniversariante(s) ativos em %s/%s", len(aniversariantes), mes, ano)

    url_publica = env("PUBLIC_URL").rstrip("/")
    pdf = gerar_pdf(
        aniversariantes, ano, mes, RAIZ / "saida" / f"aniversariantes-{ano}-{mes:02d}.pdf",
        env("NOME_EMPRESA", "Casa Contente"), mostrar_fotos(),
        url_mural=f"{url_publica}/m/{token}" if token and url_publica else None,   # QR code do mural no fim do PDF
    )
    log.info("PDF gerado: %s", pdf)
    if not enviar:
        return

    if destinatarios is None:
        destinatarios = [d.strip() for d in env("EMAIL_DESTINATARIOS", obrigatorio=True).split(",") if d.strip()]
    mes_txt = f"{MESES[mes - 1].lower()} de {ano}"
    paragrafos = [
        "Bom dia, prezados.",
        f"Segue em anexo a relação dos aniversariantes do mês de {mes_txt}.",
        *([f"Mural interativo para compartilhar com a equipe (com recados de felicitação): {url_publica}/m/{token}"]
          if token and url_publica else []),
        "Aproveitamos a oportunidade para celebrar mais um ano de vida dos nossos colegas "
        "e desejar a todos muita saúde, sucesso e felicidade.",
    ]
    message_id = enviar_email(
        regiao=env("AWS_REGION") or env("AWS_DEFAULT_REGION", "us-east-2"),
        remetente=env("EMAIL_REMETENTE", obrigatorio=True),
        configuration_set=env("SES_CONFIGURATION_SET") or None,
        destinatarios=destinatarios,
        assunto=f"{assunto_prefixo}Aniversariantes do mês de {mes_txt}",
        corpo_texto="\n\n".join(paragrafos),
        corpo_html="".join(f"<p>{p}</p>" for p in paragrafos),
        anexo=pdf,
    )
    log.info("E-mail enviado via SES para %s (MessageId %s)", ", ".join(destinatarios), message_id)
