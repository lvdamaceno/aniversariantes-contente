"""Mural de aniversariantes (público, por link secreto) + área do RH (senha)."""

from __future__ import annotations

import hashlib
import logging
import random
import re
import secrets
import tempfile
import threading
import time
from contextlib import asynccontextmanager
from collections import defaultdict, deque
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from dotenv import load_dotenv
from fastapi import FastAPI, Form, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from starlette.middleware.sessions import SessionMiddleware

from ..coleta import RAIZ, coletar, env, mostrar_fotos
from ..db import Banco, pessoas_para_pdf
from ..job import rodar_mensal
from ..pdf import MESES, gerar_pdf, nome_curto

load_dotenv(RAIZ / ".env")
log = logging.getLogger("aniversariantes.web")

QUI = Path(__file__).resolve().parent
@asynccontextmanager
async def ciclo_de_vida(_app):
    if env("AGENDADOR", "true").lower() == "true":
        threading.Thread(target=agendador, daemon=True, name="agendador").start()
    yield


app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None, lifespan=ciclo_de_vida)
app.add_middleware(
    SessionMiddleware,
    secret_key=env("SESSION_SECRET", obrigatorio=True),
    same_site="strict",
    https_only=env("COOKIE_SEGURO", "true").lower() == "true",
    max_age=60 * 60 * 12,
)
app.mount("/static/fonts", StaticFiles(directory=RAIZ / "templates" / "fonts"), name="fonts")
app.mount("/static", StaticFiles(directory=RAIZ / "templates"), name="static")
templates = Jinja2Templates(directory=QUI / "templates")
templates.env.globals["MESES"] = MESES
templates.env.filters["curto"] = nome_curto
templates.env.globals["url_base"] = lambda request: env("PUBLIC_URL").rstrip("/") or str(request.base_url).rstrip("/")
_banco: Banco | None = None


def banco() -> Banco:
    global _banco
    if _banco is None:
        _banco = Banco()
    return _banco


HORA_ENVIO = int(env("HORA_ENVIO", "8"))


def agendador():
    """Envio mensal: dia 1º, a partir das 08:00 (horário da empresa). Se o serviço estava fora do ar, envia
    assim que voltar, no próprio dia 1º. Só roda com uma instância; o banco evita envio duplicado."""
    ultima_tentativa = 0.0
    while True:
        try:
            agora = datetime.now(ZoneInfo(env("TZ_EMPRESA", "America/Sao_Paulo")))
            if (agora.day == 1 and agora.hour >= HORA_ENVIO and not banco().envio_feito(agora.year, agora.month)
                    and time.time() - ultima_tentativa > 1800):
                ultima_tentativa = time.time()
                log.info("Iniciando envio mensal %s/%s", agora.month, agora.year)
                rodar_mensal(agora.year, agora.month, banco=banco())
                banco().marcar_envio(agora.year, agora.month)
        except BaseException:  # noqa: BLE001 - tenta de novo em 30 min
            log.exception("Falha no envio mensal")
        time.sleep(60)


def hoje() -> tuple[int, int]:
    d = datetime.now(ZoneInfo(env("TZ_EMPRESA", "America/Sao_Paulo")))
    return d.year, d.month


# ---- limitador simples (em memória; suficiente para uma instância) ----
_tentativas: dict[str, deque] = defaultdict(deque)


def limitado(chave: str, maximo: int, janela: int) -> bool:
    agora = time.time()
    fila = _tentativas[chave]
    while fila and fila[0] < agora - janela:
        fila.popleft()
    if len(fila) >= maximo:
        return True
    fila.append(agora)
    return False


def ip(request: Request) -> str:
    return (request.headers.get("x-forwarded-for") or request.client.host or "?").split(",")[0].strip()


ITERACOES_SENHA = 200_000


def hash_senha(senha: str) -> str:
    sal = secrets.token_bytes(16)
    h = hashlib.pbkdf2_hmac("sha256", senha.encode(), sal, ITERACOES_SENHA)
    return f"pbkdf2${ITERACOES_SENHA}${sal.hex()}${h.hex()}"


def confere_senha(senha: str) -> bool:
    """Senha trocada pelo painel (guardada com hash no banco); sem ela, vale a variável ADMIN_SENHA."""
    guardada = banco().config("senha_hash")
    if not guardada:
        return secrets.compare_digest(senha.encode(), env("ADMIN_SENHA", obrigatorio=True).encode())
    _, iteracoes, sal, esperado = guardada.split("$")
    h = hashlib.pbkdf2_hmac("sha256", senha.encode(), bytes.fromhex(sal), int(iteracoes))
    return secrets.compare_digest(h.hex(), esperado)


