"""Confrontos de mata-mata, classificação e títulos.

Regras (nenhuma classificação é inferida apenas pelo vencedor de uma partida):
  * um confronto reúne os jogos entre os mesmos dois clubes na mesma fase da mesma
    edição (ida e volta, ou jogo único);
  * o classificado é definido, nesta ordem de evidência:
      1. AVANÇO OBSERVADO: só um dos dois clubes volta a jogar na mesma edição depois
         do confronto. É a evidência mais forte, porque independe de gol fora,
         vantagem do empate ou pênaltis não registrados;
      2. AGREGADO + PÊNALTIS registrados, quando ninguém volta a jogar (final, ou
         edição ainda em andamento). O agregado é comparado ao avanço quando ambos
         existem; divergências ficam marcadas para revisão;
      3. caso contrário, o desfecho fica "não determinado".
  * títulos vêm da final da edição e são conferidos com data/manual/titulos.csv
    (fonte externa por edição). Só há título "confirmado" quando base e fonte batem.
  * o técnico do confronto é quem estava no banco no jogo decisivo (último jogo).
"""
import collections

from comum import MANUAL, ler_csv

MATA_MATA_ESTADUAL = ("quarterfinal", "semifinal", "final")
SECUNDARIOS = ("Troféu do Interior", "Taça Rio", "Troféu Inconfidência", "Taça Independência")
NOMES_FASE = {"final": "Final", "semifinal": "Semifinal", "quarterfinal": "Quartas de final",
              "round_of_16": "Oitavas de final"}


def _fase_api(m):
    if m["source_type"] == "historical_libertadores":
        return m.get("stage") or str(m.get("round") or "")
    return str(m.get("round") or m.get("stage") or "")


def e_mata_mata(m):
    c = m["competition"]
    if c == "br-copa-do-brasil":
        return True
    r = str(m.get("round") or "")
    if c.startswith("conmebol-"):
        return m.get("stage") != "group_stage" and not r.startswith("Group")
    return m.get("stage") in MATA_MATA_ESTADUAL


def secundario(m):
    return any(str(m.get("round") or "").startswith(s) for s in SECUNDARIOS)


def _prob_leg(m, clube):
    """(vitória, empate, derrota) do clube no jogo, pelo Elo pré-jogo."""
    if m["home"] == clube:
        return m["ph"], m["pd"], m["pa"]
    return m["pa"], m["pd"], m["ph"]


def prob_avanco(jogos, clube):
    """Aproximação: cada jogo vale +1/0/−1; empate no total = 50%."""
    dist = {0: 1.0}
    for m in jogos:
        v, e, d = _prob_leg(m, clube)
        nova = collections.Counter()
        for s, p in dist.items():
            nova[s + 1] += p * v
            nova[s] += p * e
            nova[s - 1] += p * d
        dist = nova
    return sum(p for s, p in dist.items() if s > 0) + 0.5 * dist.get(0, 0)


