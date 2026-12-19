"""Score Radar de resultados, incerteza do ranking, passagens registradas e dimensões.

O Score Radar mantém a fórmula editorial da versão 3.0:
    60% histórico ajustado + 25% últimos 20 jogos ajustados + 15% regularidade,
cada componente convertido em percentil entre os técnicos elegíveis.

Mudanças da versão 4 (todas para deixar a comparação mais justa e verificável):
  * entra só quem tem identidade sem conflito (ver identidade.py) e 30+ jogos na nota;
  * jogos em que algum dos clubes tinha menos de 10 jogos anteriores no modelo Elo
    ("partida fria") ficam fora da nota: a expectativa desses jogos é pouco confiável
    e favorecia sistematicamente clubes grandes contra estreantes na Copa do Brasil;
  * reamostragem (bootstrap, 400 repetições, semente fixa) gera uma faixa provável de
    posição (percentis 10–90) e uma faixa da própria nota;
  * a mesma nota é calculada também só com a Série A, para comparação.
"""
import collections
import math
import random
import statistics

MIN_JOGOS = 30
B = 400
SEMENTE = 20261021
PESOS = {"historical": 0.60, "recent": 0.25, "regularity": 0.15}


def lados(partidas):
    """Uma linha por técnico e jogo (só lados com técnico identificado)."""
    out = collections.defaultdict(list)
    for m in partidas:
        for casa in (True, False):
            nome = m["hc"] if casa else m["ac"]
            if not nome:
                continue
            gf, ga = (m["hg"], m["ag"]) if casa else (m["ag"], m["hg"])
            pts = 3 if gf > ga else 1 if gf == ga else 0
            x = m["rxh"] if casa else m["rxa"]
            out[nome].append({
                "id": m["id"], "date": m["date"], "season": m["season"], "competition": m["competition"],
                "club": m["home"] if casa else m["away"], "opp": m["away"] if casa else m["home"],
                "pts": pts, "x": x, "res": pts - x, "cold": m["cold"],
                "elo": m["eh"] if casa else m["ea"], "elo_opp": m["ea"] if casa else m["eh"]})
    for g in out.values():
        g.sort(key=lambda r: (r["date"], str(r["id"])))
    return out


def _componentes(res, blocos, recentes):
    n = len(res)
    h = (sum(res) / n) * n / (n + 30)
    nr = len(recentes)
    r = (sum(recentes) / nr) * nr / (nr + 10)
    pos = sum(1 for b in blocos if sum(b) / len(b) > 0)
    c = (pos + 1) / (len(blocos) + 2)
    return h, r, c


def _percentis(valores):
    vals = list(valores.values())
    n = len(vals)
    out = {}
    for k, x in valores.items():
        menor = sum(1 for v in vals if v < x - 1e-12)
        igual = sum(1 for v in vals if abs(v - x) <= 1e-12)
        out[k] = 100 * (menor + 0.5 * igual) / n
    return out


