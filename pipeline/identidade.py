"""Identidade de clubes e técnicos.

Clubes: aplica data/manual/clubes_aliases.csv (curadoria com motivo para cada fusão).

Técnicos: a unidade de partida é a grafia BRUTA da fonte (súmula ou base pública),
não o nome de exibição herdado da versão 3.0. Isso corrige fusões indevidas da
versão anterior (ex.: três pessoas diferentes exibidas como "Marcão"; dezenas de
técnicos distintos colapsados em rótulos como "J. da Silva").

Duas grafias viram a mesma pessoa somente quando há evidência:
  1. igualdade após normalização (acentos, maiúsculas, número de documento);
  2. curadoria manual em data/manual/tecnicos_aliases.csv;
  3. nomes compatíveis (iniciais e sobrenomes, ou um nome contido no outro)
     E presença no banco do MESMO clube em até 45 dias, sem conflito de data;
  4. mesmo nome de exibição na versão anterior E pelo menos 3 jogos no banco do
     mesmo clube em até 45 dias, sem conflito (apelido x nome civil, ex.: Tite).
Nenhuma fusão acontece se as duas grafias aparecem no mesmo dia em clubes diferentes.
"""
import collections
import datetime as dt

from comum import (MANUAL, STOP, SUFIXOS, chave_nome, e_abreviado, ler_csv, limpar_nome, nome_bonito,
                   slug, tokens)

JANELA_DIAS = 45


# ---------------------------------------------------------------- clubes
def aliases_clubes():
    regras = collections.defaultdict(dict)
    for l in ler_csv(MANUAL / "clubes_aliases.csv"):
        regras[l["escopo"] or "*"][l["alias"]] = (l["canonico"], l["motivo"])
    return regras


def canonizar_clubes(partidas, clubes):
    regras = aliases_clubes()
    usados = collections.Counter()
    for m in partidas:
        for lado in ("home", "away"):
            c = m[lado]
            r = regras.get(m.get("source_type"), {}).get(c) or regras["*"].get(c)
            if r:
                usados[(c, r[0], r[1])] += 1
                m[lado] = r[0]
    auditoria = [{"alias": a, "canonico": c, "motivo": mot, "lados_de_partida": n,
                  "nome_alias": clubes.get(a, {}).get("name", a), "nome_canonico": clubes.get(c, {}).get("name", c)}
                 for (a, c, mot), n in sorted(usados.items())]
    return auditoria


# ---------------------------------------------------------------- técnicos
def _dia(s):
    return dt.date.fromisoformat(s)


def _partes(nome):
    """(iniciais, palavras) de uma grafia. 'J. P. Sanches' -> (['j','p'], ['sanches'])."""
    s = limpar_nome(nome) or ""
    iniciais, palavras = [], []
    for t in s.replace(".", ". ").split():
        tt = tokens(t)
        if not tt:
            continue
        if t.endswith(".") and len(tt[0]) == 1:
            iniciais.append(tt[0])
        else:
            palavras.extend(tt)
    return iniciais, palavras


def compativeis(a, b):
    """Nomes que podem ser a mesma pessoa (critério de grafia, sem olhar o banco)."""
    ia, pa = _partes(a)
    ib, pb = _partes(b)
    if ia and ib:
        return False
    if ib and not ia:
        ia, pa, ib, pb = ib, pb, ia, pa
    pa = ["junior" if t == "jr" else t for t in pa]
    pb = ["junior" if t == "jr" else t for t in pb]
    # sufixos (Filho, Júnior, Neto) presentes em um lado precisam aparecer no outro
    if ia and set(pa) & SUFIXOS - set(pb):
        return False
    if ia:  # a abreviado, b completo
        sob = [t for t in pa if t not in STOP and len(t) > 1]
        if not pb or not sob or pb[0][0] != ia[0]:
            return False
        if not all(t in pb for t in sob):
            return False
        resto = [t[0] for t in pb[1:]]
        return all(i in resto for i in ia[1:])
    if (set(pa) & SUFIXOS) != (set(pb) & SUFIXOS):
        return False
    ca = [t for t in pa if t not in STOP]
    cb = [t for t in pb if t not in STOP]
    curto, longo = sorted((ca, cb), key=len)
    if len(curto) < 2 or curto == longo:
        return False
    return curto[0] == longo[0] and all(t in longo for t in curto)


