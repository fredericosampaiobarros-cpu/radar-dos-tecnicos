"""Coleta gratuita de jogos novos da Série A e da Copa do Brasil pelas súmulas da CBF.

    python pipeline/coletar_cbf.py [--max 60]

Como funciona
  1. TESTE DE SEGURANÇA ("canário"): baixa súmulas de jogos que JÁ estão na base,
     lê placar, data, clubes e técnicos, e compara com o que temos. Se qualquer
     campo divergir, a coleta inteira é cancelada sem alterar nada. Isso impede que
     uma mudança no formato das súmulas corrompa a base.
  2. Procura súmulas de jogos que ainda não estão na base (números faltantes).
  3. Grava os jogos novos em data/coleta/partidas_novas.json. O build faz o resto.

Limitações honestas
  * Esta coleta foi escrita sem acesso de teste ao site da CBF a partir do ambiente
    onde foi desenvolvida. Por isso o canário é obrigatório: na primeira execução,
    confira o relatório da Action. Se o canário falhar, o site continua no ar com a
    base anterior e o motivo aparece no resumo da execução.
  * Cobre apenas Série A e Copa do Brasil (as competições com súmula pública e
    técnico informado). Estaduais, Libertadores e Sul-Americana de 2025–2026 não
    entram por esta via.
"""
import argparse
import datetime as dt
import io
import json
import re
import sys
import time
import urllib.error
import urllib.request

from comum import BASE, COLETA, MANUAL, chave_nome, gravar_json, ler_csv, ler_json, limpar_nome, slug

URL = "https://conteudo.cbf.com.br/sumulas/{ano}/{codigo}{n}se.pdf"
COMPETICOES = {"br-serie-a": {"codigo": "142", "prefixo": "cbf", "max": 380},
               "br-copa-do-brasil": {"codigo": "424", "prefixo": "cbf-cdb", "max": 160}}
UA = "RadarDosTecnicos/4.0 (projeto pessoal sem fins lucrativos; coleta diaria de baixo volume)"


