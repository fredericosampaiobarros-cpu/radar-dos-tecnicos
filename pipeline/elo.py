"""Modelo Elo-Davidson de clubes (mesmos parâmetros da versão 3.0).

Reproduz exatamente as expectativas da versão 3.0 quando aplicado aos mesmos ids
de clube (verificado em pipeline/testes.py). Na versão 4 ele roda sobre os clubes
já unificados, o que evita recomeços indevidos de histórico (ex.: Athletico-PR
tinha três ids diferentes entre Série A, Copa do Brasil e Libertadores).

Mudança da v4: finais em jogo único da CONMEBOL (a partir de 2019) são tratadas
como campo neutro, sem vantagem de mando.
"""
import collections
import math

PARAMS = {"k": 36, "home_advantage": 80, "draw_parameter": 0.8, "initial_elo": 1500,
          "annual_retention": 0.85, "cold_start_games": 10}


def probabilidades(r_casa, r_fora, mando):
    pc = 10 ** ((r_casa + mando) / 400)
    pf = 10 ** (r_fora / 400)
    nu = PARAMS["draw_parameter"]
    den = pc + pf + nu * math.sqrt(pc * pf)
    return pc / den, nu * math.sqrt(pc * pf) / den, pf / den


def neutro(m):
    return (m["competition"] in ("conmebol-libertadores", "conmebol-sudamericana")
            and m.get("stage") == "final" and m["season"] >= 2019)


def rodar(partidas, neutro_finais=True):
    """Preenche m['rxh'], m['rxa'] (pontos esperados), m['ph'], m['pd'], m['pa'],
    m['eh'], m['ea'] (Elo pré-jogo) e m['cold']."""
    k, inicial, ret = PARAMS["k"], PARAMS["initial_elo"], PARAMS["annual_retention"]
    r = collections.defaultdict(lambda: float(inicial))
    jogos = collections.Counter()
    por_data = collections.defaultdict(list)
    for m in partidas:
        por_data[m["date"]].append(m)
    ano = None
    for data in sorted(por_data):
        a = int(data[:4])
        if ano is not None and a != ano:
            for c in r:
                r[c] = inicial + ret * (r[c] - inicial)
        ano = a
        delta = collections.Counter()
        for m in sorted(por_data[data], key=lambda x: str(x["id"])):
            h, w = m["home"], m["away"]
            mando = 0 if (neutro_finais and neutro(m)) else PARAMS["home_advantage"]
            pv, pe, pd = probabilidades(r[h], r[w], mando)
            m["ph"], m["pd"], m["pa"] = round(pv, 6), round(pe, 6), round(pd, 6)
            m["rxh"], m["rxa"] = round(3 * pv + pe, 6), round(3 * pd + pe, 6)
            m["eh"], m["ea"] = round(r[h], 1), round(r[w], 1)
            m["cold"] = jogos[h] < PARAMS["cold_start_games"] or jogos[w] < PARAMS["cold_start_games"]
            s = 1 if m["hg"] > m["ag"] else 0.5 if m["hg"] == m["ag"] else 0
            e = pv + 0.5 * pe
            delta[h] += k * (s - e)
            delta[w] -= k * (s - e)
        for m in por_data[data]:
            jogos[m["home"]] += 1
            jogos[m["away"]] += 1
        for c, v in delta.items():
            r[c] += v
    return dict(r)


def validar(partidas, anos_teste=(2024, 2025, 2026)):
    """Log loss fora da amostra de seleção de parâmetros (2022–2023)."""
    ll = base = n = 0
    freq = collections.Counter()
    for m in partidas:
        if m["season"] in (2022, 2023):
            freq["H" if m["hg"] > m["ag"] else "D" if m["hg"] == m["ag"] else "A"] += 1
    tot = sum(freq.values()) or 1
    f = {k: v / tot for k, v in freq.items()}
    for m in partidas:
        if m["season"] not in anos_teste:
            continue
        o = "H" if m["hg"] > m["ag"] else "D" if m["hg"] == m["ag"] else "A"
        p = {"H": m["ph"], "D": m["pd"], "A": m["pa"]}[o]
        ll -= math.log(max(p, 1e-12))
        base -= math.log(max(f.get(o, 1e-12), 1e-12))
        n += 1
    return {"matches": n, "logloss": ll / n if n else None, "baseline_logloss": base / n if n else None}