def versao_senha() -> str:
    return banco().config("senha_versao") or ""


def logado(request: Request) -> bool:
    # a sessão guarda a "versão" da senha: ao trocar a senha, as outras sessões abertas deixam de valer
    return bool(request.session.get("rh")) and request.session.get("v", "") == versao_senha()


def exigir_rh(request: Request):
    if not logado(request):
        raise HTTPException(status_code=303, headers={"Location": "/rh"})


def url_mural(request: Request, token: str) -> str:
    base = env("PUBLIC_URL").rstrip("/") or str(request.base_url).rstrip("/")
    return f"{base}/m/{token}"


# ---- público ----
@app.get("/")
def raiz():
    return RedirectResponse("/rh")


ICONES = [
    {"src": "/static/icon-192.png", "sizes": "192x192", "type": "image/png", "purpose": "any"},
    {"src": "/static/icon-512.png", "sizes": "512x512", "type": "image/png", "purpose": "any"},
    {"src": "/static/icon-maskable-512.png", "sizes": "512x512", "type": "image/png", "purpose": "maskable"},
]


def manifesto(inicio: str, nome: str) -> JSONResponse:
    return JSONResponse(
        {"id": inicio, "name": nome, "short_name": "Aniversariantes", "lang": "pt-BR", "start_url": inicio,
         "scope": "/", "display": "standalone", "background_color": "#fff6e4", "theme_color": "#d71921",
         "icons": ICONES},
        media_type="application/manifest+json",
    )


@app.get("/manifest.webmanifest", include_in_schema=False)
def manifesto_rh():
    return manifesto("/rh", "Aniversariantes · Casa Contente")


@app.get("/m/{token}/manifest.webmanifest", include_in_schema=False)
def manifesto_mural(token: str):
    if not banco().mes_por_token(token):
        raise HTTPException(404)
    return manifesto(f"/m/{token}", "Mural de aniversariantes · Casa Contente")


@app.get("/sw.js", include_in_schema=False)
def service_worker():
    return FileResponse(QUI / "sw.js", media_type="application/javascript",
                        headers={"Cache-Control": "no-cache", "Service-Worker-Allowed": "/"})


@app.get("/offline", include_in_schema=False)
def offline(request: Request):
    return templates.TemplateResponse(request, "offline.html", {})


@app.get("/favicon.ico", include_in_schema=False)
def favicon():
    return RedirectResponse("/static/favicon-32.png", status_code=301)


@app.get("/healthz")
def saude():
    return {"ok": True}


EMOJIS = ["🎉", "🥳", "🎂", "🎈", "🎁", "👏", "❤️", "🥂"]
MAX_NA_PILHA = 30  # emojis desenhados no fundo do card (os contadores mostram o total)


def pilha(pessoa: str, contagens: dict[str, int]) -> list[str]:
    todos = [e for e, n in contagens.items() for _ in range(n)]
    if len(todos) > MAX_NA_PILHA:  # mantém a proporção entre os emojis
        todos = [e for e, n in contagens.items() for _ in range(max(1, round(n * MAX_NA_PILHA / len(todos))))]
    random.Random(pessoa).shuffle(todos)
    return todos[:MAX_NA_PILHA]


def descricao_mural(pessoas: list[dict], mes_nome: str) -> str:
    """Texto da prévia do WhatsApp: só primeiros nomes, como no mural."""
    nomes = [p["nome"].split()[0] for p in pessoas]
    mes = mes_nome.lower()
    if not nomes:
        return f"Ninguém faz aniversário em {mes}. 🎈"
    if len(nomes) == 1:
        quem, verbo = nomes[0], "faz"
    elif len(nomes) == 2:
        quem, verbo = f"{nomes[0]} e {nomes[1]}", "fazem"
    elif len(nomes) == 3:
        quem, verbo = f"{nomes[0]}, {nomes[1]} e {nomes[2]}", "fazem"
    else:
        quem, verbo = f"{nomes[0]}, {nomes[1]}, {nomes[2]} e mais {len(nomes) - 3}", "fazem"
    return f"{quem} {verbo} aniversário em {mes} 🎂 Toque no link e mande seu parabéns com emojis!"