def baixar(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    try:
        with urllib.request.urlopen(req, timeout=40) as r:
            return r.read()
    except urllib.error.HTTPError as e:
        if e.code in (403, 404):
            return None
        raise


def texto_pdf(conteudo):
    from pypdf import PdfReader
    leitor = PdfReader(io.BytesIO(conteudo))
    return "\n".join((p.extract_text() or "") for p in leitor.pages[:3])


def ler_sumula(texto):
    """Extrai campos da súmula. Devolve dict ou levanta ValueError explicando o que faltou."""
    t = texto.replace("\r", "")
    out = {}
    m = re.search(r"Jogo:\s*(.+?)\s+[xX]\s+(.+?)\s*(?:\n|Data:|$)", t)
    if not m:
        raise ValueError("clubes não encontrados")
    out["mandante"], out["visitante"] = m.group(1).strip(), m.group(2).strip()
    m = re.search(r"Data:\s*(\d{2})/(\d{2})/(\d{4})", t)
    if not m:
        raise ValueError("data não encontrada")
    out["data"] = f"{m.group(3)}-{m.group(2)}-{m.group(1)}"
    m = (re.search(r"Resultado\s+Final:?\s*(\d+)\s*[xX]\s*(\d+)", t)
         or re.search(r"Placar\s+Final:?\s*(\d+)\s*[xX]\s*(\d+)", t))
    if not m:
        raise ValueError("placar final não encontrado")
    out["gm"], out["gv"] = int(m.group(1)), int(m.group(2))
    m = re.search(r"P[êe]naltis?\s*:?\s*(\d+)\s*[xX]\s*(\d+)", t)
    out["pm"], out["pv"] = (int(m.group(1)), int(m.group(2))) if m else (None, None)
    tecnicos = [limpar_nome(x) for x in re.findall(r"T[ée]cnico\s*:?\s*([A-ZÀ-Úa-zà-ú' .\-]+?)(?:\s{2,}|\n|$)", t)]
    tecnicos = [x for x in tecnicos if x and len(x) > 3]
    out["tm"] = tecnicos[0] if len(tecnicos) > 0 else None
    out["tv"] = tecnicos[1] if len(tecnicos) > 1 else None
    return out


class Clubes:
    def __init__(self):
        self.clubes = ler_json(BASE / "clubes.json")
        self.novos = ler_json(COLETA / "clubes_novos.json", {}) or {}
        self.alias = {l["alias"]: l["canonico"] for l in ler_csv(MANUAL / "clubes_aliases.csv") if l["escopo"] in ("*", "")}

    def id_de(self, nome_cbf, criar=True):
        partes = [p.strip() for p in nome_cbf.split("/")]
        base, uf = partes[0], (partes[1].upper() if len(partes) > 1 else None)
        s = slug(re.sub(r"(?i)\b(saf|s\.a\.f\.?|ltda)\b", "", base))
        for cand in ([f"club:{s}|{uf}", f"club:{s}"] if uf else [f"club:{s}"]):
            c = self.alias.get(cand, cand)
            if c in self.clubes or c in self.novos:
                info = self.clubes.get(c) or self.novos.get(c)
                if not uf or not info.get("uf") or info.get("uf") == uf or "|" in cand:
                    return c
        if not criar:
            return None
        novo = f"club:{s}|{uf}" if uf else f"club:{s}"
        self.novos.setdefault(novo, {"name": base + (f" / {uf}" if uf else ""), "uf": uf})
        return novo


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--max", type=int, default=60, help="máximo de súmulas novas por execução")
    ap.add_argument("--ano", type=int, default=dt.date.today().year)
    args = ap.parse_args()
    base = ler_json(BASE / "partidas.json.gz")
    novas = ler_json(COLETA / "partidas_novas.json", []) or []
    todas = {m["id"]: m for m in base + novas}
    clubes = Clubes()
    relatorio = {"executado_em": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
                 "ano": args.ano, "canario": [], "novas": [], "erros": []}

    # 1. canário: os 2 jogos mais recentes da Série A já conhecidos no ano (ou no anterior)
    conhecidos = sorted((m for m in todas.values() if m["source_type"] == "cbf" and m["competition"] == "br-serie-a"),
                        key=lambda m: m["date"])[-2:]
    for m in conhecidos:
        try:
            pdf = baixar(m["source"])
            if not pdf:
                raise ValueError("súmula conhecida indisponível")
            s = ler_sumula(texto_pdf(pdf))
            ok = {
                "data": s["data"] == m["date"],
                "placar": (s["gm"], s["gv"]) == (m["hg"], m["ag"]),
                "mandante": clubes.id_de(s["mandante"], criar=False) == m["home"],
                "visitante": clubes.id_de(s["visitante"], criar=False) == m["away"],
                "tecnicos": (not m.get("hr") or chave_nome(s["tm"]) == chave_nome(m["hr"]))
                            and (not m.get("ar") or chave_nome(s["tv"]) == chave_nome(m["ar"])),
            }
        except Exception as e:  # noqa: BLE001
            ok = {"erro": False}
            relatorio["erros"].append(f"canário {m['id']}: {type(e).__name__}: {e}")
        relatorio["canario"].append({"id": m["id"], **ok})
        time.sleep(2)
    if not conhecidos or not all(all(v for k, v in c.items() if k != "id") for c in relatorio["canario"]):
        relatorio["resultado"] = "CANCELADO: o teste com súmulas já conhecidas não bateu. Nada foi alterado."
        print(json.dumps(relatorio, ensure_ascii=False, indent=1))
        gravar_json(COLETA / "ultima_coleta_cbf.json", relatorio)
        return 0

    # 2. jogos faltantes
    baixadas = 0
    for comp, cfg in COMPETICOES.items():
        prefixo = f"{cfg['prefixo']}-{args.ano}-"
        numeros = {int(i[len(prefixo):]) for i in todas if i.startswith(prefixo) and i[len(prefixo):].isdigit()}
        teto = cfg["max"] if comp == "br-serie-a" else (max(numeros) + 12 if numeros else 40)
        faltando = [n for n in range(1, teto + 1) if n not in numeros]
        for n in faltando:
            if baixadas >= args.max:
                break
            url = URL.format(ano=args.ano, codigo=cfg["codigo"], n=n)
            try:
                pdf = baixar(url)
                baixadas += 1
                time.sleep(1.5)
                if not pdf:
                    continue
                s = ler_sumula(texto_pdf(pdf))
                if s["data"] > dt.date.today().isoformat():
                    continue
                casa, fora = clubes.id_de(s["mandante"]), clubes.id_de(s["visitante"])
                m = {"id": f"{prefixo}{n}", "date": s["data"], "season": args.ano, "competition": comp,
                     "home": casa, "away": fora, "hg": s["gm"], "ag": s["gv"], "hp": s["pm"], "ap": s["pv"],
                     "hc": s["tm"], "ac": s["tv"], "hr": s["tm"], "ar": s["tv"],
                     "round": None, "stage": None, "source": url, "source_type": "cbf", "additional_sources": [],
                     "xh": None, "xa": None, "coletado_em": relatorio["executado_em"][:10]}
                novas.append(m)
                todas[m["id"]] = m
                relatorio["novas"].append(m["id"])
            except Exception as e:  # noqa: BLE001
                relatorio["erros"].append(f"{comp} {n}: {type(e).__name__}: {e}")
    gravar_json(COLETA / "partidas_novas.json", novas)
    gravar_json(COLETA / "clubes_novos.json", clubes.novos)
    relatorio["resultado"] = f"OK: {len(relatorio['novas'])} jogos novos; {baixadas} súmulas consultadas."
    gravar_json(COLETA / "ultima_coleta_cbf.json", relatorio)
    print(json.dumps(relatorio, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