def montar(partidas, pessoas_nome):
    """Devolve (confrontos, titulos, auditoria)."""
    por_ed = collections.defaultdict(list)
    for m in partidas:
        por_ed[(m["competition"], m["season"])].append(m)
    ultimo_jogo = {}  # (comp, season, clube) -> última data
    for (c, s), ms in por_ed.items():
        for m in ms:
            for lado in ("home", "away"):
                k = (c, s, m[lado])
                ultimo_jogo[k] = max(ultimo_jogo.get(k, ""), m["date"])
    grupos = collections.defaultdict(list)
    for m in partidas:
        if not e_mata_mata(m):
            continue
        fase = "" if m["competition"] == "br-copa-do-brasil" else _fase_api(m)
        k = (m["competition"], m["season"], fase, tuple(sorted((m["home"], m["away"]))))
        grupos[k].append(m)

    confrontos = []
    for (comp, temp, fase, times), jogos in grupos.items():
        jogos.sort(key=lambda m: (m["date"], str(m["id"])))
        a, b = times
        ga = sum(m["hg"] if m["home"] == a else m["ag"] for m in jogos)
        gb = sum(m["hg"] if m["home"] == b else m["ag"] for m in jogos)
        dec = jogos[-1]
        pen = None
        if dec.get("hp") is not None and dec.get("ap") is not None:
            pen = {a: dec["hp"] if dec["home"] == a else dec["ap"], b: dec["hp"] if dec["home"] == b else dec["ap"]}
        fim = dec["date"]
        segue_a = ultimo_jogo.get((comp, temp, a), "") > fim
        segue_b = ultimo_jogo.get((comp, temp, b), "") > fim
        agregado = a if ga > gb else b if gb > ga else None
        pen_v = None
        if pen and pen[a] != pen[b]:
            pen_v = a if pen[a] > pen[b] else b
        criterio_jogo = agregado or pen_v
        if segue_a != segue_b:
            vencedor = a if segue_a else b
            metodo = "avanço observado na edição"
            if criterio_jogo and criterio_jogo != vencedor:
                status = "revisar: avanço diverge do agregado/pênaltis"
            elif agregado:
                status = "confirmado: agregado + avanço"
            elif pen_v:
                status = "confirmado: pênaltis + avanço"
            else:
                status = "confirmado: avanço (critério de desempate não registrado)"
        elif not segue_a and not segue_b and criterio_jogo:
            vencedor = criterio_jogo
            metodo = "agregado" if agregado else "pênaltis"
            status = "pelo placar registrado (sem jogo posterior para conferir)"
        else:
            vencedor = None
            metodo = "não determinado"
            status = ("não determinado: os dois clubes seguem na edição" if segue_a and segue_b
                      else "não determinado: empate sem pênaltis registrados")
        stage = dec.get("stage") or next((m.get("stage") for m in jogos if m.get("stage")), None)
        tecnicos = {}
        for clube in (a, b):
            lado = "hc" if dec["home"] == clube else "ac"
            tecnicos[clube] = dec.get(lado)
        outros = {}
        for clube in (a, b):
            nomes = {m.get("hc" if m["home"] == clube else "ac") for m in jogos}
            nomes.discard(None)
            if len(nomes) > 1:
                outros[clube] = sorted(nomes)
        p_a = prob_avanco(jogos, a)
        confrontos.append({
            "id": f"{comp}|{temp}|{fase or stage or ''}|{a}|{b}", "competition": comp, "season": temp,
            "fase_fonte": fase or None, "stage": stage, "secundario": secundario(dec),
            "teams": [a, b], "match_ids": [m["id"] for m in jogos], "legs": len(jogos),
            "aggregate": {a: ga, b: gb}, "penalties": pen, "winner": vencedor, "method": metodo, "status": status,
            "decisive_date": fim, "coaches": tecnicos, "coaches_by_leg": outros,
            "p_advance": {a: round(p_a, 3), b: round(1 - p_a, 3)},
        })

    confrontos.sort(key=lambda t: (t["competition"], t["season"], t["decisive_date"], t["teams"]))
    for i, t in enumerate(confrontos):
        t["id"] = f"t{i + 1}"

    # fases da Copa do Brasil sem rótulo: profundidade a partir da final pela cadeia de avanço
    por_ed_conf = collections.defaultdict(list)
    for t in confrontos:
        por_ed_conf[(t["competition"], t["season"])].append(t)
    for (comp, temp), ts in por_ed_conf.items():
        ts.sort(key=lambda t: t["decisive_date"])
        if comp != "br-copa-do-brasil":
            continue
        principais = [t for t in ts if not t["secundario"]]
        if not principais:
            continue
        ultimo = principais[-1]
        final_presente = len(ultimo["match_ids"]) == 2 and not any(
            ultimo_jogo.get((comp, temp, c), "") > ultimo["decisive_date"] for c in ultimo["teams"])
        prof = {}
        if final_presente:
            prof[ultimo["id"]] = 0
            fila = [ultimo]
            while fila:
                atual = fila.pop()
                for t in principais:
                    if t["id"] in prof or t["decisive_date"] >= atual["decisive_date"]:
                        continue
                    if t["winner"] in atual["teams"]:
                        # o vencedor de t jogou 'atual' como próximo confronto?
                        prox = [u for u in principais if t["winner"] in u["teams"] and u["decisive_date"] > t["decisive_date"]]
                        if prox and prox[0]["id"] == atual["id"]:
                            prof[t["id"]] = prof[atual["id"]] + 1
                            fila.append(t)
        rot = {0: "final", 1: "semifinal", 2: "quarterfinal", 3: "round_of_16"}
        for t in principais:
            if not t["stage"] and t["id"] in prof:
                t["stage"] = rot.get(prof[t["id"]], f"fase_{prof[t['id']]}_antes_da_final")
                t["stage_inferido"] = True

    # títulos
    oficiais = {(l["competicao"], int(l["temporada"])): l for l in ler_csv(MANUAL / "titulos.csv")}
    titulos, auditoria = [], []
    edicoes = sorted(por_ed_conf)
    for (comp, temp) in edicoes:
        ts = [t for t in por_ed_conf[(comp, temp)] if not t["secundario"]]
        finais = [t for t in ts if t["stage"] == "final"]
        final = max(finais, key=lambda t: t["decisive_date"]) if finais else None
        if final and any(ultimo_jogo.get((comp, temp, c), "") > final["decisive_date"] for c in final["teams"]):
            final = None
        ofc = oficiais.get((comp, temp))
        campeao_base = final["winner"] if final else None
        if ofc and final and campeao_base == ofc["campeao"]:
            status = "confirmado: final na base + fonte externa"
        elif ofc and final and campeao_base and campeao_base != ofc["campeao"]:
            status = "divergente: base e fonte externa discordam"
        elif ofc and final:
            status = "fonte externa (desfecho da final não determinado na base)"
        elif ofc:
            status = "fonte externa (final ausente da base)"
        elif final and campeao_base:
            status = "somente base (sem fonte externa cadastrada)"
        else:
            continue
        campeao = ofc["campeao"] if ofc else campeao_base
        tecnico = None
        if final and campeao in final["teams"]:
            tecnico = final["coaches"].get(campeao)
        if final:
            final["title"] = {"champion": campeao, "status": status}
        titulos.append({"competition": comp, "season": temp, "champion": campeao, "coach": tecnico,
                        "runner_up": (next((c for c in final["teams"] if c != campeao), None) if final else None),
                        "final_id": final["id"] if final else None, "status": status,
                        "source_url": ofc["fonte_url"] if ofc else None})
    # edições da lista oficial que não estão na base (ex.: Libertadores 2025): registradas só na auditoria
    for (comp, temp), l in oficiais.items():
        if (comp, temp) not in por_ed_conf:
            auditoria.append({"tipo": "edição fora da base", "competicao": comp, "temporada": temp,
                              "campeao": l["campeao"], "fonte": l["fonte_url"]})
    cont = collections.Counter(t["status"].split(":")[0] for t in confrontos)
    resumo = {"confrontos": len(confrontos), "por_status": dict(cont),
              "titulos": len(titulos), "titulos_confirmados": sum(t["status"].startswith("confirmado") for t in titulos),
              "titulos_divergentes": [t for t in titulos if t["status"].startswith("divergente")]}
    return confrontos, titulos, {"resumo": resumo, "fora_da_base": auditoria}
