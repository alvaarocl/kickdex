"""
Árbitro de cada partido vía football-data.org.

ESPN dejó de publicar el árbitro hacia el 20-sep-2026 (gameInfo.officials vacío
en todas las ligas) y los perfiles se quedaron congelados sin que nadie avisara.
Este script recupera el nombre desde football-data.org (campo `referees` de
/competitions/{code}/matches, una petición por liga) y lo cruza con las tarjetas
y faltas que ya tenemos partido a partido en espn_player_matches.csv.

- Partidos jugados sin árbitro → se AÑADEN a DATOS/referees_matches.csv.
- Partidos futuros con árbitro → DATOS/referee_assignments.json.
- Nunca sobrescribe un árbitro conocido ni escribe un nombre vacío.

Sin FOOTBALL_DATA_API_KEY termina sin tocar nada.
"""

from __future__ import annotations

import csv
import json
import os
import sys
import time
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterable

import requests

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.config import CURRENT_SEASON_START, FOOTBALL_DATA_ORG_COMPETITION_CODES, LEAGUES
from app.data.loader import normalize_fd_org_team_name
from scripts.update_espn_data import (
    ASSIGNMENTS_PATH, CUP_COMPETITIONS, FIELDNAMES, OUT_PATH, PLAYERS_PATH, TeamMatcher,
)

API = "https://api.football-data.org/v4/competitions/{code}/matches"
PAUSE_SECONDS = 6.5  # plan gratuito: 10 peticiones por minuto
SOURCE = "football-data.org"
CODES = {**FOOTBALL_DATA_ORG_COMPETITION_CODES, "CL": "CL"}


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def main_referee(match: dict[str, Any]) -> str | None:
    """Árbitro principal. Los asistentes, el VAR y los tipos desconocidos no cuentan."""
    for r in match.get("referees") or []:
        if r.get("type") == "REFEREE" and (r.get("name") or "").strip():
            return r["name"].strip()
    return None


def match_totals(rows: Iterable[dict[str, str]]) -> dict[tuple[str, str, str], list[dict[str, Any]]]:
    """(liga, local, visitante) → [{date, yellow_cards, red_cards, fouls, goles}]."""
    acc: dict[str, dict[str, Any]] = {}
    for r in rows:
        home, away = (r["team"], r["opponent"]) if r["venue"] == "H" else (r["opponent"], r["team"])
        m = acc.setdefault(r["event_id"], {
            "event_id": r["event_id"], "date": r["date"], "league": r["league"], "home": home, "away": away,
            "yellow_cards": 0, "red_cards": 0, "fouls": 0, "sides": set(),
        })
        m["sides"].add(r["venue"])
        for src, dst in (("crdy", "yellow_cards"), ("crdr", "red_cards"), ("fls", "fouls")):
            m[dst] += int(float(r.get(src) or 0))
        # ESPN omite la segunda amarilla del expulsado: el árbitro sí la enseñó.
        m["yellow_cards"] += r.get("red_type") == "2y"
    out = defaultdict(list)
    for m in acc.values():
        if m.pop("sides") == {"H", "A"}:  # con un solo equipo, los totales serían falsos
            out[(m["league"], m["home"], m["away"])].append(m)
    return out


def find_match(totals, league: str, day: str, home: str, away: str) -> dict[str, Any] | None:
    # Las fuentes pueden diferir un día por la zona horaria.
    target = date.fromisoformat(day)
    near = [m for m in totals.get((league, home, away), [])
            if abs((date.fromisoformat(m["date"]) - target).days) <= 1]
    return near[0] if len(near) == 1 else None


