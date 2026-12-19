"""Completa técnicos de jogos já existentes (2022–2024) pela API-Football, sem custo.

    API_FOOTBALL_KEY=... python pipeline/api_tecnicos.py [--max-req 80]

A base tem ~1.900 jogos da API (Libertadores, Sul-Americana e estaduais) quase
sem técnico. A consulta "fixtures?ids=" devolve até 20 jogos por requisição, com
as escalações e o técnico de cada lado. Com o limite gratuito (100/dia), o
backfill termina em poucos dias e para sozinho quando não houver mais o que buscar.

A chave nunca é gravada nem impressa; mensagens de erro passam por redação.
Resultados vão para data/coleta/api_tecnicos.json (somente nomes e ids de técnico).
"""
import argparse
import datetime as dt
import json
import os
import sys
import time
import urllib.parse
import urllib.request

from comum import BASE, COLETA, gravar_json, ler_json

API = "https://v3.football.api-sports.io/"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--max-req", type=int, default=80)
    args = ap.parse_args()
    chave = os.environ.get("API_FOOTBALL_KEY")
    if not chave:
        print("API_FOOTBALL_KEY não configurada; backfill de técnicos ignorado.")
        return 0
    estado = ler_json(COLETA / "api_tecnicos.json", {}) or {}
    fixtures = estado.setdefault("fixtures", {})
    sem = set(map(str, estado.setdefault("sem_escalacao", [])))
    base = ler_json(BASE / "partidas.json.gz")
    pendentes = [str(m["api_id"]) for m in base if m.get("api_id") and (not m.get("hc") or not m.get("ac"))
                 and str(m["api_id"]) not in fixtures and str(m["api_id"]) not in sem]
    print(f"{len(pendentes)} jogos da API ainda sem técnico nos dois lados.")
    req = 0
    for i in range(0, len(pendentes), 20):
        if req >= args.max_req:
            break
        lote = pendentes[i:i + 20]
        url = API + "fixtures?" + urllib.parse.urlencode({"ids": "-".join(lote)})
        try:
            r = urllib.request.Request(url, headers={"x-apisports-key": chave})
            corpo = json.load(urllib.request.urlopen(r, timeout=40))
        except Exception as e:  # noqa: BLE001
            print("Erro na requisição:", str(e).replace(chave, "[REDACTED]"))
            break
        req += 1
        erros = corpo.get("errors") or {}
        if erros:
            print("API recusou:", json.dumps(erros, ensure_ascii=False).replace(chave, "[REDACTED]"))
            break
        recebidos = set()
        for f in corpo.get("response", []):
            fid = str(f["fixture"]["id"])
            recebidos.add(fid)
            ids = {f["teams"]["home"]["id"]: "home", f["teams"]["away"]["id"]: "away"}
            lados = {}
            for l in f.get("lineups") or []:
                lado = ids.get((l.get("team") or {}).get("id"))
                tec = l.get("coach") or {}
                if lado and tec.get("name"):
                    lados[lado] = {"coach": tec["name"], "coach_id": tec.get("id")}
            if lados:
                fixtures[fid] = lados
            else:
                sem.add(fid)
        for fid in set(lote) - recebidos:
            sem.add(fid)
        time.sleep(6.5)  # plano gratuito: ~10 requisições por minuto
    estado["sem_escalacao"] = sorted(sem)
    estado["atualizado_em"] = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
    estado["fonte"] = "API-Football v3, endpoint fixtures?ids= (escalações)"
    gravar_json(COLETA / "api_tecnicos.json", estado)
    print(f"{req} requisições; {len(fixtures)} jogos com técnico; {len(sem)} sem escalação na fonte.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
