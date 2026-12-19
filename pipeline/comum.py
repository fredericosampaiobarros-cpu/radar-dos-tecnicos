"""Funções e caminhos compartilhados pelo pipeline do Radar dos Técnicos."""
import csv
import gzip
import json
import re
import unicodedata
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
DADOS = RAIZ / "data"
BASE = DADOS / "base"
MANUAL = DADOS / "manual"
COLETA = DADOS / "coleta"
RELATORIOS = RAIZ / "relatorios"
SITE = RAIZ / "site"

STOP = {"de", "da", "do", "dos", "das", "e", "junior", "jr", "filho", "neto", "sobrinho"}
SUFIXOS = {"junior", "jr", "filho", "neto", "sobrinho"}


def ler_json(caminho, padrao=None):
    caminho = Path(caminho)
    if not caminho.exists():
        return padrao
    if caminho.suffix == ".gz":
        with gzip.open(caminho, "rt", encoding="utf-8") as f:
            return json.load(f)
    return json.loads(caminho.read_text(encoding="utf-8"))


def gravar_json(caminho, obj, compacto=False):
    caminho = Path(caminho)
    caminho.parent.mkdir(parents=True, exist_ok=True)
    texto = json.dumps(obj, ensure_ascii=False, separators=(",", ":") if compacto else None,
                       indent=None if compacto else 1, sort_keys=False)
    if caminho.suffix == ".gz":
        # mtime=0 deixa o arquivo idêntico quando o conteúdo não muda (evita commits vazios)
        with open(caminho, "wb") as bruto:
            with gzip.GzipFile(fileobj=bruto, mode="wb", mtime=0) as f:
                f.write(texto.encode("utf-8"))
    else:
        caminho.write_text(texto + "\n", encoding="utf-8")


def ler_csv(caminho):
    caminho = Path(caminho)
    if not caminho.exists():
        return []
    with open(caminho, encoding="utf-8", newline="") as f:
        linhas = []
        for linha in csv.DictReader(f):
            if not any((v or "").strip() for v in linha.values()):
                continue
            if (list(linha.values())[0] or "").startswith("#"):
                continue
            linhas.append({k: (v or "").strip() for k, v in linha.items()})
        return linhas


def gravar_csv(caminho, linhas, campos):
    caminho = Path(caminho)
    caminho.parent.mkdir(parents=True, exist_ok=True)
    with open(caminho, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=campos, extrasaction="ignore")
        w.writeheader()
        for l in linhas:
            w.writerow(l)


def sem_acento(s):
    return unicodedata.normalize("NFD", str(s or "")).encode("ascii", "ignore").decode()


_DOC = re.compile(r"(?i)(\d|\bcref\b|\bcpf\b|\bcbf\b|\bssp\b|\brg\b|\bcerf\b|\bdefes\b)")


def limpar_nome(nome):
    """Remove números de documento (RG, CREF, CPF) que algumas súmulas trazem após o nome.

    Esses números são dados pessoais e não podem ir para o site público.
    """
    if not nome:
        return None
    s = str(nome).replace("´", "'").strip()
    partes = re.split(r"\s+-\s*|\s*-\s+", s, maxsplit=1)
    if len(partes) == 2 and _DOC.search(partes[1]):
        s = partes[0]
    s = re.sub(r"\s+\d[\d./\- ]*\w*$", "", s)  # número solto no final
    s = s.strip(" '\"-")
    s = re.sub(r"\s+", " ", s)
    if not s or re.fullmatch(r"\d+\w*", s):
        return None
    s = re.sub(r"^\d+(?=[A-Za-zÀ-ú])", "", s)  # ex.: "1TRaimundo" -> "TRaimundo"
    return s or None


def chave_nome(nome):
    """Chave para comparar grafias: sem acento, minúsculas, só letras."""
    s = sem_acento(limpar_nome(nome) or "").lower()
    s = re.sub(r"[^a-z. ]", "", s)
    return re.sub(r"\s+", " ", s).strip()


def tokens(nome):
    return re.findall(r"[a-z]+", sem_acento(limpar_nome(nome) or "").lower())


def e_abreviado(nome):
    """Nome com iniciais, como 'A. Stival' ou 'J. P. Sanches'."""
    return bool(re.match(r"^\s*[A-ZÀ-Ú]\.", limpar_nome(nome) or ""))


def nome_bonito(nome):
    """Converte 'JOSE ROBERTO BARROS' em 'Jose Roberto Barros'; preserva grafias mistas."""
    s = limpar_nome(nome) or ""
    if s.isupper() or s.islower():
        out = []
        for t in s.split():
            out.append(t.lower() if t.lower() in STOP - {"junior", "filho", "neto", "sobrinho"} else t.capitalize())
        s = " ".join(out)
    return s


def slug(s):
    return re.sub(r"[^a-z0-9]", "", sem_acento(s).lower())