@app.get("/m/{token}")
def mural(request: Request, token: str):
    m = banco().mes_por_token(token)
    if not m:
        raise HTTPException(404, "Mural não encontrado")
    reacoes = banco().reacoes(m["ano"], m["mes"])
    return templates.TemplateResponse(
        request, "mural.html",
        {"m": m, "emojis": EMOJIS, "reacoes": reacoes,
         "og_descricao": descricao_mural(m["pessoas"], MESES[m["mes"] - 1]),
         "pilhas": {p["pessoa"]: pilha(p["pessoa"], reacoes.get(p["pessoa"], {})) for p in m["pessoas"]},
         "empresa": env("NOME_EMPRESA", "Casa Contente"),
         "fotos": mostrar_fotos(), "mes_nome": MESES[m["mes"] - 1], "mes_curto": MESES[m["mes"] - 1][:3].lower(),
         "hoje": datetime.now(ZoneInfo(env("TZ_EMPRESA", "America/Sao_Paulo")))},
    )


@app.post("/m/{token}/reagir")
def reagir(request: Request, token: str, pessoa: str = Form(...), emoji: str = Form(...)):
    m = banco().mes_por_token(token)
    if not m:
        raise HTTPException(404)
    if emoji not in EMOJIS or pessoa not in {p["pessoa"] for p in m["pessoas"]}:
        raise HTTPException(400)
    if limitado(f"reagir:{ip(request)}", 240, 60) or limitado(f"reagir-total:{token}", 30000, 3600):
        raise HTTPException(429)
    banco().reagir(m["ano"], m["mes"], pessoa, emoji)
    return Response(status_code=204)


# ---- RH ----
_atualizando: dict[tuple[int, int], str] = {}


@app.get("/rh")
def rh(request: Request, ano: int | None = None, mes: int | None = None, aviso: str = ""):
    if not logado(request):
        return templates.TemplateResponse(request, "login.html", {"erro": aviso == "senha"})
    a, m_ = (ano, mes) if ano and mes and 1 <= mes <= 12 else hoje()
    snap = banco().mes(a, m_)
    return templates.TemplateResponse(
        request, "rh.html",
        {"ano": a, "mes": m_, "snap": snap, "meses": banco().meses_disponiveis(),
         "link": url_mural(request, snap["token"]) if snap else None,
         "total_reacoes": sum(sum(v.values()) for v in banco().reacoes(a, m_).values()) if snap else 0,
         "destinatarios": destinatarios_rh(),
         "flash": request.session.pop("flash", None),
         "atualizando": _atualizando.get((a, m_)), "aviso": aviso},
    )


@app.post("/rh/login")
def login(request: Request, senha: str = Form(...)):
    if limitado(f"login:{ip(request)}", 8, 900):
        raise HTTPException(429, "Muitas tentativas. Aguarde alguns minutos.")
    if not confere_senha(senha):
        return RedirectResponse("/rh?aviso=senha", status_code=303)
    request.session["rh"] = True
    request.session["v"] = versao_senha()
    return RedirectResponse("/rh", status_code=303)


@app.post("/rh/trocar-senha")
def trocar_senha(request: Request, atual: str = Form(...), nova: str = Form(...), confirmacao: str = Form(...)):
    exigir_rh(request)
    if limitado(f"senha:{ip(request)}", 8, 900):
        raise HTTPException(429, "Muitas tentativas. Aguarde alguns minutos.")
    if not confere_senha(atual):
        erro = "A senha atual está incorreta."
    elif nova != confirmacao:
        erro = "A confirmação não é igual à nova senha."
    elif len(nova) < 8:
        erro = "A nova senha precisa ter pelo menos 8 caracteres."
    elif nova == atual:
        erro = "A nova senha precisa ser diferente da atual."
    else:
        erro = None
    if erro:
        request.session["flash"] = erro
    else:
        banco().definir_config("senha_hash", hash_senha(nova))
        banco().definir_config("senha_versao", secrets.token_hex(8))
        request.session["v"] = versao_senha()   # esta sessão continua; as outras precisam entrar de novo
        request.session["flash"] = "Senha trocada. Use a nova senha no próximo acesso."
    return RedirectResponse("/rh", status_code=303)


@app.post("/rh/sair")
def sair(request: Request):
    request.session.clear()
    return RedirectResponse("/rh", status_code=303)


