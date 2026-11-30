from __future__ import annotations

import random
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, select_autoescape
import segno
from markupsafe import Markup
from weasyprint import HTML

from .sankhya import Funcionario

TEMPLATES = Path(__file__).resolve().parent.parent / "templates"

MESES = [
    "Janeiro", "Fevereiro", "Março", "Abril", "Maio", "Junho",
    "Julho", "Agosto", "Setembro", "Outubro", "Novembro", "Dezembro",
]


# ---- decoração do topo (mesmo visual do mural online), desenhada em SVG com medidas em mm ----
LARGURA_A4 = 210.0


def bandeirinhas_svg(altura: float = 26.0) -> Markup:
    """Linha caindo em curva com bandeirinhas penduradas: o topo de cada uma segue a curva da linha."""
    seg, y0, sag, cores = 52.5, 3.0, 7.0, ["#fdb917", "#ffffff", "#ffb3ad"]

    def q(x0: float, t: float) -> tuple[float, float]:
        return x0 + seg * t, y0 + 4 * sag * t * (1 - t)

    def pts(lista) -> str:
        return " ".join(f"{x:.2f},{y:.2f}" for x, y in lista)

    partes, x0 = [], -8.0
    while x0 < LARGURA_A4:
        partes.append(f'<polyline points="{pts(q(x0, i / 40) for i in range(41))}" fill="none" stroke="#ffffff" '
                      f'stroke-width="0.55" stroke-linejoin="round"/>')
        for k, (a, b) in enumerate([(.05, .31), (.37, .63), (.69, .95)]):
            topo = [q(x0, a + (b - a) * i / 8) for i in range(9)]
            xm, ym = q(x0, (a + b) / 2)
            partes.append(f'<polygon points="{pts(topo + [(xm, ym + 11)])}" fill="{cores[k]}"/>')
        x0 += seg
    return Markup(f'<svg viewBox="0 0 {LARGURA_A4:g} {altura:g}" xmlns="http://www.w3.org/2000/svg">{"".join(partes)}</svg>')


def festao_svg(cor: str = "#fff6e4") -> Markup:
    """Ondinha (semicírculos) que separa o vermelho do fundo creme."""
    circulos = "".join(f'<circle cx="{4.5 + 9 * i:g}" cy="6" r="4.5" fill="{cor}"/>' for i in range(24))
    return Markup(f'<svg viewBox="0 0 {LARGURA_A4:g} 6" xmlns="http://www.w3.org/2000/svg">{circulos}</svg>')


def confete_svg(altura: float, quantidade: int = 26, semente: int = 7) -> Markup:
    rng, cores, partes = random.Random(semente), ["#fdb917", "#ffffff", "#ffb3ad"], []
    for i in range(quantidade):
        x, y, cor, giro = rng.uniform(4, LARGURA_A4 - 4), rng.uniform(4, altura - 8), cores[i % 3], rng.uniform(0, 180)
        if i % 3 == 0:
            partes.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="0.9" fill="{cor}" opacity="0.75"/>')
        else:
            partes.append(f'<rect x="{x:.1f}" y="{y:.1f}" width="3" height="1.3" rx="0.5" fill="{cor}" opacity="0.75" '
                          f'transform="rotate({giro:.0f} {x:.1f} {y:.1f})"/>')
    return Markup(f'<svg viewBox="0 0 {LARGURA_A4:g} {altura:g}" xmlns="http://www.w3.org/2000/svg">{"".join(partes)}</svg>')


def nome_curto(nome: str) -> str:
    """Primeiro e último nome (ex.: 'Heitor dos Santos Pereira' -> 'Heitor Pereira')."""
    partes = nome.split()
    return partes[0] if len(partes) < 2 else f"{partes[0]} {partes[-1]}"


def qrcode_uri(url: str) -> str:
    """QR code (SVG vetorial, nítido na impressão) em data URI, na cor grafite da marca."""
    return segno.make(url, error="m").svg_data_uri(scale=4, border=0, dark="#3c3c3a", light=None)


def gerar_pdf(
    aniversariantes: list[Funcionario], ano: int, mes: int, destino: Path, empresa: str, mostrar_fotos: bool = True,
    url_mural: str | None = None,
) -> Path:
    env = Environment(loader=FileSystemLoader(TEMPLATES), autoescape=select_autoescape(["html"]))
    tpl = env.get_template("aniversariantes.html")

    itens = []
    for f in aniversariantes:
        itens.append({"f": f, "data": f.nascimento.strftime("%d/%m")})

    html = tpl.render(
        itens=itens,
        mes_nome=MESES[mes - 1],
        ano=ano,
        empresa=empresa,
        total=len(itens),
        mostrar_fotos=mostrar_fotos,
        bandeirinhas=bandeirinhas_svg(),
        festao=festao_svg(),
        qrcode=qrcode_uri(url_mural) if url_mural else None,
        confete_faixa=confete_svg(28, 14, 3),
        confete_topo=confete_svg(96, 40, 7),
    )
    destino.parent.mkdir(parents=True, exist_ok=True)
    HTML(string=html, base_url=str(TEMPLATES)).write_pdf(destino)
    return destino
