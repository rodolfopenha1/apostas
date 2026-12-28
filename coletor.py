"""Robos de coleta: odds (football-data.co.uk) e jogos/resultados (ESPN)."""
import csv, datetime as dt, io, json, os, sys, urllib.error, urllib.request
from concurrent.futures import ThreadPoolExecutor

LIGAS = {"EPL": "eng.1", "ELC": "eng.2", "EN3": "eng.3", "EN4": "eng.4", "ENNL": "eng.5",
         "SCO": "sco.1", "BEL": "bel.1", "PT": "por.1", "LAL": "esp.1", "ITA": "ita.1",
         "ITA2": "ita.2", "BUN": "ger.1", "FRA": "fra.1", "NED": "ned.1", "TUR": "tur.1",
         "BR": "bra.1", "KSA": "ksa.1", "EGY": "egy.1", "MLS": "usa.1",
         "CL": "uefa.champions", "LIB": "conmebol.libertadores"}
SITE = os.environ.get("SITE", "").rstrip("/")

def baixa(url):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read().decode("utf-8-sig", errors="replace")

def grava(nome, texto):
    with open(os.path.join("site", "dados", nome), "w", encoding="utf-8") as f:
        f.write(texto)

def anterior(nome):
    """Se uma fonte falhar, mantem o que ja estava publicado."""
    try:
        grava(nome, baixa(f"{SITE}/dados/{nome}"))
        print(f"  mantido o anterior: {nome}")
    except Exception as e:
        print(f"  sem anterior para {nome}: {e}")

def robo_odds():
    try:
        texto = baixa("https://www.football-data.co.uk/fixtures.csv")
        linhas = list(csv.DictReader(io.StringIO(texto)))
        if not linhas or "Div" not in linhas[0]:
            raise ValueError("arquivo sem a coluna Div")
        grava("odds.csv", texto)
        print(f"ODDS: {len(linhas)} linhas")
        return True
    except Exception as e:
        print(f"ODDS falhou: {e}")
        anterior("odds.csv")
        return False

def le_jogos(cod, dados):
    saida = []
    for ev in dados.get("events", []):
        comp = ev["competitions"][0]
        times = {c["homeAway"]: c for c in comp["competitors"]}
        estado = ev["status"]["type"]
        fim = estado.get("completed") is True
        saida.append({"c": cod, "d": ev["date"],
                      "m": times["home"]["team"]["displayName"],
                      "v": times["away"]["team"]["displayName"],
                      "gm": int(times["home"]["score"]) if fim else None,
                      "gv": int(times["away"]["score"]) if fim else None})
    return saida

def um_dia(cod, espn, dia):
    url = f"https://site.api.espn.com/apis/site/v2/sports/soccer/{espn}/scoreboard?dates={dia:%Y%m%d}"
    try:
        return le_jogos(cod, json.loads(baixa(url))), None
    except urllib.error.HTTPError as e:
        return [], f"{e.code} {e.read()[:200]!r}"
    except Exception as e:
        return [], str(e)

def robo_jogos():
    hoje = dt.date.today()
    dias = [hoje + dt.timedelta(days=n) for n in range(-7, 11)]
    todos, falhas = [], []
    with ThreadPoolExecutor(6) as ex:
        for cod, espn in LIGAS.items():
            res = list(ex.map(lambda d: um_dia(cod, espn, d), dias))
            jogos = [j for lista, _ in res for j in lista]
            erros = [e for _, e in res if e]
            todos += jogos
            if erros:
                falhas.append(cod)
            print(f"JOGOS {cod}: {len(jogos)}" + (f" ({len(erros)} dias com erro: {erros[0]})" if erros else ""))
    if not todos:
        anterior("jogos.json")
        return False
    unicos = list({(j["c"], j["d"], j["m"], j["v"]): j for j in todos}.values())
    agora = dt.datetime.now(dt.timezone.utc).isoformat()
    grava("jogos.json", json.dumps({"quando": agora, "falhas": falhas, "jogos": unicos}, ensure_ascii=False))
    return True

if __name__ == "__main__":
    os.makedirs("site/dados", exist_ok=True)
    ok = [robo_odds(), robo_jogos()]
    if not any(ok):
        sys.exit("Nenhuma fonte respondeu.")