def calcular(por_tecnico, elegivel, filtro=None):
    """Score para um recorte (filtro sobre as linhas). Devolve dict nome -> resultado."""
    dados = {}
    for nome, g in por_tecnico.items():
        if not elegivel(nome):
            continue
        linhas = [r for r in g if not r["cold"] and r["x"] is not None and (filtro is None or filtro(r))]
        if len(linhas) < MIN_JOGOS:
            continue
        grupos = collections.defaultdict(list)
        for r in linhas:
            grupos[(r["club"], r["season"])].append(r["res"])
        blocos = [v for v in grupos.values() if len(v) >= 10]
        dados[nome] = {"res": [r["res"] for r in linhas], "blocos": blocos,
                       "recentes": [r["res"] for r in linhas[-20:]], "linhas": linhas}
    if not dados:
        return {}
    comp = {n: _componentes(d["res"], d["blocos"], d["recentes"]) for n, d in dados.items()}
    ph = _percentis({n: c[0] for n, c in comp.items()})
    pr = _percentis({n: c[1] for n, c in comp.items()})
    pc = _percentis({n: c[2] for n, c in comp.items()})
    total = {n: PESOS["historical"] * ph[n] + PESOS["recent"] * pr[n] + PESOS["regularity"] * pc[n] for n in comp}
    ordem = sorted(total, key=lambda n: -total[n])
    posicao = {n: i + 1 for i, n in enumerate(ordem)}

    # bootstrap: reamostra jogos dentro de cada técnico (e dentro de cada bloco)
    rng = random.Random(SEMENTE)
    pos_b = collections.defaultdict(list)
    tot_b = collections.defaultdict(list)
    nomes = list(dados)
    for _ in range(B):
        cb = {}
        for n in nomes:
            d = dados[n]
            res = d["res"]
            amostra = [res[rng.randrange(len(res))] for _ in res]
            rec = d["recentes"]
            amostra_r = [rec[rng.randrange(len(rec))] for _ in rec]
            blocos = [[b[rng.randrange(len(b))] for _ in b] for b in d["blocos"]]
            cb[n] = _componentes(amostra, blocos, amostra_r)
        bh = _percentis({n: c[0] for n, c in cb.items()})
        br = _percentis({n: c[1] for n, c in cb.items()})
        bc = _percentis({n: c[2] for n, c in cb.items()})
        tb = {n: PESOS["historical"] * bh[n] + PESOS["recent"] * br[n] + PESOS["regularity"] * bc[n] for n in nomes}
        for i, n in enumerate(sorted(nomes, key=lambda n: -tb[n])):
            pos_b[n].append(i + 1)
            tot_b[n].append(tb[n])

    def q(lst, p):
        s = sorted(lst)
        return s[min(len(s) - 1, max(0, int(round(p * (len(s) - 1)))))]

    out = {}
    for n, d in dados.items():
        linhas = d["linhas"]
        res = d["res"]
        media = sum(res) / len(res)
        dp = statistics.pstdev(res) if len(res) > 1 else 0
        ep = dp / math.sqrt(len(res))
        largura = q(pos_b[n], 0.9) - q(pos_b[n], 0.1)
        nconf = len(linhas)
        if nconf >= 100 and largura <= len(dados) * 0.25:
            confianca = "alta"
        elif nconf >= 50 and largura <= len(dados) * 0.5:
            confianca = "média"
        else:
            confianca = "baixa"
        out[n] = {
            "n": nconf, "last": linhas[-1]["date"], "first": linhas[0]["date"],
            "competitions": len({r["competition"] for r in linhas}),
            "by_competition": dict(collections.Counter(r["competition"] for r in linhas)),
            "delta": round(media, 4), "se": round(ep, 4),
            "ci80": [round(media - 1.2816 * ep, 4), round(media + 1.2816 * ep, 4)],
            "recentDelta": round(sum(d["recentes"]) / len(d["recentes"]), 4),
            "blocks": len(d["blocos"]), "positiveBlocks": sum(1 for b in d["blocos"] if sum(b) > 0),
            "historical": round(ph[n], 2), "recent": round(pr[n], 2), "regularity": round(pc[n], 2),
            "total": round(total[n], 2), "rank": posicao[n],
            "rank_p10": q(pos_b[n], 0.1), "rank_p90": q(pos_b[n], 0.9),
            "total_p10": round(q(tot_b[n], 0.1), 1), "total_p90": round(q(tot_b[n], 0.9), 1),
            "confidence": confianca, "eligible_total": len(dados),
        }
    return out


# ------------------------------------------------------------------ passagens registradas
def passagens(partidas, por_tecnico):
    """Sequências contínuas no banco de um clube (não são datas de contrato).

    Uma sequência continua enquanto os jogos do clube têm o mesmo técnico ou técnico
    não identificado. Até 5 jogos com outro nome no banco, seguidos da volta do mesmo
    técnico em até 180 dias, são tratados como interino/suspensão e não encerram a passagem.
    """
    por_clube = collections.defaultdict(list)
    for m in partidas:
        for casa in (True, False):
            por_clube[m["home"] if casa else m["away"]].append(
                (m["date"], str(m["id"]), m["hc"] if casa else m["ac"], m, casa))
    for v in por_clube.values():
        v.sort(key=lambda t: (t[0], t[1]))
    out = collections.defaultdict(list)
    for clube, jogos in por_clube.items():
        nomes = [j[2] for j in jogos]
        i = 0
        n = len(jogos)
        while i < n:
            t = nomes[i]
            if not t:
                i += 1
                continue
            ini = i
            fim = i
            j = i + 1
            outros = 0
            while j < n:
                if nomes[j] == t:
                    fim = j
                    j += 1
                    continue
                if nomes[j] is None:
                    j += 1
                    continue
                # outro nome: interino/suspensão se, depois de no máximo 5 jogos com outro nome
                # (jogos sem técnico na fonte não contam), o próximo técnico registrado volta a ser t,
                # em até 180 dias (cobre férias e estaduais sem técnico na base)
                k, cont, ult_outro = j, 0, jogos[j][0]
                while k < n and nomes[k] != t and cont <= 5 and _dias(jogos[fim][0], jogos[k][0]) <= 180:
                    if nomes[k]:
                        cont += 1
                        ult_outro = jogos[k][0]
                    k += 1
                volta = k < n and nomes[k] == t and cont <= 5
                # o outro nome precisa estar colado à saída (até 45 dias) ou o técnico voltar em até 60 dias;
                # do contrário é troca de técnico de verdade (ex.: Cuca sai, Eduardo Baptista assume, Cuca volta)
                if volta and (_dias(jogos[fim][0], ult_outro) <= 45 or _dias(jogos[fim][0], jogos[k][0]) <= 60):
                    outros += cont
                    j = k
                    continue
                break
            trecho = jogos[ini:fim + 1]
            proprios = [x for x in trecho if x[2] == t]
            sem = sum(1 for x in trecho if x[2] is None)
            datas = [x[0] for x in proprios]
            lacuna = max((_dias(a, b) for a, b in zip(datas, datas[1:])), default=0)
            out[t].append({"club": clube, "start": trecho[0][0], "end": trecho[-1][0], "max_gap_days": lacuna,
                           "games": len(proprios), "unknown": sem, "others": outros,
                           "coverage": round(len(proprios) / len(trecho), 3),
                           "match_ids": [x[3]["id"] for x in proprios]})
            i = fim + 1
    for t in out:
        out[t].sort(key=lambda s: s["start"])
    return out


