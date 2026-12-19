"""Análise de cada trabalho (passagem) e nota do framework.

Implementa a parte do framework que a base já sustenta, com dado verificável:
  * CHEGADA: como o clube vinha nos 5/10/20 jogos anteriores, em que momento da
    temporada o técnico chegou, quem era o antecessor e como ele estava;
  * ORIGEM: de onde o técnico veio (trabalho anterior, desempenho, tempo parado);
  * ENTREGA: saldo contra o esperado no total, em casa e fora, em ligas e copas,
    e por fases do trabalho (jogos 1–10, 11–20, 21–40, 41+);
  * COMPARAÇÕES: com o clube no período anterior e com antecessor e sucessor;
  * LEGADO: como o clube ficou nos 10/20 jogos depois da saída;
  * RECURSOS: folha, receita e valor de elenco, quando as planilhas manuais tiverem dados.

A NOTA DO FRAMEWORK (prévia) usa os pesos do documento de método. Dimensões sem
dado (futebol/xG, elenco, ambiente) ficam fora e o peso é redistribuído; a
cobertura (quanto dos pesos foi de fato calculado) aparece junto da nota.
"""
import collections
import datetime as dt

from comum import MANUAL, chave_nome, ler_csv

MIN_JOGOS_TRABALHO = 10
PESOS = {"resultados": 25, "futebol": 25, "elenco": 20, "mata_mata": 10, "ambiente": 10, "legado": 5, "momentum": 5}
NOMES = {"resultados": "Resultados ajustados ao contexto", "futebol": "Futebol apresentado e tática",
         "elenco": "Gestão e desenvolvimento do elenco", "mata_mata": "Mata-mata",
         "ambiente": "Gestão de adversidades e ambiente", "legado": "Legado", "momentum": "Momentum"}
LIGAS = {"br-serie-a", "br-paulista", "br-carioca", "br-mineiro", "br-gaucho"}


def _dias(a, b):
    return (dt.date.fromisoformat(b) - dt.date.fromisoformat(a)).days


def _media(lst):
    lst = [x for x in lst if x is not None]
    return round(sum(lst) / len(lst), 3) if lst else None


def _bloco(jogos):
    """PPJ e saldo contra o esperado (só jogos 'quentes') de uma lista de jogos do clube."""
    if not jogos:
        return None
    return {"n": len(jogos), "ppg": round(sum(j["pts"] for j in jogos) / len(jogos), 3),
            "res": _media([j["res"] for j in jogos]), "from": jogos[0]["date"], "to": jogos[-1]["date"]}


def linha_do_tempo(partidas):
    por_clube = collections.defaultdict(list)
    for m in partidas:
        for casa in (True, False):
            gf, ga = (m["hg"], m["ag"]) if casa else (m["ag"], m["hg"])
            pts = 3 if gf > ga else 1 if gf == ga else 0
            x = m["rxh"] if casa else m["rxa"]
            por_clube[m["home"] if casa else m["away"]].append({
                "id": m["id"], "date": m["date"], "season": m["season"], "competition": m["competition"],
                "coach": m["hc"] if casa else m["ac"], "home": casa, "pts": pts,
                "res": None if m["cold"] else round(pts - x, 4)})
    for v in por_clube.values():
        v.sort(key=lambda j: (j["date"], str(j["id"])))
    return por_clube


def _recursos(clube, temporada, tabela, campo):
    """Posição do clube no campo pedido entre os clubes cadastrados naquela temporada."""
    linhas = [l for l in tabela if l.get("temporada") == str(temporada) and (l.get(campo) or "").strip()]
    alvo = next((l for l in linhas if l["clube"] == clube), None)
    if not alvo:
        return None
    valor = float(alvo[campo].replace(",", "."))
    ordem = sorted((float(l[campo].replace(",", ".")) for l in linhas), reverse=True)
    return {"valor": valor, "posicao": ordem.index(valor) + 1, "de": len(ordem), "fonte": alvo.get("fonte_url")}


