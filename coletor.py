"""Robos de coleta: odds (football-data.co.uk) e jogos/resultados (ESPN)."""
import csv, datetime as dt, io, json, os, sys, urllib.error, urllib.request
from concurrent.futures import ThreadPoolExecutor

LIGAS = {"EPL": "eng.1", "ELC": "eng.2", "EN3": "eng.3", "EN4": "eng.4", "ENNL": "eng.5",
         "SCO": "sco.1", "BEL": "bel.1", "PT": "por.1", "LAL": "esp.1", "ITA": "ita.1",
         "ITA2": "ita.2", "BUN": "ger.1", "FRA": "fra.1", "NED": "ned.1", "TUR": "tur.1",
         "BR": "bra.1", "KSA": "ksa.1", "MLS": "usa.1",
         "CDB": "bra.copa_do_brazil", "CL": "uefa.champions", "LIB": "conmebol.libertadores"}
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

def decimal(v):
    """Converte odd americana (+150, -130) em decimal."""
    try:
        a = float(str(v).replace("+", ""))
    except (TypeError, ValueError):
        return None
    if str(v).upper() == "EVEN":
        return 2.0
    if abs(a) < 100:
        return None
    return round(1 + (a / 100 if a > 0 else 100 / -a), 3)

def acha(d, *caminho):
    for k in caminho:
        d = d.get(k) if isinstance(d, dict) else None
    return d

def le_odds(comp):
    for o in comp.get("odds") or []:
        if not o:
            continue
        def ml(lado, antigo):
            return decimal(acha(o, "moneyline", lado, "close", "odds") or acha(o, antigo, "moneyLine"))
        r = {"o1": ml("home", "homeTeamOdds"), "ox": ml("draw", "drawOdds"), "o2": ml("away", "awayTeamOdds")}
        if not all(r.values()):
            continue
        if o.get("overUnder") == 2.5:
            r["ov"] = decimal(acha(o, "total", "over", "close", "odds") or o.get("overOdds"))
            r["un"] = decimal(acha(o, "total", "under", "close", "odds") or o.get("underOdds"))
        return r
    return None

FASES = {"league-phase": "Fase de liga", "group-stage": "Fase de grupos",
         "knockout-round-playoffs": "Playoff", "round-of-32": "16 avos de final",
         "round-of-16": "Oitavas de final", "quarterfinals": "Quartas de final",
         "semifinals": "Semifinal", "final": "Final", "first-round": "1ª fase",
         "second-round": "2ª fase", "third-round": "3ª fase",
         "fourth-round": "4ª fase", "fifth-round": "5ª fase", "first-stage": "1ª fase",
         "second-stage": "2ª fase", "third-stage": "3ª fase"}
COPAS = {"SSC": "202612", "CL": "202609", "LIB": "202601", "CDB": "202601"}
INICIO_LIGAS = "202612"  # a base embutida no app vai ate 20/12/2026

