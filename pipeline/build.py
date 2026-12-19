"""Constrói a base final e o index.html publicado.

    python pipeline/build.py

Lê data/base (histórico preservado da v3.0), data/coleta (jogos novos e técnicos
complementares coletados automaticamente) e data/manual (curadoria com fonte),
e grava:
  * index.html (site completo, dados embutidos em gzip/base64);
  * data/gerado/radar.json.gz (a mesma base, para conferência);
  * relatorios/*.csv e relatorios/resumo.md (auditoria legível).
"""
import base64
import collections
import datetime as dt
import gzip
import json
import statistics

import confrontos as CF
import elo
import identidade
import score as S
import trabalhos as TR
from comum import (BASE, COLETA, DADOS, MANUAL, RAIZ, RELATORIOS, SITE, gravar_csv, gravar_json,
                   ler_csv, ler_json, limpar_nome)

VERSAO = "radar-4.0"


def carregar():
    partidas = ler_json(BASE / "partidas.json.gz")
    clubes = ler_json(BASE / "clubes.json")
    comps = ler_json(BASE / "competicoes.json")
    vistos = {m["id"] for m in partidas}
    novas = ler_json(COLETA / "partidas_novas.json", []) or []
    for m in novas:
        if m["id"] not in vistos:
            partidas.append(m)
            vistos.add(m["id"])
    for c, info in (ler_json(COLETA / "clubes_novos.json", {}) or {}).items():
        clubes.setdefault(c, info)
    # técnicos complementares (API-Football: escalações) — só preenchem lados vazios
    extra = ler_json(COLETA / "api_tecnicos.json", {}) or {}
    preenchidos = 0
    por_api = {m.get("api_id"): m for m in partidas if m.get("api_id")}
    for api_id, lados in extra.get("fixtures", {}).items():
        m = por_api.get(int(api_id))
        if not m:
            continue
        for lado, campo in (("home", "hc"), ("away", "ac")):
            nome = limpar_nome((lados.get(lado) or {}).get("coach"))
            if nome and not m.get(campo):
                m[campo] = nome
                m[campo + "_api_id"] = (lados.get(lado) or {}).get("coach_id")
                m.setdefault("coach_source", {})[lado] = "api-football lineups"
                preenchidos += 1
    # partidas cadastradas à mão (com fonte obrigatória)
    for l in ler_csv(MANUAL / "partidas_manuais.csv"):
        if not l.get("fonte_url"):
            continue
        mid = "manual-" + "-".join([l["competicao"], l["data"], l["mandante"].split(":")[-1], l["visitante"].split(":")[-1]])
        if mid in vistos:
            continue
        num = lambda x: int(x) if (x or "").strip().isdigit() else None
        partidas.append({"id": mid, "date": l["data"], "season": int(l["data"][:4]), "competition": l["competicao"],
                         "home": l["mandante"], "away": l["visitante"], "hg": int(l["gols_mandante"]),
                         "ag": int(l["gols_visitante"]), "hp": num(l.get("penaltis_mandante")),
                         "ap": num(l.get("penaltis_visitante")), "hc": l.get("tecnico_mandante") or None,
                         "ac": l.get("tecnico_visitante") or None, "hr": l.get("tecnico_mandante") or None,
                         "ar": l.get("tecnico_visitante") or None, "round": l.get("fase") or None,
                         "stage": (l.get("fase") if l.get("fase") in ("final", "semifinal", "quarterfinal", "round_of_16") else None), "source": l["fonte_url"], "source_type": "manual",
                         "additional_sources": [], "xh": None, "xa": None})
        vistos.add(mid)
    # atribuições manuais com fonte
    for l in ler_csv(MANUAL / "tecnicos_partidas.csv"):
        alvo = next((m for m in partidas if m["id"] == l["partida_id"]), None)
        if alvo and l.get("fonte_url"):
            campo = "hc" if l["lado"] == "mandante" else "ac"
            alvo[campo] = l["tecnico"]
            alvo["hr" if campo == "hc" else "ar"] = l["tecnico"]
            alvo.setdefault("coach_source", {})["home" if campo == "hc" else "away"] = l["fonte_url"]
    return partidas, clubes, comps, {"novas_coletadas": len(novas), "tecnicos_api_preenchidos": preenchidos}


def duplicatas(partidas):
    vistos = collections.defaultdict(list)
    for m in partidas:
        vistos[(m["date"], m["competition"], m["home"], m["away"])].append(m["id"])
    return [v for v in vistos.values() if len(v) > 1]