def analisar(partidas, passagens_brutas, ties):
    tl = linha_do_tempo(partidas)
    pos = {c: {j["id"]: i for i, j in enumerate(v)} for c, v in tl.items()}
    elenco = ler_csv(MANUAL / "elenco_clubes.csv")
    financas = ler_csv(MANUAL / "financas_clubes.csv")

    # índice das passagens por clube para achar antecessor e sucessor
    todas = []
    for tec, sps in passagens_brutas.items():
        for sp in sps:
            todas.append({**sp, "coach": tec})

    def passagem_com(clube, mid):
        return next((s for s in todas if s["club"] == clube and mid in s["match_ids"]), None)

    def res_passagem(s, primeiros=None):
        ids = s["match_ids"][:primeiros] if primeiros else s["match_ids"]
        js = [tl[s["club"]][pos[s["club"]][i]] for i in ids if i in pos[s["club"]]]
        return _bloco(js)

    saida = collections.defaultdict(list)
    for tec, sps in passagens_brutas.items():
        ordenadas = sorted(sps, key=lambda s: s["start"])
        for k, sp in enumerate(ordenadas):
            if sp["games"] < MIN_JOGOS_TRABALHO:
                continue
            clube = sp["club"]
            jogos_clube = tl[clube]
            i0 = pos[clube][sp["match_ids"][0]]
            i1 = pos[clube][sp["match_ids"][-1]]
            antes = jogos_clube[:i0]
            depois = jogos_clube[i1 + 1:]
            proprios = [jogos_clube[pos[clube][i]] for i in sp["match_ids"]]

            # chegada
            ano = sp["start"][:4]
            do_ano = [j for j in jogos_clube if j["date"][:4] == ano]
            antes_no_ano = sum(1 for j in do_ano if j["date"] < sp["start"])
            frac = antes_no_ano / len(do_ano) if do_ano else 0
            momento = ("início de temporada" if antes_no_ano == 0 else "começo da temporada" if frac < 0.2
                       else "meio da temporada" if frac < 0.65 else "reta final")
            ultimo = antes[-1] if antes else None
            # antecessor = último técnico com passagem de 10+ jogos antes da chegada; interinos à parte
            interinos, antecessor, vistos = [], None, set()
            for j in reversed(antes):
                if not j["coach"] or j["coach"] == tec or j["coach"] in vistos:
                    continue
                vistos.add(j["coach"])
                s_ant = passagem_com(clube, j["id"])
                if s_ant and s_ant["games"] >= MIN_JOGOS_TRABALHO:
                    antecessor = {"coach": j["coach"], "last": j["date"], "stats": res_passagem(s_ant)}
                    break
                interinos.append(j["coach"])
                if len(vistos) > 4:
                    break
            chegada = {
                "momento": momento, "jogos_no_ano_antes": antes_no_ano,
                "dias_sem_jogo_antes": _dias(ultimo["date"], sp["start"]) if ultimo else None,
                "antes5": _bloco(antes[-5:]), "antes10": _bloco(antes[-10:]), "antes20": _bloco(antes[-20:]),
                "clube_antes38": _bloco(antes[-38:]), "antecessor": antecessor, "passagens_curtas_antes": interinos,
                "folha": _recursos(clube, ano, financas, "folha_futebol_milhoes"),
                "receita": _recursos(clube, ano, financas, "receita_bruta_milhoes"),
                "elenco": _recursos(clube, ano, elenco, "valor_elenco_milhoes_eur"),
            }
            # origem
            anterior = ordenadas[k - 1] if k > 0 else None
            origem = None
            if anterior:
                origem = {"club": anterior["club"], "start": anterior["start"], "end": anterior["end"],
                          "games": anterior["games"], "stats": res_passagem(anterior),
                          "dias_parado": _dias(anterior["end"], sp["start"])}
            # entrega
            fases = {"1-10": proprios[:10], "11-20": proprios[10:20], "21-40": proprios[20:40], "41+": proprios[40:]}
            entrega = {
                "total": _bloco(proprios),
                "casa": _bloco([j for j in proprios if j["home"]]),
                "fora": _bloco([j for j in proprios if not j["home"]]),
                "ligas": _bloco([j for j in proprios if j["competition"] in LIGAS]),
                "copas": _bloco([j for j in proprios if j["competition"] not in LIGAS]),
                "fases": {k2: _bloco(v) for k2, v in fases.items() if v},
            }
            ko = [t for t in ties if not t["secundario"] and t["coaches"].get(clube) == tec
                  and sp["start"] <= t["decisive_date"] <= sp["end"]]
            det = [t for t in ko if t["winner"]]
            entrega["mata_mata"] = {"confrontos": len(ko), "determinados": len(det),
                                    "avancou": sum(1 for t in det if t["winner"] == clube),
                                    "esperado": round(sum(t["p_advance"][clube] for t in det), 2),
                                    "titulos": [{"competition": t["competition"], "season": t["season"]}
                                                for t in ko if t.get("title", {}).get("champion") == clube]}
            # saída, sucessor e legado
            sucessor = None
            for j in depois:
                if not j["coach"] or j["coach"] == tec:
                    continue
                s_suc = passagem_com(clube, j["id"])
                if s_suc and s_suc["games"] >= 5:
                    sucessor = {"coach": j["coach"], "first": j["date"], "stats20": res_passagem(s_suc, 20)}
                    break
            em_curso = not depois
            legado = None if em_curso else {"depois10": _bloco(depois[:10]), "depois20": _bloco(depois[:20])}
            # comparações (pontos por jogo acima do esperado)
            r = entrega["total"]["res"] if entrega["total"] else None
            base_clube = chegada["clube_antes38"]["res"] if chegada["clube_antes38"] else None
            viz = _media([antecessor["stats"]["res"] if antecessor and antecessor["stats"] else None,
                          sucessor["stats20"]["res"] if sucessor and sucessor["stats20"] else None])
            comparacoes = {
                "vs_elo": r,
                "vs_clube_antes": round(r - base_clube, 3) if r is not None and base_clube is not None else None,
                "vs_vizinhos": round(r - viz, 3) if r is not None and viz is not None else None,
            }
            saida[tec].append({
                "club": clube, "start": sp["start"], "end": sp["end"], "games": sp["games"],
                "coverage": sp["coverage"], "max_gap_days": sp.get("max_gap_days", 0), "em_curso": em_curso, "chegada": chegada, "origem": origem,
                "entrega": entrega, "sucessor": sucessor, "legado": legado, "comparacoes": comparacoes})
    for v in saida.values():
        v.sort(key=lambda t: t["start"], reverse=True)
    return dict(saida), tl