class _UF:
    def __init__(self):
        self.p = {}

    def find(self, x):
        self.p.setdefault(x, x)
        while self.p[x] != x:
            self.p[x] = self.p[self.p[x]]
            x = self.p[x]
        return x

    def union(self, a, b):
        a, b = self.find(a), self.find(b)
        if a != b:
            self.p[max(a, b)] = min(a, b)


def _evidencia(ap_a, ap_b):
    """(jogos de A com B no banco do mesmo clube em até 45 dias, conflitos de data)."""
    por_clube = collections.defaultdict(list)
    datas_b = collections.defaultdict(set)
    for clube, data, mid in ap_b:
        por_clube[clube].append(_dia(data))
        datas_b[data].add((clube, mid))
    ev = conflito = 0
    for clube, data, mid in ap_a:
        d = _dia(data)
        if any(abs((d - x).days) <= JANELA_DIAS for x in por_clube.get(clube, ())):
            ev += 1
        for clube_b, mid_b in datas_b.get(data, ()):
            if clube_b != clube or mid_b == mid:
                conflito += 1
    return ev, conflito


def resolver_tecnicos(partidas):
    """Atribui m['hp_id'], m['ap_id'] (id da pessoa) e devolve (pessoas, auditoria)."""
    manual = {chave_nome(l["grafia"]): l for l in ler_csv(MANUAL / "tecnicos_aliases.csv")}
    nos = {}
    ids_api = collections.defaultdict(set)
    for m in partidas:
        for lado, rot, bruto in (("home", "hc", "hr"), ("away", "ac", "ar")):
            nome = m.get(bruto) or m.get(rot)
            if not nome:
                continue
            k = chave_nome(nome)
            if not k:
                continue
            n = nos.setdefault(k, {"grafias": collections.Counter(), "rotulos": collections.Counter(), "ap": []})
            n["grafias"][limpar_nome(nome)] += 1
            if m.get(rot):
                n["rotulos"][m[rot]] += 1
            n["ap"].append((m[lado], m["date"], m["id"]))
            m["_k_" + lado] = k
            if m.get(rot + "_api_id"):
                ids_api[m[rot + "_api_id"]].add(k)

    uf = _UF()
    ligacoes = []
    for k in nos:
        uf.find(k)
    # 2. curadoria manual
    ancora = {}
    for k, l in manual.items():
        if k in nos:
            alvo = "manual:" + slug(l["pessoa"])
            uf.union(k, alvo)
            ancora[alvo] = l["pessoa"]
            ligacoes.append({"grafia": l["grafia"], "pessoa": l["pessoa"], "metodo": "curadoria manual",
                             "evidencia": l.get("evidencia", "")})
    # 2b. mesmo id de técnico na API-Football
    for cid, ks in ids_api.items():
        ks = sorted(ks)
        for x in ks[1:]:
            if uf.find(x) != uf.find(ks[0]):
                uf.union(ks[0], x)
                ligacoes.append({"grafia": x, "pessoa": ks[0], "metodo": "mesmo id de técnico na API-Football",
                                 "evidencia": f"coach id {cid}"})
    # índice por primeira letra/sobrenome para limitar comparações
    por_token = collections.defaultdict(set)
    for k in nos:
        for t in tokens(k):
            if t not in STOP and len(t) > 2:
                por_token[t].add(k)
    def g_de(k):
        return nos[k]["grafias"].most_common(1)[0][0]

    # todos os pares compatíveis (critério de grafia)
    compat = collections.defaultdict(set)
    vistos = set()
    for k in nos:
        candidatos = set()
        for t in tokens(k):
            if t not in STOP and len(t) > 2:
                candidatos |= por_token[t]
        for c in candidatos:
            par = tuple(sorted((k, c)))
            if c == k or par in vistos:
                continue
            vistos.add(par)
            if compativeis(g_de(k), g_de(c)):
                compat[k].add(c)
                compat[c].add(k)
    abreviado = {k: e_abreviado(g_de(k)) for k in nos}

    def ambiguo(k):
        """Uma grafia abreviada/curta compatível com duas pessoas de nome completo distintas."""
        completos = [c for c in compat[k] if not abreviado[c]]
        for i, a in enumerate(completos):
            for b in completos[i + 1:]:
                if not (chave_nome(g_de(a)) == chave_nome(g_de(b)) or compativeis(g_de(a), g_de(b))):
                    return True
        return False

    # 3. nome compatível + mesmo clube em até 45 dias
    for k in sorted(nos):
        cands = []
        for c in compat[k]:
            if c < k and not abreviado[k] and not abreviado[c]:
                continue  # pares de nomes completos são tratados uma vez
            ev, conf = _evidencia(nos[k]["ap"], nos[c]["ap"])
            if ev >= 1 and conf == 0:
                cands.append((ev, c))
        if not cands:
            continue
        cands.sort(reverse=True)
        melhor = cands[0][1]
        for ev, c in cands:
            # se a grafia é ambígua, liga só aos candidatos compatíveis com o de maior evidência
            if c != melhor and ambiguo(k) and not compativeis(g_de(melhor), g_de(c)) \
                    and chave_nome(g_de(melhor)) != chave_nome(g_de(c)):
                continue
            if uf.find(k) != uf.find(c):
                uf.union(k, c)
                ligacoes.append({"grafia": g_de(k), "pessoa": g_de(c),
                                 "metodo": "nome compatível + mesmo clube em até 45 dias",
                                 "evidencia": f"{ev} jogos próximos no mesmo clube"})
    # 3b. nome compatível + mesmo clube em outro período (candidato único), ou sobrenome raro.
    #     Bloqueado quando a grafia é ambígua (ex.: 'R. Díaz' pai e filho; 'A. Stival' irmãos).
    contagem_sob = collections.Counter()
    for k in nos:
        for t in set(tokens(k)):
            if t not in STOP and len(t) > 3:
                contagem_sob[t] += 1
    clubes_de = {k: {c for c, _, _ in n["ap"]} for k, n in nos.items()}
    for k in sorted(nos):
        if ambiguo(k):
            continue
        comps = {uf.find(c) for c in compat[k]} - {uf.find(k)}
        if len(comps) != 1:
            continue
        alvo_c = next(iter(comps))
        alvos = [c for c in compat[k] if uf.find(c) == alvo_c]
        mesmo_clube = [c for c in alvos if clubes_de[k] & clubes_de[c]]
        raro = [c for c in alvos if any(contagem_sob[t] == 2 for t in set(tokens(k)) & set(tokens(c))
                                          if t not in STOP and len(t) > 3)]
        alvo = (mesmo_clube or raro or [None])[0]
        if not alvo or (abreviado[alvo] and ambiguo(alvo)):
            continue
        metodo = ("nome compatível + mesmo clube (outro período), candidato único" if mesmo_clube
                  else "nome compatível + sobrenome raro na base, candidato único")
        conf = sum(_evidencia(nos[x]["ap"], nos[alvo]["ap"])[1] for x in nos if uf.find(x) == uf.find(k))
        if conf == 0:
            uf.union(k, alvo)
            ligacoes.append({"grafia": g_de(k), "pessoa": g_de(alvo), "metodo": metodo,
                             "evidencia": ", ".join(sorted(clubes_de[k] & clubes_de[alvo]))[:120]})
    # 4. mesmo rótulo herdado + banco do mesmo clube
    por_rotulo = collections.defaultdict(set)
    for k, n in nos.items():
        for r in n["rotulos"]:
            if not e_abreviado(r):
                por_rotulo[r].add(k)
    for r, ks in por_rotulo.items():
        ks = sorted(ks)
        for i, x in enumerate(ks):
            for y in ks[i + 1:]:
                if uf.find(x) == uf.find(y):
                    continue
                ev, conf = _evidencia(nos[x]["ap"], nos[y]["ap"])
                ev2, _ = _evidencia(nos[y]["ap"], nos[x]["ap"])
                if min(ev, ev2) >= 3 and conf == 0:
                    uf.union(x, y)
                    ligacoes.append({"grafia": nos[x]["grafias"].most_common(1)[0][0],
                                     "pessoa": nos[y]["grafias"].most_common(1)[0][0],
                                     "metodo": "mesmo nome na versão anterior + mesmo clube em até 45 dias",
                                     "evidencia": f"{min(ev, ev2)} jogos próximos no mesmo clube; rótulo '{r}'"})

    # 4b. fonte sem nome civil (ex.: API) cujo nome é idêntico ao rótulo de UMA única pessoa
    donos = collections.defaultdict(set)
    for k, n in nos.items():
        for r in n["rotulos"]:
            if not e_abreviado(r) and chave_nome(r) != k:
                donos[chave_nome(r)].add(uf.find(k))
    for k, n in nos.items():
        comps = donos.get(k, set()) - {uf.find(k)}
        if len(comps) != 1:
            continue
        alvo = next(iter(comps))
        membros = [x for x in nos if uf.find(x) == alvo]
        conf = sum(_evidencia(n["ap"], nos[x]["ap"])[1] for x in membros)
        if conf == 0:
            uf.union(k, alvo)
            ligacoes.append({"grafia": n["grafias"].most_common(1)[0][0], "pessoa": nos[membros[0]]["grafias"].most_common(1)[0][0],
                             "metodo": "fonte sem nome civil: nome idêntico ao de exibição de uma única pessoa",
                             "evidencia": "rótulo herdado da versão anterior"})

    # componentes -> pessoas
    comp = collections.defaultdict(list)
    for k in nos:
        comp[uf.find(k)].append(k)
    pessoas = []
    for raiz, ks in comp.items():
        grafias = collections.Counter()
        rotulos = collections.Counter()
        ap = []
        for k in ks:
            grafias.update(nos[k]["grafias"])
            rotulos.update(nos[k]["rotulos"])
            ap.extend(nos[k]["ap"])
        pessoas.append({"raiz": raiz, "chaves": ks, "grafias": grafias, "rotulos": rotulos, "ap": ap,
                        "manual": ancora.get(raiz)})
    # nome de exibição: manual > rótulo herdado não abreviado (o componente com mais jogos fica com ele)
    pessoas.sort(key=lambda p: -len(p["ap"]))
    usados = set()
    for p in pessoas:
        nome = p["manual"]
        if not nome:
            for r, _ in p["rotulos"].most_common():
                if not e_abreviado(r) and r not in usados and not r.isupper():
                    nome = r
                    break
        if not nome:
            completos = [g for g in p["grafias"] if not e_abreviado(g)]
            nome = nome_bonito(max(completos, key=lambda g: (p["grafias"][g], len(g))) if completos
                               else p["grafias"].most_common(1)[0][0])
        base, i = nome, 2
        while nome in usados:
            nome = f"{base} ({i})"
            i += 1
        usados.add(nome)
        p["nome"] = nome
    ids = {}
    for p in pessoas:
        pid = "t:" + slug(p["nome"])
        while pid in ids.values():
            pid += "x"
        p["id"] = pid
        for k in p["chaves"]:
            ids[k] = pid
    for m in partidas:
        for lado, campo in (("home", "hpid"), ("away", "apid")):
            k = m.pop("_k_" + lado, None)
            m[campo] = ids.get(k) if k else None

    # sinais de identidade
    saida, auditoria_pessoas = {}, []
    for p in pessoas:
        por_data = collections.defaultdict(set)
        for clube, data, mid in p["ap"]:
            por_data[data].add(clube)
        conflitos = sorted(d for d, cs in por_data.items() if len(cs) > 1)
        so_abrev = all(e_abreviado(g) for g in p["grafias"])
        status = "conflito" if conflitos else ("abreviado" if so_abrev else "ok")
        grafias = [g for g, _ in p["grafias"].most_common()]
        saida[p["id"]] = {"id": p["id"], "nome": p["nome"], "status": status, "grafias": grafias[:12],
                          "n_grafias": len(grafias), "conflitos": conflitos[:5]}
        auditoria_pessoas.append({"id": p["id"], "nome": p["nome"], "status": status, "jogos": len(p["ap"]),
                                  "grafias": " | ".join(grafias), "datas_em_conflito": " ".join(conflitos[:10])})
    # possíveis duplicidades restantes (nomes compatíveis, sem evidência de banco): só para revisão
    revisar = []
    idx = collections.defaultdict(list)
    for p in pessoas:
        for g in p["grafias"]:
            for t in tokens(g):
                if t not in STOP and len(t) > 3:
                    idx[t].append((p["id"], g))
    ja = set()
    for t, lst in idx.items():
        if len(lst) > 60:
            continue
        for i, (pa, ga) in enumerate(lst):
            for pb, gb in lst[i + 1:]:
                if pa == pb or (pa, pb) in ja:
                    continue
                if compativeis(ga, gb):
                    ja.add((pa, pb))
                    revisar.append({"pessoa_a": saida[pa]["nome"], "grafia_a": ga, "pessoa_b": saida[pb]["nome"],
                                    "grafia_b": gb, "motivo": "nomes compatíveis sem jogos próximos no mesmo clube"})
    return saida, {"ligacoes": ligacoes, "pessoas": auditoria_pessoas, "revisar": revisar}
