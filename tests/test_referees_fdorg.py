from scripts.check_freshness import referee_lag
from scripts.update_referees_fdorg import collect, main_referee, match_totals, merge_assignments


def _p(event, venue, **kw):
    home, away = "Espanol", "Getafe"
    team, opp = (home, away) if venue == "H" else (away, home)
    return {"event_id": event, "date": "2026-11-30", "league": "SP1", "team": team, "opponent": opp, "venue": venue,
            "crdy": "0", "crdr": "0", "fls": "0", "red_type": "", **kw}


ROWS = [_p("1", "H", crdy="1", fls="3"), _p("1", "H", crdy="1", crdr="1", red_type="2y", fls="2"), _p("1", "A", fls="4")]


def _match(**kw):
    return {"utcDate": "2026-12-01T00:10:00Z", "status": "FINISHED", "homeTeam": {"name": "Espanol"},
            "awayTeam": {"name": "Getafe"}, "score": {"fullTime": {"home": 0, "away": 0}},
            "referees": [{"type": "REFEREE", "name": "Ana Pérez"}], **kw}


def _resolve(_league, team):
    return team.get("name")


def test_solo_cuenta_el_arbitro_principal():
    assert main_referee({"referees": [{"type": "VIDEO_ASSISTANT_REFEREE_N1", "name": "X"}]}) is None
    assert main_referee({"referees": [{"type": "REFEREE", "name": " "}]}) is None
    assert main_referee(_match()) == "Ana Pérez"


def test_totales_suman_doble_amarilla_y_exigen_ambos_equipos():
    m = match_totals(ROWS)[("SP1", "Espanol", "Getafe")][0]
    assert (m["yellow_cards"], m["red_cards"], m["fouls"]) == (3, 1, 9)
    assert not match_totals(ROWS[:2])


def test_cruza_con_un_dia_de_diferencia_y_no_duplica():
    totals = match_totals(ROWS)
    rows, _ = collect("SP1", {"matches": [_match()]}, totals, set(), _resolve)
    assert rows[0]["date"] == "2026-11-30" and rows[0]["fixture_id"] == "espn:1" and rows[0]["fouls"] == 9
    assert collect("SP1", {"matches": [_match()]}, totals, {("SP1", "2026-11-30", "Espanol", "Getafe")}, _resolve)[0] == []
    assert collect("SP1", {"matches": [_match(utcDate="2026-12-09T20:00:00Z")]}, totals, set(), _resolve)[0] == []


def test_designacion_nueva_sustituye_y_caducadas_se_van():
    a = {"league": "SP1", "date": "2027-01-10", "home": "A", "away": "B", "referee": "Viejo"}
    out = merge_assignments([a, {**a, "date": "2026-12-01"}], [{**a, "referee": "Nuevo"}], "2027-01-02")
    assert [x["referee"] for x in out] == ["Nuevo"]


def test_vigilante_detecta_arbitros_congelados():
    lag = referee_lag({"SP1": "2026-12-21", "E0": "2026-12-30", "F2": "2026-12-14"}, {"SP1": "2026-10-21", "E0": "2026-12-30"})
    assert lag["SP1"] == 61 and lag["E0"] == 0 and lag["F2"] > 1000