def le_jogos(cod, dados):
    saida = []
    for ev in dados.get("events", []):
        comp = ev["competitions"][0]
        times = {c["homeAway"]: c for c in comp["competitors"]}
        estado = ev["status"]["type"]
        fim = estado.get("completed") is True
        saida.append({"o": None if fim or estado.get("state") != "pre" else le_odds(comp),
                      "c": cod,
                      "r": FASES.get(acha(ev, "season", "slug"), "") if cod in COPAS else "",
                      "s": acha(ev, "season", "slug") if cod in COPAS else "", "d": ev["date"],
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
    ranking(unicos)
    conferente(unicos)
    agora = dt.datetime.now(dt.timezone.utc).isoformat()
    grava("jogos.json", json.dumps({"quando": agora, "falhas": falhas, "jogos": unicos}, ensure_ascii=False))
    return True

FD = {"E0": "EPL", "E1": "ELC", "E2": "EN3", "E3": "EN4", "EC": "ENNL", "SC0": "SCO", "B1": "BEL",
      "P1": "PT", "SP1": "LAL", "I1": "ITA", "I2": "ITA2", "D1": "BUN", "F1": "FRA", "N1": "NED", "T1": "TUR"}

def pede_mes(cod, espn, mes):
    """Um mes inteiro de uma vez; se a fonte recusar, dia por dia."""
    url = f"https://site.api.espn.com/apis/site/v2/sports/soccer/{espn}/scoreboard?dates={mes}"
    try:
        return le_jogos(cod, json.loads(baixa(url))), True
    except Exception as e:
        print(f"  {cod} {mes}: mes recusado ({e}), indo dia por dia")
    d = dt.date(int(mes[:4]), int(mes[4:]), 1)
    dias = []
    while f"{d:%Y%m}" == mes and d <= dt.date.today():
        dias.append(d)
        d += dt.timedelta(days=1)
    with ThreadPoolExecutor(6) as ex:
        res = list(ex.map(lambda x: um_dia(cod, espn, x), dias))
    return [j for l, _ in res for j in l], not any(e for _, e in res)

def meses(desde):
    a, m = int(desde[:4]), int(desde[4:])
    hoje = dt.date.today()
    while (a, m) <= (hoje.year, hoje.month):
        yield f"{a}{m:02d}"
        a, m = (a + 1, 1) if m == 12 else (a, m + 1)

def separa_grupos(jogos):
    """A fonte nao diz o grupo: junta os times que jogaram entre si e numera os grupos."""
    g = [j for j in jogos if j["c"] == "LIB" and j.get("s") == "group-stage"]
    pai = {}
    def raiz(t):
        while pai.setdefault(t, t) != t:
            t = pai[t]
        return t
    for j in g:
        pai[raiz(j["m"])] = raiz(j["v"])
    nomes = {}
    for j in sorted(g, key=lambda x: (x["d"], x["m"])):
        j["r"] = "Grupo %d" % nomes.setdefault(raiz(j["m"]), len(nomes) + 1)

def conferente(jogos):
    """Confere os campeonatos: guarda todos os resultados encerrados e avisa o que ficou sem placar."""
    try:
        mem = json.loads(baixa(f"{SITE}/dados/resultados.json"))
    except Exception:
        mem = {"feito": [], "jogos": []}
    tudo = list(mem["jogos"])
    for cod, espn in LIGAS.items():
        if cod in mem["feito"]:
            continue
        ok = True
        for mes in meses(COPAS.get(cod, INICIO_LIGAS)):
            lista, certo = pede_mes(cod, espn, mes)
            tudo += lista
            ok = ok and certo
        if ok:
            mem["feito"].append(cod)
    tudo += jogos
    fim = {(j["c"], j["d"][:10], j["m"], j["v"]): dict(j, o=None, r=FASES.get(j.get("s"), j.get("r", ""))) for j in tudo
           if j["gm"] is not None and (j["c"] in COPAS or j["d"] >= "2026-12-21")}
    mem["jogos"] = list(fim.values())
    separa_grupos(mem["jogos"])
    grava("resultados.json", json.dumps(mem, ensure_ascii=False))
    limite = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=1)).strftime("%Y-%m-%dT%H:%MZ")
    sem = [j for j in jogos if j["gm"] is None and j["d"] < limite]
    for c in LIGAS:
        n = sum(1 for j in mem["jogos"] if j["c"] == c)
        p = sum(1 for j in sem if j["c"] == c)
        print(f"CONFERENTE {c}: {n} resultados, {p} sem placar")
    for c in COPAS:
        fases = {}
        for j in mem["jogos"]:
            if j["c"] == c:
                k = f"{j.get('s')} => {j.get('r') or '?'}"
                fases[k] = fases.get(k, 0) + 1
        print(f"FASES {c}: {fases}")

def ranking(jogos):
    """Memoria por campeonato: quantos jogos futuros cada fonte trouxe com odds, somado a cada rodada."""
    try:
        memoria = json.loads(baixa(f"{SITE}/dados/ranking.json"))
    except Exception:
        memoria = {}
    achados = {}
    try:
        with open("site/dados/odds.csv", encoding="utf-8") as f:
            for linha in csv.DictReader(f):
                c = FD.get(linha.get("Div"))
                if c and linha.get("AvgH"):
                    achados[(c, "football-data")] = achados.get((c, "football-data"), 0) + 1
    except OSError:
        pass
    for j in jogos:
        if j["o"]:
            achados[(j["c"], "ESPN")] = achados.get((j["c"], "ESPN"), 0) + 1
    for (c, fonte), n in achados.items():
        liga = memoria.setdefault(c, {})
        liga[fonte] = liga.get(fonte, 0) + n
    grava("ranking.json", json.dumps(memoria))
    for c, fontes in sorted(memoria.items()):
        ordem = sorted(fontes, key=fontes.get, reverse=True)
        agora = ", ".join(f"{f}={achados.get((c, f), 0)}" for f in ordem)
        print(f"RANKING {c}: {agora}")

if __name__ == "__main__":
    os.makedirs("site/dados", exist_ok=True)
    ok = [robo_odds(), robo_jogos()]
    if not any(ok):
        sys.exit("Nenhuma fonte respondeu.")