def _dias(a, b):
    from datetime import date
    return abs((date.fromisoformat(b) - date.fromisoformat(a)).days)


def resumo_passagem(sp, linhas_por_id):
    g = [linhas_por_id[i] for i in sp["match_ids"] if i in linhas_por_id]
    def bloco(k):
        x = g[:k]
        if len(x) < k:
            return None
        return {"ppg": round(sum(r["pts"] for r in x) / k, 3),
                "res": round(sum(r["res"] for r in x if not r["cold"]) / max(1, sum(1 for r in x if not r["cold"])), 3)}
    quentes = [r for r in g if not r["cold"]]
    return {**{k: v for k, v in sp.items() if k != "match_ids"},
            "ppg": round(sum(r["pts"] for r in g) / len(g), 3) if g else None,
            "res": round(sum(r["res"] for r in quentes) / len(quentes), 3) if quentes else None,
            "first5": bloco(5), "first10": bloco(10), "first20": bloco(20)}


# ------------------------------------------------------------------ dimensões
def dimensoes(nome, linhas, sps, confrontos_tec, titulos_tec, cortes_elo):
    quentes = [r for r in linhas if not r["cold"]]
    def media(lst):
        return round(sum(r["res"] for r in lst) / len(lst), 3) if lst else None
    faixas = {"forte": [], "intermediario": [], "fraco": []}
    for r in quentes:
        if r["elo"] >= cortes_elo[1]:
            faixas["forte"].append(r)
        elif r["elo"] >= cortes_elo[0]:
            faixas["intermediario"].append(r)
        else:
            faixas["fraco"].append(r)
    det = [c for c in confrontos_tec if c["winner"]]
    avancou = sum(1 for c in det if c["winner"] == c["club"])
    esperado = sum(c["p"] for c in det)
    tamanhos = [s["games"] for s in sps]
    return {
        "expectativa": {"status": "disponível", "n": len(quentes), "res": media(quentes)},
        "momento": {"status": "disponível", "n": min(10, len(quentes)), "res": media(quentes[-10:]),
                    "last": quentes[-1]["date"] if quentes else None},
        "contexto": {"status": "aproximação", "n": len(quentes),
                     "elo_clube": round(sum(r["elo"] for r in quentes) / len(quentes)) if quentes else None,
                     "elo_adversario": round(sum(r["elo_opp"] for r in quentes) / len(quentes)) if quentes else None},
        "adequacao": {"status": "aproximação",
                      "faixas": {k: {"n": len(v), "res": media(v)} for k, v in faixas.items()}},
        "tempo": {"status": "aproximação", "passagens": len(sps),
                  "mediana_jogos": statistics.median(tamanhos) if tamanhos else None,
                  "maior": max(sps, key=lambda s: s["games"]) if sps else None},
        "mata_mata": {"status": "disponível", "confrontos": len(confrontos_tec), "determinados": len(det),
                      "avancou": avancou, "esperado": round(esperado, 1), "titulos": titulos_tec},
        "elenco": {"status": "sem dados"}, "financas": {"status": "sem dados"},
        "estilo": {"status": "sem dados"}, "desenvolvimento": {"status": "sem dados"},
    }
