"""Armazenamento: snapshot mensal dos aniversariantes + reações (emojis) do mural.

DATABASE_URL: postgresql://... (produção) ou sqlite:///arquivo.db (desenvolvimento).
Do aniversariante guarda só o necessário (nome, empresa, dia/mês, foto): sem ano de nascimento, cargo ou setor.
"""

from __future__ import annotations

import json
import os
import secrets
import sqlite3
from datetime import date, datetime, timezone

from .sankhya import Funcionario

ESQUEMA = """
CREATE TABLE IF NOT EXISTS meses (
    ano INTEGER NOT NULL, mes INTEGER NOT NULL, token TEXT NOT NULL UNIQUE,
    dados TEXT NOT NULL, atualizado_em TEXT NOT NULL, PRIMARY KEY (ano, mes)
);
CREATE TABLE IF NOT EXISTS reacoes (
    ano INTEGER NOT NULL, mes INTEGER NOT NULL, pessoa TEXT NOT NULL, emoji TEXT NOT NULL,
    qtd INTEGER NOT NULL DEFAULT 0, PRIMARY KEY (ano, mes, pessoa, emoji)
);
CREATE TABLE IF NOT EXISTS config (
    chave TEXT PRIMARY KEY, valor TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS envios (
    ano INTEGER NOT NULL, mes INTEGER NOT NULL, enviado_em TEXT NOT NULL, PRIMARY KEY (ano, mes)
);
"""


def _agora() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class Banco:
    def __init__(self, url: str | None = None):
        self.url = url or os.getenv("DATABASE_URL") or "sqlite:///dados.db"
        self.sqlite = self.url.startswith("sqlite")
        self._criar_esquema()

    def _conn(self):
        if self.sqlite:
            c = sqlite3.connect(self.url.removeprefix("sqlite:///"), timeout=15)
            c.row_factory = sqlite3.Row
            return c
        import psycopg
        from psycopg.rows import dict_row

        return psycopg.connect(self.url, row_factory=dict_row)

    def _exec(self, sql: str, params: tuple = (), fetch: str | None = None):
        if self.sqlite:
            sql = sql.replace("%s", "?")
        with self._conn() as c:  # commit/rollback automático
            cur = c.cursor() if not self.sqlite else c
            r = cur.execute(sql, params)
            if fetch == "one":
                row = r.fetchone()
                return dict(row) if row else None
            if fetch == "all":
                return [dict(x) for x in r.fetchall()]
            return None

    def _criar_esquema(self):
        serial = "INTEGER" if self.sqlite else "SERIAL"
        for stmt in ESQUEMA.format(serial=serial).split(";"):
            if stmt.strip():
                self._exec(stmt)

    # ---- snapshot do mês ----
    def salvar_mes(self, ano: int, mes: int, aniversariantes: list[Funcionario]) -> str:
        dados = json.dumps(
            [
                {"nome": f.nome, "empresa": f.empresa, "dia": f.nascimento.day, "foto": f.foto,
                 "pessoa": f"{f.codigo_empresa}-{f.codigo}"}
                for f in aniversariantes
            ],
            ensure_ascii=False,
        )
        atual = self.mes(ano, mes)
        token = atual["token"] if atual else secrets.token_urlsafe(16)
        if atual:
            self._exec("UPDATE meses SET dados=%s, atualizado_em=%s WHERE ano=%s AND mes=%s",
                       (dados, _agora(), ano, mes))
        else:
            self._exec("INSERT INTO meses (ano, mes, token, dados, atualizado_em) VALUES (%s,%s,%s,%s,%s)",
                       (ano, mes, token, dados, _agora()))
        return token

    def _linha_mes(self, r: dict | None) -> dict | None:
        if not r:
            return None
        r["pessoas"] = json.loads(r.pop("dados"))
        return r

    def mes(self, ano: int, mes: int) -> dict | None:
        return self._linha_mes(self._exec("SELECT * FROM meses WHERE ano=%s AND mes=%s", (ano, mes), "one"))

    def mes_por_token(self, token: str) -> dict | None:
        return self._linha_mes(self._exec("SELECT * FROM meses WHERE token=%s", (token,), "one"))

    def meses_disponiveis(self) -> list[dict]:
        return self._exec("SELECT ano, mes FROM meses ORDER BY ano DESC, mes DESC", fetch="all")

    def novo_token(self, ano: int, mes: int) -> str:
        token = secrets.token_urlsafe(16)
        self._exec("UPDATE meses SET token=%s WHERE ano=%s AND mes=%s", (token, ano, mes))
        return token

    # ---- configurações (ex.: senha trocada pelo painel) ----
    def config(self, chave: str) -> str | None:
        r = self._exec("SELECT valor FROM config WHERE chave=%s", (chave,), "one")
        return r["valor"] if r else None

    def definir_config(self, chave: str, valor: str) -> None:
        self._exec("INSERT INTO config (chave, valor) VALUES (%s,%s) "
                   "ON CONFLICT (chave) DO UPDATE SET valor = excluded.valor", (chave, valor))

    # ---- controle do envio mensal ----
    def envio_feito(self, ano: int, mes: int) -> bool:
        return bool(self._exec("SELECT 1 AS x FROM envios WHERE ano=%s AND mes=%s", (ano, mes), "one"))

    def marcar_envio(self, ano: int, mes: int) -> None:
        self._exec("INSERT INTO envios (ano, mes, enviado_em) VALUES (%s,%s,%s)", (ano, mes, _agora()))

    # ---- reações (emojis) ----
    def reagir(self, ano: int, mes: int, pessoa: str, emoji: str) -> None:
        self._exec(
            "INSERT INTO reacoes (ano, mes, pessoa, emoji, qtd) VALUES (%s,%s,%s,%s,1) "
            "ON CONFLICT (ano, mes, pessoa, emoji) DO UPDATE SET qtd = reacoes.qtd + 1",
            (ano, mes, pessoa, emoji),
        )

    def limpar_reacoes(self, ano: int, mes: int) -> None:
        self._exec("DELETE FROM reacoes WHERE ano=%s AND mes=%s", (ano, mes))

    def reacoes(self, ano: int, mes: int) -> dict[str, dict[str, int]]:
        """{pessoa: {emoji: quantidade}}"""
        resultado: dict[str, dict[str, int]] = {}
        for r in self._exec("SELECT pessoa, emoji, qtd FROM reacoes WHERE ano=%s AND mes=%s", (ano, mes), "all"):
            resultado.setdefault(r["pessoa"], {})[r["emoji"]] = r["qtd"]
        return resultado


def pessoas_para_pdf(pessoas: list[dict], mes: int) -> list[Funcionario]:
    """Reconstrói objetos Funcionario (ano fictício 2000, bissexto) para o gerador de PDF."""
    return [
        Funcionario(0, i, p["nome"], date(2000, mes, p["dia"]), "", "", p["empresa"], p.get("foto"))
        for i, p in enumerate(pessoas)
    ]
