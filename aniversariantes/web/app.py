"""Mural de aniversariantes (público, por link secreto) + área do RH (senha)."""

from __future__ import annotations

import logging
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


def logado(request: Request) -> bool:
    return bool(request.session.get("rh"))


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


@app.get("/m/{token}")
def mural(request: Request, token: str, ok: int = 0):
    m = banco().mes_por_token(token)
    if not m:
        raise HTTPException(404, "Mural não encontrado")
    recados: dict[str, list] = defaultdict(list)
    for r in banco().recados(m["ano"], m["mes"]):
        recados[r["pessoa"]].append(r)
    return templates.TemplateResponse(
        request, "mural.html",
        {"m": m, "recados": recados, "empresa": env("NOME_EMPRESA", "Casa Contente"),
         "fotos": mostrar_fotos(), "mes_nome": MESES[m["mes"] - 1], "mes_curto": MESES[m["mes"] - 1][:3].lower(),
         "hoje": datetime.now(ZoneInfo(env("TZ_EMPRESA", "America/Sao_Paulo"))), "enviado": bool(ok)},
    )


@app.post("/m/{token}/recado")
def novo_recado(request: Request, token: str, pessoa: str = Form(...), autor: str = Form(""),
                texto: str = Form(...), site: str = Form("")):
    m = banco().mes_por_token(token)
    if not m:
        raise HTTPException(404)
    texto, autor = texto.strip()[:300], autor.strip()[:60] or "Alguém da equipe"
    destino = RedirectResponse(f"/m/{token}?ok=1#p-{pessoa}", status_code=303)
    if site:  # honeypot: bots preenchem
        return destino
    if not texto or pessoa not in {p["pessoa"] for p in m["pessoas"]}:
        raise HTTPException(400, "Recado inválido")
    if limitado(f"recado:{ip(request)}", 5, 60) or limitado(f"recado-total:{token}", 200, 3600):
        raise HTTPException(429, "Muitos recados em pouco tempo. Tente de novo em instantes.")
    banco().adicionar_recado(m["ano"], m["mes"], pessoa, autor, texto)
    return destino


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
         "recados": banco().recados(a, m_) if snap else [],
         "nomes": {p["pessoa"]: p["nome"] for p in snap["pessoas"]} if snap else {},
         "atualizando": _atualizando.get((a, m_)), "aviso": aviso},
    )


@app.post("/rh/login")
def login(request: Request, senha: str = Form(...)):
    if limitado(f"login:{ip(request)}", 8, 900):
        raise HTTPException(429, "Muitas tentativas. Aguarde alguns minutos.")
    esperada = env("ADMIN_SENHA", obrigatorio=True)
    if not secrets.compare_digest(senha.encode(), esperada.encode()):
        return RedirectResponse("/rh?aviso=senha", status_code=303)
    request.session["rh"] = True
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
                            env("NOME_EMPRESA", "Casa Contente"), mostrar_fotos())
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
def novo_link(request: Request, ano: int = Form(...), mes: int = Form(...)):
    exigir_rh(request)
    banco().novo_token(ano, mes)
    return RedirectResponse(f"/rh?ano={ano}&mes={mes}&aviso=link", status_code=303)


@app.post("/rh/recado/{id_}/apagar")
def apagar(request: Request, id_: int, ano: int = Form(...), mes: int = Form(...)):
    exigir_rh(request)
    banco().apagar_recado(id_)
    return RedirectResponse(f"/rh?ano={ano}&mes={mes}", status_code=303)