def evidencias(nomes_validos, pessoas):
    """Livro de evidências (data/manual/evidencias.csv), ligado à pessoa por nome ou grafia."""
    por_chave = {}
    for p in pessoas.values():
        por_chave[chave_nome(p["nome"])] = p["nome"]
        for g in p["grafias"]:
            por_chave.setdefault(chave_nome(g), p["nome"])
    out = collections.defaultdict(list)
    sem_dono = []
    for l in ler_csv(MANUAL / "evidencias.csv"):
        if not l.get("fonte_url") or l.get("grau", "").upper() not in ("A", "B", "C"):
            sem_dono.append({**l, "motivo": "sem fonte ou grau inválido"})
            continue
        nome = por_chave.get(chave_nome(l["tecnico"]))
        if not nome or nome not in nomes_validos:
            sem_dono.append({**l, "motivo": "técnico não encontrado na base"})
            continue
        out[nome].append({"club": l.get("clube"), "date": l.get("data"), "tema": l.get("tema"), "fato": l.get("fato"),
                          "url": l["fonte_url"], "grau": l["grau"].upper(), "lado": l.get("lado")})
    for v in out.values():
        v.sort(key=lambda e: e["date"] or "", reverse=True)
    return dict(out), sem_dono


def _pct(valores):
    vals = list(valores.values())
    return {k: 100 * (sum(1 for v in vals if v < x) + 0.5 * sum(1 for v in vals if v == x)) / len(vals)
            for k, x in valores.items()}


def nota_framework(scores, dims, trabalhos, por_tecnico):
    """Prévia da nota do framework para os elegíveis ao Score Radar."""
    nomes = list(scores)
    brutos = {d: {} for d in PESOS}
    for n in nomes:
        brutos["resultados"][n] = scores[n]["delta"]
        mm = dims[n]["mata_mata"]
        if mm["determinados"] >= 5:
            brutos["mata_mata"][n] = (mm["avancou"] - mm["esperado"]) / mm["determinados"]
        quentes = [r["res"] for r in por_tecnico[n] if not r["cold"]]
        if len(quentes) >= 15:
            brutos["momentum"][n] = sum(quentes[-15:]) / 15
        leg = [(t["games"], t["legado"]["depois20"]["res"]) for t in trabalhos.get(n, [])
               if t["legado"] and t["legado"]["depois20"] and t["legado"]["depois20"]["res"] is not None]
        if leg:
            brutos["legado"][n] = sum(g * r for g, r in leg) / sum(g for g, _ in leg)
    pct = {d: _pct(v) if len(v) >= 10 else {} for d, v in brutos.items()}
    out = {}
    for n in nomes:
        partes = {d: round(pct[d][n], 1) for d in PESOS if n in pct[d]}
        peso = sum(PESOS[d] for d in partes)
        nota = sum(PESOS[d] * v for d, v in partes.items()) / peso if peso else None
        if peso < 40:
            nota = None  # cobertura insuficiente: não exibe nota para não comparar o incomparável
        out[n] = {"nota": round(nota, 1) if nota is not None else None, "cobertura": peso,
                  "dimensoes": {d: partes.get(d) for d in PESOS}}
    ordem = sorted((n for n in out if out[n]["nota"] is not None), key=lambda n: -out[n]["nota"])
    for i, n in enumerate(ordem):
        out[n]["rank"] = i + 1
    return out
