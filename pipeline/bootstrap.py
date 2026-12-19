"""Extrai a base embutida no index.html publicado (versão 3.0) para arquivos em data/base.

Uso único: python pipeline/bootstrap.py caminho/do/index.html

Os scripts originais de coleta não estão no repositório; por isso a base histórica
é preservada a partir do próprio HTML publicado. Números de documento que vinham
grudados aos nomes nas súmulas são removidos aqui, antes de qualquer gravação.
"""
import base64
import gzip
import json
import re
import sys

from comum import BASE, MANUAL, gravar_csv, gravar_json, limpar_nome

CAMPOS = ["id", "date", "season", "competition", "home", "away", "hg", "ag", "hp", "ap",
          "hc", "ac", "hr", "ar", "round", "stage", "source", "source_type", "api_id",
          "api_round", "additional_sources", "xh", "xa"]


def extrair(caminho_html):
    html = open(caminho_html, encoding="utf-8").read()
    m = re.search(r"atob\('([A-Za-z0-9+/=]+)'\)", html)
    if not m:
        raise SystemExit("Não encontrei a base comprimida dentro do HTML.")
    return json.loads(gzip.decompress(base64.b64decode(m.group(1))))


def main():
    db = extrair(sys.argv[1] if len(sys.argv) > 1 else "index.html")
    partidas = []
    for m in db["matches"]:
        p = {k: m.get(k) for k in CAMPOS if k in m}
        for k in ("hc", "ac", "hr", "ar"):
            p[k] = limpar_nome(p.get(k))
        partidas.append(p)
    gravar_json(BASE / "partidas.json.gz", partidas, compacto=True)
    gravar_json(BASE / "elo_v3_amostra.json", {m["id"]: [m["rxh"], m["rxa"]] for m in db["matches"][::25]})
    gravar_json(BASE / "clubes.json", db["clubs"])
    gravar_json(BASE / "competicoes.json", db["competitions"])
    gravar_json(BASE / "modelo_serie_a_antigo.json", db["model"])
    gravar_json(BASE / "origem.json", {
        "extraido_de": "index.html publicado em 21/10/2026 (versão " + db["version"] + ")",
        "built_at_original": db["built_at"], "latest_original": db["latest"],
        "partidas": len(partidas), "audit_original": db["audit"]})
    gravar_csv(MANUAL / "vinculos.csv", [
        {"tecnico": s["coach"], "clube": s["club"], "inicio": s["start"], "fim": s.get("end") or "",
         "fonte_inicio": s.get("start_source_url", ""), "fonte_fim": s.get("source_url", ""),
         "observacao": "Data de início = primeiro treino; anúncio em " + s.get("appointment_date", "")}
        for s in db["spells"]], ["tecnico", "clube", "inicio", "fim", "fonte_inicio", "fonte_fim", "observacao"])
    print(f"{len(partidas)} partidas extraídas para {BASE}")


if __name__ == "__main__":
    main()