def collect(league: str, payload: dict[str, Any], totals, known: set[tuple], resolve) -> tuple[list[dict], list[dict]]:
    rows, upcoming = [], []
    for m in payload.get("matches") or []:
        ref = main_referee(m)
        if not ref:
            continue
        home, away = resolve(league, (m.get("homeTeam") or {})), resolve(league, (m.get("awayTeam") or {}))
        if not home or not away:
            continue
        day = m["utcDate"][:10]
        if m.get("status") in ("SCHEDULED", "TIMED"):
            upcoming.append({"league": league, "date": day, "home": home, "away": away, "referee": ref, "source": SOURCE})
            continue
        if m.get("status") != "FINISHED":
            continue
        stats = find_match(totals, league, day, home, away)
        if not stats or (league, stats["date"], home, away) in known:
            continue
        score = (m.get("score") or {}).get("fullTime") or {}
        rows.append({
            "fixture_id": f"espn:{stats['event_id']}", "date": stats["date"], "league": league,
            "league_name": LEAGUES.get(league, CUP_COMPETITIONS.get(league, {}).get("name", league)),
            "referee": ref, "home": home, "away": away,
            "home_score": score.get("home"), "away_score": score.get("away"),
            "yellow_cards": stats["yellow_cards"], "red_cards": stats["red_cards"], "fouls": stats["fouls"],
            "penalties": "", "source": SOURCE, "updated_at": _now(),
        })
    return rows, upcoming


def merge_assignments(existing: list[dict], new: list[dict], today: str) -> list[dict]:
    key = lambda a: (a["league"], a["date"], a["home"], a["away"])
    merged = {key(a): a for a in existing if a.get("date", "") >= today}
    merged.update({key(a): a for a in new if a["date"] >= today})
    return [merged[k] for k in sorted(merged)]


def main() -> int:
    token = os.getenv("FOOTBALL_DATA_API_KEY")
    if not token:
        print("SKIP árbitros football-data.org: falta FOOTBALL_DATA_API_KEY")
        return 0
    with PLAYERS_PATH.open(encoding="utf-8", newline="") as fh:
        totals = match_totals(csv.DictReader(fh))
    known: set[tuple] = set()
    if OUT_PATH.exists():
        with OUT_PATH.open(encoding="utf-8", newline="") as fh:
            known = {(r["league"], r["date"], r["home"], r["away"]) for r in csv.DictReader(fh)}

    teams = TeamMatcher()

    def resolve(league: str, team: dict[str, Any]) -> str | None:
        names = [normalize_fd_org_team_name(team.get("name")), team.get("name"), team.get("shortName")]
        return teams.match(league, *names) or (names[0] if league in CUP_COMPETITIONS else None)

    start = str(CURRENT_SEASON_START)[:10]
    end = (date.today() + timedelta(days=14)).isoformat()
    all_rows, all_upcoming, failed = [], [], []
    for i, (league, code) in enumerate(CODES.items()):
        if i:
            time.sleep(PAUSE_SECONDS)
        try:
            res = requests.get(API.format(code=code), headers={"X-Auth-Token": token},
                               params={"dateFrom": start, "dateTo": end}, timeout=30)
            res.raise_for_status()
            payload = res.json()
        except (requests.RequestException, ValueError) as exc:
            failed.append(league)
            print(f"   {league}: {type(exc).__name__} {getattr(getattr(exc, 'response', None), 'status_code', '')}")
            continue
        rows, upcoming = collect(league, payload, totals, known, resolve)
        total = len(payload.get("matches") or [])
        named = sum(1 for m in payload.get("matches") or [] if main_referee(m))
        print(f"   {league}: {named}/{total} partidos con árbitro, {len(rows)} nuevos, {len(upcoming)} designados")
        all_rows += rows
        all_upcoming += upcoming

    if all_rows:
        new_file = not OUT_PATH.exists()
        with OUT_PATH.open("a", encoding="utf-8", newline="") as fh:
            writer = csv.DictWriter(fh, fieldnames=FIELDNAMES)
            if new_file:
                writer.writeheader()
            writer.writerows(sorted(all_rows, key=lambda r: (r["league"], r["date"])))
    try:
        existing = json.loads(ASSIGNMENTS_PATH.read_text(encoding="utf-8")).get("items", [])
    except (OSError, ValueError):
        existing = []
    ASSIGNMENTS_PATH.write_text(json.dumps({
        "updated_at": _now(), "items": merge_assignments(existing, all_upcoming, date.today().isoformat()),
    }, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"OK árbitros football-data.org: {len(all_rows)} partidos, {len(all_upcoming)} designaciones"
          + (f", fallaron {', '.join(failed)}" if failed else ""))
    return 1 if len(failed) == len(CODES) else 0


if __name__ == "__main__":
    sys.exit(main())
