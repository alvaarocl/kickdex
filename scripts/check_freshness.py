"""
Vigilante de frescura de datos (último paso del workflow diario).

La mayoría de pasos del workflow son `continue-on-error` para no tumbar la web
si una fuente falla — pero eso hacía que los fallos fueran silenciosos (p. ej.
players.json congelado semanas, árbitros de World Soccer Data sin actualizar
desde agosto). Este script falla (exit 1) si algún dominio lleva demasiado sin
actualizarse; GitHub avisa por email de los workflows programados que fallan.
Se ejecuta DESPUÉS del commit, así nunca bloquea la publicación de datos.
"""

from __future__ import annotations

import csv
import json
import sys
from datetime import date, datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "docs" / "data"

# dominio -> (cómo leer la fecha, máximo de horas permitido)
LIMITS_HOURS = {
    "meta.json": 36,
    "fixtures.json": 36,
    "standings.json": 48,
    "live_scores.json": 24,  # solo respaldo: el directo real va por ESPN desde el navegador
    "player_coverage.json (scrape)": 36,
    "espn_sync.json (árbitros, jugadores, próximos)": 36,
}


def _parse(ts: str | None) -> datetime | None:
    if not ts:
        return None
    try:
        return datetime.fromisoformat(str(ts).replace("Z", "+00:00"))
    except ValueError:
        return None


def _json_ts(name: str, *path: str) -> datetime | None:
    try:
        node = json.loads((DATA / name).read_text(encoding="utf-8"))
    except Exception:
        return None
    for key in path:
        node = (node or {}).get(key) if isinstance(node, dict) else None
    return _parse(node)


def collect() -> dict[str, datetime | None]:
    espn = None
    try:
        espn = _parse(json.loads((ROOT / "DATOS" / "espn_sync.json").read_text(encoding="utf-8")).get("updated_at"))
    except (OSError, ValueError):
        pass
    return {
        "meta.json": _json_ts("meta.json", "updated_at"),
        "fixtures.json": _json_ts("fixtures.json", "meta", "updated_at"),
        "standings.json": _json_ts("standings.json", "updated_at"),
        "live_scores.json": _json_ts("live_scores.json", "updated_at"),
        "player_coverage.json (scrape)": _json_ts("player_coverage.json", "scraped_at"),
        "espn_sync.json (árbitros, jugadores, próximos)": espn,
    }


def check(now: datetime | None = None) -> list[str]:
    now = now or datetime.now(timezone.utc)
    problems = []
    for name, stamp in collect().items():
        limit = LIMITS_HOURS[name]
        if stamp is None:
            problems.append(f"{name}: sin fecha de actualización")
            continue
        age = (now - stamp).total_seconds() / 3600
        status = "OK " if age <= limit else "OLD"
        print(f"  {status} {name}: hace {age:.1f} h (máx {limit} h)")
        if age > limit:
            problems.append(f"{name}: {age:.0f} h sin actualizar (máx {limit} h)")
    return problems


# ── Contenido, no solo fecha del fichero ──────────────────────────────────
# Los árbitros estuvieron congelados del 20-sep-2026 a ene-2027 con todo en verde:
# el fichero se reescribía a diario, pero sin partidos nuevos. Aquí se compara el
# último partido con árbitro de cada liga con el último partido jugado.
MAX_REFEREE_LAG_DAYS = 14
# Ligas con una fuente de árbitros operativa. En el resto el retraso se informa
# sin fallar: no hay nada que arreglar hasta que se añada una fuente.
REFEREE_LEAGUES_WITH_SOURCE = {"CL", "SP1", "E0", "E1", "I1", "D1", "F1", "N1"}


def referee_lag(last_match: dict[str, str], last_referee: dict[str, str]) -> dict[str, int]:
    """Días entre el último partido jugado y el último con árbitro, por liga."""
    epoch = "1970-01-01"
    return {
        lg: (date.fromisoformat(day) - date.fromisoformat(last_referee.get(lg) or epoch)).days
        for lg, day in last_match.items()
    }


def check_referees() -> list[str]:
    last_match: dict[str, str] = {}
    try:
        with (ROOT / "DATOS" / "espn_player_matches.csv").open(encoding="utf-8", newline="") as fh:
            for r in csv.DictReader(fh):
                last_match[r["league"]] = max(last_match.get(r["league"], ""), r["date"])
        referees = json.loads((DATA / "referees.json").read_text(encoding="utf-8"))
    except (OSError, ValueError, KeyError) as exc:
        return [f"árbitros: no se pudo comprobar ({exc})"]
    last_ref: dict[str, str] = {}
    for r in referees:
        last_ref[r["league"]] = max(last_ref.get(r["league"], ""), r.get("last_match") or "")
    problems = []
    for lg, lag in sorted(referee_lag(last_match, last_ref).items()):
        late = lag > MAX_REFEREE_LAG_DAYS
        print(f"  {'OLD' if late else 'OK '} árbitros {lg}: último partido con árbitro {last_ref.get(lg) or 'nunca'}"
              + ("" if lg in REFEREE_LEAGUES_WITH_SOURCE else " (liga sin fuente de árbitros)"))
        if late and lg in REFEREE_LEAGUES_WITH_SOURCE:
            problems.append(f"árbitros {lg}: {lag} días por detrás de los partidos")
    return problems


def main() -> int:
    problems = check() + check_referees()
    if problems:
        print("\nDATOS DESACTUALIZADOS:")
        for p in problems:
            print(f"  - {p}")
        return 1
    print("\nFRESHNESS OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