def main():
    partidas, clubes, comps, info_coleta = carregar()
    aud_clubes = identidade.canonizar_clubes(partidas, clubes)
    dup = duplicatas(partidas)
    if dup:
        # mesma partida vinda de duas fontes depois da unificação: mantém a primeira
        remover = {i for grupo in dup for i in grupo[1:]}
        partidas = [m for m in partidas if m["id"] not in remover]
    pessoas, aud_tec = identidade.resolver_tecnicos(partidas)
    nome_de = {pid: p["nome"] for pid, p in pessoas.items()}
    for m in partidas:
        m["hc"] = nome_de.get(m.pop("hpid", None))
        m["ac"] = nome_de.get(m.pop("apid", None))
    partidas.sort(key=lambda m: (m["date"], str(m["id"])))
    for m in partidas:
        # a v3.0 marcava todos os jogos da Copa do Brasil como "Volta" (campo incorreto na origem)
        if m["competition"] == "br-copa-do-brasil" and m.get("round") == "Volta":
            m["round"] = None
    elo.rodar(partidas)
    validacao = elo.validar(partidas)

    ties, titulos, aud_ties = CF.montar(partidas, nome_de)
    tie_de = {}
    for t in ties:
        for i in t["match_ids"]:
            tie_de[i] = t["id"]

    por_tecnico = S.lados(partidas)
    status_de = {p["nome"]: p["status"] for p in pessoas.values()}
    elegivel = lambda n: status_de.get(n) != "conflito"
    scores = S.calcular(por_tecnico, elegivel)
    scores_a = S.calcular(por_tecnico, elegivel, filtro=lambda r: r["competition"] == "br-serie-a")

    # passagens e dimensões
    sps = S.passagens(partidas, por_tecnico)
    linhas_id = {n: {r["id"]: r for r in g} for n, g in por_tecnico.items()}
    elos = sorted(r["elo"] for g in por_tecnico.values() for r in g if not r["cold"])
    cortes = (elos[len(elos) // 3], elos[2 * len(elos) // 3])
    conf_tec = collections.defaultdict(list)
    for t in ties:
        if t["secundario"]:
            continue
        for clube, tec in t["coaches"].items():
            if tec:
                conf_tec[tec].append({"id": t["id"], "club": clube, "winner": t["winner"], "p": t["p_advance"][clube]})
    tit_tec = collections.defaultdict(list)
    for t in titulos:
        if t["coach"] and t["status"].startswith(("confirmado", "fonte externa")):
            tit_tec[t["coach"]].append({"competition": t["competition"], "season": t["season"], "club": t["champion"]})
    stints, dims = {}, {}
    for nome, g in por_tecnico.items():
        resumo = [S.resumo_passagem(sp, linhas_id[nome]) for sp in sps.get(nome, [])]
        stints[nome] = resumo
        dims[nome] = S.dimensoes(nome, g, resumo, conf_tec.get(nome, []), tit_tec.get(nome, []), cortes)

    # framework: análise por trabalho, nota prévia e livro de evidências
    trabalhos, _ = TR.analisar(partidas, sps, ties)
    framework = TR.nota_framework(scores, dims, trabalhos, por_tecnico)
    evid, evid_rejeitadas = TR.evidencias(set(por_tecnico), pessoas)
    gravar_csv(RELATORIOS / "evidencias_rejeitadas.csv", evid_rejeitadas,
               ["tecnico", "clube", "data", "tema", "fato", "fonte_url", "grau", "lado", "motivo"])

    # cobertura
    cob = collections.defaultdict(lambda: {"games": 0, "coaches": 0, "latest": ""})
    for m in partidas:
        c = cob[(m["competition"], m["season"])]
        c["games"] += 1
        c["coaches"] += bool(m["hc"]) + bool(m["ac"])
        c["latest"] = max(c["latest"], m["date"])
    coverage = [{"competition": k[0], "season": k[1], **v} for k, v in sorted(cob.items())]
    por_comp = collections.defaultdict(lambda: [0, 0, set()])
    for c in coverage:
        x = por_comp[c["competition"]]
        x[0] += c["games"]
        x[1] += c["coaches"]
        x[2].add(c["season"])
    coverage_comp = [{"competition": k, "games": v[0], "coach_sides": v[1], "sides": 2 * v[0],
                      "seasons": sorted(v[2])} for k, v in por_comp.items()]

    usados = {m["home"] for m in partidas} | {m["away"] for m in partidas}
    vinculos = [{"coach": l["tecnico"], "club": l["clube"], "start": l["inicio"], "end": l["fim"] or None,
                 "start_source_url": l["fonte_inicio"], "source_url": l["fonte_fim"], "note": l.get("observacao", "")}
                for l in ler_csv(MANUAL / "vinculos.csv")]
    nomes = sorted(por_tecnico, key=lambda n: n.lower())
    latest = max(m["date"] for m in partidas)
    sides = sum(bool(m["hc"]) + bool(m["ac"]) for m in partidas)
    people = {p["nome"]: {"status": p["status"], "grafias": p["grafias"], "n_grafias": p["n_grafias"],
                          "conflitos": p["conflitos"]} for p in pessoas.values() if p["nome"] in por_tecnico}
    db = {
        "version": VERSAO, "built_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
        "latest": latest, "competitions": comps,
        "clubs": {k: {"name": v["name"], "uf": v.get("uf")} for k, v in clubes.items() if k in usados},
        "matches": [{k: m.get(k) for k in ("id", "date", "season", "competition", "home", "away", "hg", "ag",
                                           "hp", "ap", "hc", "ac", "round", "stage", "source", "source_type",
                                           "api_id", "xh", "xa", "rxh", "rxa", "cold")}
                    | ({"tie": tie_de[m["id"]]} if m["id"] in tie_de else {}) for m in partidas],
        "names": nomes, "people": people, "scores": scores, "scores_serie_a": scores_a,
        "ties": ties, "titles": titulos, "stints": stints, "dims": dims, "spells": vinculos,
        "works": trabalhos, "framework": framework, "evidence": evid,
        "framework_meta": {"weights": TR.PESOS, "names": TR.NOMES, "min_games": TR.MIN_JOGOS_TRABALHO},
        "coverage": coverage, "coverage_comp": coverage_comp,
        "elo_cuts": cortes,
        "results_model": {"name": "Elo-Davidson multicompetição", **elo.PARAMS, "selection_years": [2022, 2023],
                          "test_years": [2024, 2025, 2026], "validation": validacao,
                          "score_weights": S.PESOS, "minimum_games": S.MIN_JOGOS, "bootstrap": S.B},
        "model": ler_json(BASE / "modelo_serie_a_antigo.json"),
        "audit": {
            "matches": len(partidas), "sides": 2 * len(partidas), "coach_sides": sides,
            "people": len(people), "people_status": dict(collections.Counter(p["status"] for p in people.values())),
            "club_aliases_applied": len(aud_clubes), "duplicates_removed": sum(len(g) - 1 for g in dup),
            "identity_links": len(aud_tec["ligacoes"]), "identity_review": len(aud_tec["revisar"]),
            "ties": aud_ties["resumo"], "outside_base_titles": aud_ties["fora_da_base"],
            "eligible": len(scores), "eligible_serie_a": len(scores_a), **info_coleta,
        },
    }
    # mantém a data de geração quando o conteúdo não mudou (evita publicações vazias)
    anterior = ler_json(DADOS / "gerado" / "radar.json.gz")
    if anterior and {**anterior, "built_at": None} == json.loads(json.dumps({**db, "built_at": None}, ensure_ascii=False)):
        db["built_at"] = anterior["built_at"]
    gravar_json(DADOS / "gerado" / "radar.json.gz", db, compacto=True)

    # relatórios legíveis
    gravar_csv(RELATORIOS / "identidade_tecnicos.csv", sorted(aud_tec["pessoas"], key=lambda p: -p["jogos"]),
               ["id", "nome", "status", "jogos", "grafias", "datas_em_conflito"])
    gravar_csv(RELATORIOS / "identidade_ligacoes.csv", aud_tec["ligacoes"], ["grafia", "pessoa", "metodo", "evidencia"])
    gravar_csv(RELATORIOS / "identidade_revisar.csv", aud_tec["revisar"],
               ["pessoa_a", "grafia_a", "pessoa_b", "grafia_b", "motivo"])
    gravar_csv(RELATORIOS / "clubes_unificados.csv", aud_clubes,
               ["alias", "nome_alias", "canonico", "nome_canonico", "lados_de_partida", "motivo"])
    nome_clube = lambda c: clubes.get(c, {}).get("name", c)
    gravar_csv(RELATORIOS / "confrontos.csv", [
        {"competicao": comps.get(t["competition"]), "temporada": t["season"], "fase": t["stage"] or t["fase_fonte"] or "",
         "clube_a": nome_clube(t["teams"][0]), "clube_b": nome_clube(t["teams"][1]),
         "agregado": f'{t["aggregate"][t["teams"][0]]}-{t["aggregate"][t["teams"][1]]}',
         "penaltis": (f'{t["penalties"][t["teams"][0]]}-{t["penalties"][t["teams"][1]]}' if t["penalties"] else ""),
         "classificado": nome_clube(t["winner"]) if t["winner"] else "", "status": t["status"],
         "tecnico_a": t["coaches"].get(t["teams"][0]) or "", "tecnico_b": t["coaches"].get(t["teams"][1]) or "",
         "jogos": " ".join(t["match_ids"])} for t in ties],
        ["competicao", "temporada", "fase", "clube_a", "clube_b", "agregado", "penaltis", "classificado", "status",
         "tecnico_a", "tecnico_b", "jogos"])
    gravar_csv(RELATORIOS / "titulos.csv", [
        {"competicao": comps.get(t["competition"]), "temporada": t["season"], "campeao": nome_clube(t["champion"]),
         "vice": nome_clube(t["runner_up"]) if t["runner_up"] else "", "tecnico_no_jogo_decisivo": t["coach"] or "",
         "status": t["status"], "fonte": t["source_url"] or ""} for t in titulos],
        ["competicao", "temporada", "campeao", "vice", "tecnico_no_jogo_decisivo", "status", "fonte"])
    gravar_csv(RELATORIOS / "ranking.csv", [
        {"posicao": s["rank"], "tecnico": n, "score": s["total"], "faixa_posicao": f'{s["rank_p10"]}–{s["rank_p90"]}',
         "faixa_score": f'{s["total_p10"]}–{s["total_p90"]}', "confianca": s["confidence"], "jogos_na_nota": s["n"],
         "pontos_acima_esperado_jogo": s["delta"], "ic80": f'{s["ci80"][0]} a {s["ci80"][1]}',
         "identidade": people[n]["status"]} for n, s in sorted(scores.items(), key=lambda x: x[1]["rank"])],
        ["posicao", "tecnico", "score", "faixa_posicao", "faixa_score", "confianca", "jogos_na_nota",
         "pontos_acima_esperado_jogo", "ic80", "identidade"])
    gravar_csv(RELATORIOS / "cobertura.csv", [
        {"competicao": comps.get(c["competition"]), "temporada": c["season"], "jogos": c["games"],
         "lados_com_tecnico": c["coaches"], "lados": 2 * c["games"],
         "pct_tecnico": round(100 * c["coaches"] / (2 * c["games"]), 1), "ultimo_jogo": c["latest"]} for c in coverage],
        ["competicao", "temporada", "jogos", "lados_com_tecnico", "lados", "pct_tecnico", "ultimo_jogo"])
    escrever_resumo(db)

    # site
    modelo = (SITE / "template.html").read_text(encoding="utf-8")
    bruto = json.dumps(db, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    b64 = base64.b64encode(gzip.compress(bruto, mtime=0)).decode()
    (RAIZ / "index.html").write_text(modelo.replace("__RADAR_DATA_B64__", b64), encoding="utf-8")
    print(f"OK: {len(partidas)} partidas, {len(people)} técnicos, {len(scores)} elegíveis ao score, "
          f"{len(ties)} confrontos, {len(titulos)} títulos. Último jogo: {latest}.")


def escrever_resumo(db):
    a = db["audit"]
    v = db["results_model"]["validation"]
    linhas = [
        f"# Resumo da base — {db['version']}", "",
        f"Gerado em {db['built_at']} · último jogo: {db['latest']}", "",
        f"- Partidas únicas: {a['matches']}",
        f"- Lados com técnico identificado: {a['coach_sides']} de {a['sides']} "
        f"({100 * a['coach_sides'] / a['sides']:.1f}%)",
        f"- Técnicos (pessoas após unificação): {a['people']} · status: {a['people_status']}",
        f"- Ligações de grafias com evidência: {a['identity_links']} · pares para revisão manual: {a['identity_review']}",
        f"- Aliases de clubes aplicados: {a['club_aliases_applied']} · duplicatas removidas: {a['duplicates_removed']}",
        f"- Confrontos de mata-mata: {a['ties']['confrontos']} · {a['ties']['por_status']}",
        f"- Títulos: {a['ties']['titulos']} (confirmados por base + fonte: {a['ties']['titulos_confirmados']})",
        f"- Elegíveis ao Score Radar: {a['eligible']} (só Série A: {a['eligible_serie_a']})",
        f"- Modelo Elo, teste 2024–2026: {v['matches']} jogos, log loss {v['logloss']:.3f} "
        f"(referência constante {v['baseline_logloss']:.3f})", "",
        "## Cobertura de técnicos por competição", "",
        "| Competição | Temporadas | Jogos | Lados com técnico |", "|---|---|---|---|"]
    for c in sorted(db["coverage_comp"], key=lambda c: -c["games"]):
        linhas.append(f"| {db['competitions'][c['competition']]} | {c['seasons'][0]}–{c['seasons'][-1]} | {c['games']} | "
                      f"{c['coach_sides']}/{c['sides']} ({100 * c['coach_sides'] / c['sides']:.1f}%) |")
    (RELATORIOS / "resumo.md").write_text("\n".join(linhas) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
