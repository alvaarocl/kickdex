"""
Datos por equipo para la app: todo lo necesario para filtrar en el navegador.

Antes la ficha de un partido descargaba ~20 MB (h2h.json pesa 7,7 MB) con
resúmenes ya calculados que no se podían refiltrar. Ahora cada equipo tiene:

  docs/data/team/{slug}.json     últimas 3 temporadas + jugadores partido a partido
  docs/data/history/{slug}.json  el resto del histórico (solo cambia al cerrar año)
  docs/data/search.json          índice ligero de equipos y jugadores

Las filas van en columnas para ahorrar peso; `null` significa "sin dato", nunca 0.
El cara a cara sale de las filas del propio equipo, sin fichero aparte.
"""

from __future__ import annotations

import csv
import json
import sys
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterable

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

DATA = ROOT / "docs" / "data"
PLAYERS_CSV = ROOT / "DATOS" / "espn_player_matches.csv"
RECENT_SEASONS = 3

# Desde el punto de vista del equipo: x = propio, xa = del rival.
MATCH_COLS = ["d", "lg", "opp", "h", "gf", "ga", "htf", "hta", "s", "sa", "st", "sta", "c", "ca",
              "f", "fa", "y", "ya", "r", "ra", "ref", "ow", "od", "ol", "oc"]
PLAYER_COLS = ["d", "lg", "opp", "h", "xi", "min", "gls", "ast", "sh", "sot", "fls", "fld", "y", "r"]
ALLOWED_COLS = ["d", "lg", "h", "min", "sh", "sot", "fls", "fld", "y"]
# columna propia → (columna del local, columna del visitante) en football-data
PAIRS = {"gf": ("FTHG", "FTAG"), "htf": ("HTHG", "HTAG"), "s": ("HS", "AS"), "st": ("HST", "AST"),
         "c": ("HC", "AC"), "f": ("HF", "AF"), "y": ("HY", "AY"), "r": ("HR", "AR")}
AGAINST = {"gf": "ga", "htf": "hta", "s": "sa", "st": "sta", "c": "ca", "f": "fa", "y": "ya", "r": "ra"}


def _int(v: Any) -> int | None:
    try:
        f = float(v)
        return int(f) if f == f else None  # NaN != NaN
    except (TypeError, ValueError):
        return None


def _odd(v: Any) -> float | None:
    try:
        f = float(v)
        return round(f, 2) if f == f and f > 1 else None
    except (TypeError, ValueError):
        return None


# Cuotas 1X2 por orden de preferencia. Siempre las tres de la misma casa. Las
# columnas con C son de cierre; las demás se recogen días antes del partido.
ODDS_TRIPLES = [(("AvgCH", "AvgCD", "AvgCA"), 1), (("PSCH", "PSCD", "PSCA"), 1), (("B365CH", "B365CD", "B365CA"), 1),
                (("AvgH", "AvgD", "AvgA"), 0), (("B365H", "B365D", "B365A"), 0)]


def pick_odds(row: dict[str, Any]) -> tuple[list[float | None], int | None]:
    for cols, closing in ODDS_TRIPLES:
        odds = [_odd(row.get(c)) for c in cols]
        if all(odds):
            return odds, closing
    return [None, None, None], None


def _text(v: Any) -> str | None:
    return v.strip() or None if isinstance(v, str) else None


def two_sides(row: dict[str, Any]) -> list[tuple[str, dict[str, Any]]]:
    """Una fila de football-data → la vista de cada equipo."""
    out = []
    base = {"d": row["date"], "lg": row["Div"], "ref": _text(row.get("Referee"))}
    odds, closing = pick_odds(row)
    for home in (True, False):
        m = {**base, "h": int(home), "opp": row["AwayTeam" if home else "HomeTeam"],
             "ow": odds[0 if home else 2], "od": odds[1], "ol": odds[2 if home else 0], "oc": closing}
        for own, (hc, ac) in PAIRS.items():
            m[own] = _int(row.get(hc if home else ac))
            m[AGAINST[own]] = _int(row.get(ac if home else hc))
        out.append((row["HomeTeam" if home else "AwayTeam"], m))
    return out


