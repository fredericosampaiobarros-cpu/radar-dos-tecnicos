"""Teste de cobertura da Sportmonks para o Radar (roda uma vez, durante o teste grátis).

    SPORTMONKS_TOKEN=... python pipeline/testar_sportmonks.py

Mede, nas competições brasileiras e sul-americanas que o plano libera:
  - quantos jogos por temporada vêm com técnico dos dois lados;
  - quantos trazem escalação e xG;
  - a carreira de um técnico de exemplo (Rafael Guanaes), para comparar com as passagens do Radar.

Não grava nada na base. Escreve só o relatório relatorios/sportmonks_teste.md
(e o resumo da execução no GitHub Actions). O token nunca é gravado nem impresso.
"""
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
API = "https://api.sportmonks.com/v3/"
ALVOS = ("brazil", "brasil", "serie a", "série a", "serie b", "copa do brasil", "libertadores",
         "sudamericana", "sul-americana", "paulista", "carioca", "mineiro", "gaucho", "gaúcho")
ANOS = ("2016", "2019", "2022", "2024", "2025", "2026")
MAX_REQ = 150

NOMES_PLANO = []
TOKEN = os.environ.get("SPORTMONKS_TOKEN", "")
req_feitas = 0


def limpo(txt):
    return str(txt).replace(TOKEN, "[REDACTED]") if TOKEN else str(txt)


def get(caminho, **params):
    """GET autenticado pelo cabeçalho (o token não vai na URL). Devolve (json, erro)."""
    global req_feitas
    if req_feitas >= MAX_REQ:
        return None, "limite de requisições do teste atingido"
    url = API + caminho + ("?" + urllib.parse.urlencode(params) if params else "")
    r = urllib.request.Request(url, headers={"Authorization": TOKEN, "Accept": "application/json"})
    req_feitas += 1
    try:
        with urllib.request.urlopen(r, timeout=40) as resp:
            return json.load(resp), None
    except urllib.error.HTTPError as e:
        try:
            msg = json.load(e).get("message", "")
        except Exception:  # noqa: BLE001
            msg = ""
        return None, limpo(f"HTTP {e.code} {msg}")
    except Exception as e:  # noqa: BLE001
        return None, limpo(e)
    finally:
        time.sleep(0.4)


def paginas(caminho, max_paginas=5, **params):
    itens, pagina, erro = [], 1, None
    while pagina <= max_paginas:
        corpo, erro = get(caminho, page=pagina, per_page=50, **params)
        if erro:
            break
        dados = corpo.get("data") or []
        itens.extend(dados if isinstance(dados, list) else [dados])
        if not (corpo.get("pagination") or {}).get("has_more"):
            break
        pagina += 1
    return itens, erro


def ligas_do_plano():
    ligas, erro = paginas("my/leagues", max_paginas=4, include="country")
    if erro or not ligas:
        ligas, erro = paginas("football/leagues", max_paginas=10, include="country")
    out = []
    global NOMES_PLANO
    NOMES_PLANO = sorted({f"{l.get('name')} ({(l.get('country') or {}).get('name') or l.get('country_id')})" for l in ligas})
    for l in ligas:
        pais = ((l.get("country") or {}).get("name") or "")
        nome = l.get("name") or ""
        texto = f"{nome} {pais}".lower()
        if any(a in texto for a in ALVOS):
            out.append({"id": l.get("id"), "nome": nome, "pais": pais})
    return out, erro, len(ligas)


def cobertura_temporada(season_id):
    jogos, erro = paginas("football/fixtures", max_paginas=3,
                          filters=f"fixtureSeasons:{season_id}",
                          include="participants;coaches;lineups;xGFixture")
    if erro and not jogos:
        # sem o adicional de xG o include inteiro pode ser recusado: tenta sem ele
        jogos, erro = paginas("football/fixtures", max_paginas=3,
                              filters=f"fixtureSeasons:{season_id}",
                              include="participants;coaches;lineups")
    n = len(jogos)
    tec2 = sum(1 for j in jogos if len({c.get("meta", {}).get("participant_id") for c in (j.get("coaches") or [])}) >= 2
               or len(j.get("coaches") or []) >= 2)
    esc = sum(1 for j in jogos if j.get("lineups"))
    xg = sum(1 for j in jogos if j.get("xgfixture") or j.get("xGFixture"))
    return {"amostra": n, "tecnico_2_lados": tec2, "escalacao": esc, "xg": xg, "erro": erro}


def pct(a, b):
    return f"{100 * a / b:.0f}%" if b else "—"


def main():
    if not TOKEN:
        print("SPORTMONKS_TOKEN não configurado.")
        return 1
    linhas = ["# Teste de cobertura — Sportmonks", "",
              "Amostra: até 150 jogos por temporada (3 páginas da API). Nada foi gravado na base.", ""]
    ligas, erro, total = ligas_do_plano()
    linhas.append(f"Ligas visíveis no plano: {total}. Relevantes para o Radar: {len(ligas)}.")
    if erro:
        linhas.append(f"Aviso ao listar ligas: {erro}")
    linhas.append("Ligas do plano: " + "; ".join(NOMES_PLANO))
    linhas += ["", "| Competição | Temporada | Jogos na amostra | Técnico dos 2 lados | Escalação | xG | Obs. |",
               "|---|---|---|---|---|---|---|"]
    for l in ligas:
        corpo, err = get(f"football/leagues/{l['id']}", include="seasons")
        if err:
            linhas.append(f"| {l['nome']} ({l['pais']}) | — | — | — | — | — | {err} |")
            continue
        temporadas = ((corpo or {}).get("data") or {}).get("seasons") or []
        escolhidas = [s for s in temporadas if any(a in str(s.get("name")) for a in ANOS)]
        if not escolhidas:
            linhas.append(f"| {l['nome']} ({l['pais']}) | nenhuma de {', '.join(ANOS)} | — | — | — | — | "
                          f"{len(temporadas)} temporadas no total |")
        for s in sorted(escolhidas, key=lambda s: str(s.get("name"))):
            c = cobertura_temporada(s["id"])
            n = c["amostra"]
            linhas.append(f"| {l['nome']} ({l['pais']}) | {s.get('name')} | {n} | {pct(c['tecnico_2_lados'], n)} | "
                          f"{pct(c['escalacao'], n)} | {pct(c['xg'], n)} | {c['erro'] or ''} |")
    linhas += ["", "## Carreira de técnico (exemplo: Rafael Guanaes)", ""]
    corpo, err = get("football/coaches/search/Guanaes", include="teams.team")
    if err:
        linhas.append(f"Erro: {err}")
    else:
        for t in (corpo or {}).get("data") or []:
            linhas.append(f"- **{t.get('display_name') or t.get('name')}** (id {t.get('id')})")
            for p in t.get("teams") or []:
                time_ = (p.get("team") or {}).get("name", p.get("team_id"))
                linhas.append(f"  - {time_}: {p.get('start')} → {p.get('end') or 'atual'}")
    linhas += ["", f"Requisições usadas: {req_feitas}."]
    texto = limpo("\n".join(linhas))
    (RAIZ / "relatorios").mkdir(exist_ok=True)
    (RAIZ / "relatorios" / "sportmonks_teste.md").write_text(texto + "\n", encoding="utf-8")
    resumo = os.environ.get("GITHUB_STEP_SUMMARY")
    if resumo:
        with open(resumo, "a", encoding="utf-8") as f:
            f.write(texto + "\n")
    print(texto)
    return 0


if __name__ == "__main__":
    sys.exit(main())