@app.get("/rh/pdf/{ano}/{mes}")
def baixar_pdf(request: Request, ano: int, mes: int):
    exigir_rh(request)
    snap = banco().mes(ano, mes)
    if not snap:
        raise HTTPException(404, "Mês ainda não carregado")
    with tempfile.TemporaryDirectory() as tmp:
        destino = gerar_pdf(pessoas_para_pdf(snap["pessoas"], mes), ano, mes, Path(tmp) / "a.pdf",
                            env("NOME_EMPRESA", "Casa Contente"), mostrar_fotos(),
                            url_mural=url_mural(request, snap["token"]))
        conteudo = destino.read_bytes()
    nome = f"aniversariantes-{ano}-{mes:02d}.pdf"
    return Response(conteudo, media_type="application/pdf",
                    headers={"Content-Disposition": f'attachment; filename="{nome}"'})


def _atualizar(ano: int, mes: int):
    try:
        banco().salvar_mes(ano, mes, coletar(mes))
        _atualizando.pop((ano, mes), None)
    except BaseException as e:  # noqa: BLE001 - mostra o erro no painel
        log.exception("Falha ao atualizar %s/%s", mes, ano)
        _atualizando[(ano, mes)] = f"erro: {e}"


@app.post("/rh/atualizar")
def atualizar(request: Request, ano: int = Form(...), mes: int = Form(...)):
    exigir_rh(request)
    if not 1 <= mes <= 12:
        raise HTTPException(400)
    if not _atualizando.get((ano, mes), "").startswith("buscando"):
        _atualizando[(ano, mes)] = "buscando"
        threading.Thread(target=_atualizar, args=(ano, mes), daemon=True).start()
    return RedirectResponse(f"/rh?ano={ano}&mes={mes}", status_code=303)


@app.post("/rh/novo-link")
def novo_link(request: Request, ano: int = Form(...), mes: int = Form(...), limpar: str = Form("0")):
    exigir_rh(request)
    if not banco().mes(ano, mes):
        raise HTTPException(404, "Mês ainda não carregado")
    banco().novo_token(ano, mes)
    if limpar == "1":
        banco().limpar_reacoes(ano, mes)
    request.session["flash"] = ("Novo link gerado e os emojis foram limpos." if limpar == "1"
                                else "Novo link gerado. Os emojis foram mantidos.") + " O link antigo deixou de funcionar."
    return RedirectResponse(f"/rh?ano={ano}&mes={mes}", status_code=303)


def destinatarios_rh() -> list[str]:
    return [d.strip() for d in env("EMAIL_DESTINATARIOS").split(",") if d.strip()]


def _enviar_do_banco(ano: int, mes: int, destinatarios: list[str] | None, teste: bool) -> int:
    """Envia o e-mail do mês já salvo (sem consultar a Sankhya). Devolve quantos destinatários receberam."""
    snap = banco().mes(ano, mes)
    if not snap:
        raise ValueError("Este mês ainda não foi carregado. Clique em Buscar da Sankhya primeiro.")
    rodar_mensal(ano, mes, aniversariantes=pessoas_para_pdf(snap["pessoas"], mes), destinatarios=destinatarios,
                 token=snap["token"], assunto_prefixo="[Teste] " if teste else "")
    return len(destinatarios or destinatarios_rh())


@app.post("/rh/enviar-teste")
def enviar_teste(request: Request, ano: int = Form(...), mes: int = Form(...), email: str = Form(...)):
    exigir_rh(request)
    email = email.strip()
    try:
        if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
            raise ValueError("E-mail inválido.")
        _enviar_do_banco(ano, mes, [email], teste=True)
        request.session["flash"] = f"Teste enviado para {email}."
    except BaseException as e:  # noqa: BLE001
        log.exception("Falha no envio de teste")
        request.session["flash"] = f"Não foi possível enviar: {str(e)[:250]}"
    return RedirectResponse(f"/rh?ano={ano}&mes={mes}", status_code=303)


@app.post("/rh/enviar-agora")
def enviar_agora(request: Request, ano: int = Form(...), mes: int = Form(...)):
    exigir_rh(request)
    try:
        n = _enviar_do_banco(ano, mes, None, teste=False)
        if not banco().envio_feito(ano, mes):
            banco().marcar_envio(ano, mes)  # o agendador do dia 1º não envia de novo
        request.session["flash"] = f"E-mail enviado para {n} destinatário(s) do RH."
    except BaseException as e:  # noqa: BLE001
        log.exception("Falha no envio manual")
        request.session["flash"] = f"Não foi possível enviar: {str(e)[:250]}"
    return RedirectResponse(f"/rh?ano={ano}&mes={mes}", status_code=303)