def espn_sides(rows: Iterable[dict[str, str]]) -> list[tuple[str, dict[str, Any]]]:
    """Totales de equipo sumando jugadores, para partidos que football-data aún no
    trae (se actualiza dos veces por semana) y para la Champions, que no cubre.
    Los córners y el descanso no se pueden deducir: quedan en null."""
    games: dict[str, dict[str, Any]] = {}
    for r in rows:
        g = games.setdefault(r["event_id"], {"d": r["date"], "lg": r["league"], "H": None, "A": None})
        side = g[r["venue"]] = g[r["venue"]] or {"team": r["team"], "gf": 0, "s": 0, "st": 0, "f": 0, "y": 0, "r": 0, "og": 0}
        for src, dst in (("gls", "gf"), ("sh", "s"), ("sot", "st"), ("fls", "f"), ("crdy", "y"), ("crdr", "r"), ("og", "og")):
            side[dst] += _int(r.get(src)) or 0
        side["y"] += r.get("red_type") == "2y"
    out = []
    for g in games.values():
        if not g["H"] or not g["A"]:
            continue
        for me, rival, home in ((g["H"], g["A"], 1), (g["A"], g["H"], 0)):
            m = {"d": g["d"], "lg": g["lg"], "opp": rival["team"], "h": home,
                 "gf": me["gf"] + rival["og"], "ga": rival["gf"] + me["og"]}
            for k in ("s", "st", "f", "y", "r"):
                m[k], m[AGAINST[k]] = me[k], rival[k]
            out.append((me["team"], m))
    return out


def merge_matches(official: list[dict], derived: list[dict]) -> list[dict]:
    """football-data manda; ESPN solo añade lo que falta. ±1 día por zona horaria."""
    seen = {(m["lg"], m["opp"], m["h"], m["d"]) for m in official}
    extra = []
    for m in derived:
        day = date.fromisoformat(m["d"])
        if not any((m["lg"], m["opp"], m["h"], (day + timedelta(days=k)).isoformat()) in seen for k in (-1, 0, 1)):
            extra.append(m)
    return sorted(official + extra, key=lambda m: m["d"])


def player_log(rows: Iterable[dict[str, str]]) -> dict[str, list[dict[str, Any]]]:
    """Jugadores por su equipo MÁS RECIENTE, con todos sus partidos de la temporada
    (incluidos los del equipo anterior y la Champions)."""
    by_id = defaultdict(list)
    for r in rows:
        if (_int(r["minutes"]) or 0) > 0:
            by_id[r["player_id"]].append(r)
    out = defaultdict(list)
    for pid, games in by_id.items():
        games.sort(key=lambda r: r["date"])
        last = games[-1]
        positions = [g["position"] for g in games if g["position"] and g["position"] != "SUB"]
        out[last["team"]].append({
            "id": pid, "n": last["player"], "pos": max(set(positions), key=positions.count) if positions else None,
            "rows": [[g["date"], g["league"], g["opponent"], int(g["venue"] == "H"), int(g["starter"] or 0),
                      *(_int(g[k]) for k in ("minutes", "gls", "ast", "sh", "sot", "fls", "fld", "crdy", "crdr"))]
                     for g in games],
        })
    for squad in out.values():
        squad.sort(key=lambda p: -sum(r[5] for r in p["rows"]))
    return out


def line_of(position: str | None) -> str | None:
    """Línea del campo a partir del código de ESPN ("CD-L" → D)."""
    code = (position or "").split("-")[0]
    if code == "G":
        return "G"
    if code in {"D", "CD", "CB", "LB", "RB", "LWB", "RWB", "SW"}:
        return "D"
    if code in {"M", "CM", "DM", "AM", "LM", "RM", "RCM", "LCM"}:
        return "M"
    if code in {"F", "CF", "LF", "RF", "ST", "LW", "RW", "S", "RCF", "LCF"}:
        return "F"
    return None


