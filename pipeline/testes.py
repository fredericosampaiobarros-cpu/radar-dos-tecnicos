"""Verificações automáticas. Rodam no GitHub Actions antes de publicar.

    python pipeline/testes.py

Se qualquer verificação falhar, a publicação é cancelada e o site continua
com a versão anterior.
"""
import base64
import collections
import gzip
import json
import re
import sys

import elo
from coletar_cbf import ler_sumula
from comum import BASE, RAIZ, limpar_nome, ler_json

falhas = []


def checar(cond, msg):
    if not cond:
        falhas.append(msg)
    print(("ok   " if cond else "FALHA ") + msg)


def db_do_site():
    html = (RAIZ / "index.html").read_text(encoding="utf-8")
    m = re.search(r"atob\('([A-Za-z0-9+/=]+)'\)", html)
    checar(bool(m), "index.html contém a base embutida")
    return json.loads(gzip.decompress(base64.b64decode(m.group(1)))), html


def main():
    # 1. Elo idêntico à v3.0 quando aplicado aos ids originais de clube
    bruto = ler_json(BASE / "partidas.json.gz")
    ref = ler_json(BASE / "elo_v3_amostra.json")
    elo.rodar(bruto, neutro_finais=False)
    por_id = {m["id"]: m for m in bruto}
    erro = max(abs(por_id[i]["rxh"] - a) + abs(por_id[i]["rxa"] - b) for i, (a, b) in ref.items() if i in por_id)
    checar(erro < 1e-4, f"Elo reproduz a v3.0 nos ids originais (erro máx. {erro:.2e})")

    db, html = db_do_site()
    M = db["matches"]
    # 2. privacidade: sem números de documento e sem chave de API
    nomes = [x for m in M for x in (m["hc"], m["ac"]) if x]
    nomes += [g for p in db["people"].values() for g in p["grafias"]]
    checar(not [n for n in nomes if re.search(r"\d{3,}", n)], "nenhum nome com número de documento")
    checar(not re.search(r"(?<![0-9a-f])[0-9a-f]{32}(?![0-9a-f])", html), "nenhuma sequência com cara de chave de API")
    checar("hr" not in M[0] and "ar" not in M[0], "nomes civis brutos não vão para o site")
    # 3. integridade das partidas
    checar(len({m["id"] for m in M}) == len(M), "ids de partida únicos")
    chaves = collections.Counter((m["date"], m["competition"], m["home"], m["away"]) for m in M)
    checar(max(chaves.values()) == 1, "nenhuma partida duplicada após unificar clubes")
    checar(all(m["home"] in db["clubs"] and m["away"] in db["clubs"] for m in M), "todos os clubes têm cadastro")
    # 4. score
    S = db["scores"]
    checar(abs(sum(db["results_model"]["score_weights"].values()) - 1) < 1e-9, "pesos do score somam 100%")
    checar(all(0 <= s["total"] <= 100 for s in S.values()), "notas entre 0 e 100")
    checar(all(s["n"] >= 30 for s in S.values()), "todos os elegíveis têm 30+ jogos na nota")
    checar(all(db["people"][n]["status"] != "conflito" for n in S), "nenhum elegível com conflito de identidade")
    checar(sorted(s["rank"] for s in S.values()) == list(range(1, len(S) + 1)), "posições do ranking consistentes")
    checar(all(s["rank_p10"] <= s["rank_p90"] for s in S.values()), "faixas de posição válidas")
    # 5. confrontos e títulos
    T = db["ties"]
    checar(all(t["winner"] in (None, *t["teams"]) for t in T), "classificado sempre é um dos dois clubes")
    checar(all(len(set(t["aggregate"].values())) == 1 for t in T if t["penalties"]),
           "pênaltis só em confrontos com agregado empatado")
    checar(not [t for t in db["titles"] if t["status"].startswith("divergente")], "nenhum título divergente da fonte")
    checar(all(t["source_url"] for t in db["titles"] if t["status"].startswith("confirmado")),
           "todo título confirmado tem fonte externa")
    # 6. identidade: casos conhecidos de fusão indevida na v3.0
    P = db["people"]
    checar("Mauro Marino De Oliveira" not in P.get("Marcão", {}).get("grafias", []), "Marcão (Fluminense) separado de outros Marcões")
    checar("Avlamir Dirceo Stival" not in P.get("Cuca", {}).get("grafias", []), "Cuca separado de Avlamir Stival")
    checar("Ramon Emiliano Diaz" not in P.get("Ramón Díaz", {}).get("grafias", []), "Ramón Díaz separado do filho")
    checar("Adenor Leonardo Bachi" in P.get("Tite", {}).get("grafias", []), "Tite unificado com o nome civil")
    # 6b. framework
    F = db["framework"]
    checar(sum(db["framework_meta"]["weights"].values()) == 100, "pesos do framework somam 100")
    checar(all(v["cobertura"] >= 40 for v in F.values() if v["nota"] is not None), "nota do framework só com 40%+ dos pesos")
    checar(all(w["games"] >= db["framework_meta"]["min_games"] for ws in db["works"].values() for w in ws),
           "trabalhos analisados têm o mínimo de jogos")
    checar(all(e["url"] and e["grau"] in "ABC" for es in db["evidence"].values() for e in es), "toda evidência tem fonte e grau")
    # 7. leitor de súmula (texto sintético no formato esperado)
    s = ler_sumula("Jogo: Bahia / BA X Flamengo / RJ\nData: 18/10/2026 Horário: 16:00\n"
                   "Resultado Final: 1 X 2\nTécnico: Rogerio Ceni\nTécnico: Jose Leonardo Nunes Alves Sousa Jardim\n")
    checar((s["data"], s["gm"], s["gv"], s["tm"]) == ("2026-10-18", 1, 2, "Rogerio Ceni"), "leitor de súmula (teste sintético)")
    checar(limpar_nome("Itamar Schulle - CREF 005223-4SC") == "Itamar Schulle", "limpeza de número de documento")

    print()
    if falhas:
        print(f"{len(falhas)} verificação(ões) falharam.")
        return 1
    print("Todas as verificações passaram.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