def allowed_by_line(rows: Iterable[dict[str, str]]) -> dict[str, dict[str, list]]:
    """Lo que cada equipo concede a cada línea rival, partido a partido.

    equipo → línea → [[fecha, liga, en casa, minutos, tiros, a puerta, faltas hechas
    por esa línea, faltas que le hicieron, amarillas]]. El suplente cuenta en su
    posición habitual, porque ESPN solo lo marca como SUB."""
    rows = [r for r in rows if (_int(r["minutes"]) or 0) > 0]
    usual: dict[str, list[str]] = defaultdict(list)
    for r in rows:
        if line_of(r["position"]):
            usual[r["player_id"]].append(line_of(r["position"]))
    games: dict[tuple, list[int]] = {}
    for r in rows:
        seen = usual.get(r["player_id"])
        line = line_of(r["position"]) or (max(set(seen), key=seen.count) if seen else None)
        if not line or line == "G":
            continue
        acc = games.setdefault((r["opponent"], line, r["date"], r["league"], int(r["venue"] == "A")), [0] * 6)
        for i, k in enumerate(("minutes", "sh", "sot", "fls", "fld", "crdy")):
            acc[i] += _int(r[k]) or 0
    out: dict[str, dict[str, list]] = defaultdict(lambda: defaultdict(list))
    for (team, line, day, lg, home), vals in sorted(games.items(), key=lambda kv: (kv[0][0], kv[0][1], kv[0][2])):
        out[team][line].append([day, lg, home, *vals])
    return out


def split_recent(matches: list[dict], season_start_year: int) -> tuple[list[dict], list[dict]]:
    cut = f"{season_start_year - RECENT_SEASONS + 1}-07-01"
    return [m for m in matches if m["d"] >= cut], [m for m in matches if m["d"] < cut]


def _rows(matches: list[dict]) -> list[list]:
    return [[m.get(c) for c in MATCH_COLS] for m in matches]


def _write(path: Path, payload: dict) -> bool:
    """Solo escribe si cambia el contenido: evita 200 ficheros nuevos por commit."""
    text = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    if path.exists() and path.read_text(encoding="utf-8") == text:
        return False
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return True


def build(df, player_rows: list[dict[str, str]], assets: dict[str, dict], season_year: int, out: Path = DATA) -> dict[str, int]:
    official = defaultdict(list)
    for row in df.to_dict("records"):
        for team, m in two_sides(row):
            official[team].append(m)
    derived = defaultdict(list)
    for team, m in espn_sides(player_rows):
        derived[team].append(m)
    squads = player_log(player_rows)
    allowed = allowed_by_line(player_rows)

    written, teams, players = 0, [], []
    for key, asset in sorted(assets.items()):
        slug = asset["slug"]
        recent, old = split_recent(merge_matches(official[key], derived[key]), season_year)
        written += _write(out / "team" / f"{slug}.json", {
            "key": key, "league": asset.get("league"), "last": recent[-1]["d"] if recent else None,
            "cols": MATCH_COLS, "matches": _rows(recent),
            "pcols": PLAYER_COLS, "players": squads.get(key, []),
            "acols": ALLOWED_COLS, "allowed": allowed.get(key, {}), "older": len(old),
        })
        if old:
            written += _write(out / "history" / f"{slug}.json", {"cols": MATCH_COLS, "matches": _rows(old)})
        teams.append([slug, key, asset.get("league")])
        players += [[p["id"], p["n"], slug, p["pos"]] for p in squads.get(key, [])]
    _write(out / "search.json", {"teams": teams, "players": players})
    return {"equipos": len(teams), "jugadores": len(players), "ficheros": written}


def main() -> int:
    from app.config import CURRENT_SEASON_START
    from app.data.loader import load_matches

    df = load_matches()
    if df.empty:
        print("ERROR: sin CSV históricos; no se tocan los datos por equipo")
        return 1
    wanted = ["Div", "HomeTeam", "AwayTeam", "Referee", *(c for cols, _ in ODDS_TRIPLES for c in cols),
              *(c for pair in PAIRS.values() for c in pair)]
    dates = df["Date"].dt.strftime("%Y-%m-%d")
    df = df[[c for c in wanted if c in df.columns]].copy()
    df["date"] = dates
    df = df[df["FTHG"].notna() & df["FTAG"].notna()]
    with PLAYERS_CSV.open(encoding="utf-8", newline="") as fh:
        rows = list(csv.DictReader(fh))
    assets = json.loads((DATA / "team_assets.json").read_text(encoding="utf-8"))["teams"]
    stats = build(df, rows, assets, int(str(CURRENT_SEASON_START)[:4]))
    print(f"OK datos por equipo: {stats}  {datetime.now(timezone.utc):%H:%M}Z")
    return 0


if __name__ == "__main__":
    sys.exit(main())
