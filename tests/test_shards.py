import json
from scripts import build_shards as bs

ROW = {"date": "2026-12-01", "Div": "SP1", "HomeTeam": "A", "AwayTeam": "B", "FTHG": 2, "FTAG": 1, "HS": 10, "AS": 7,
       "HC": float("nan"), "AC": 3, "Referee": " Ana ", "B365H": 2.0, "B365D": 3.0, "B365A": 4.0}


def p(team, venue, pid="1", **kw):
    return {"event_id": "9", "date": "2026-12-02", "league": "SP1", "team": team, "opponent": "B" if team == "A" else "A",
            "venue": venue, "player_id": pid, "player": f"J{pid}", "position": "F", "starter": "1", "minutes": "90",
            "gls": "0", "ast": "0", "sh": "0", "sot": "0", "fls": "0", "fld": "0", "crdy": "0", "crdr": "0", "og": "0",
            "red_type": "", **kw}


def test_vista_de_cada_equipo_y_null_sin_dato():
    (ta, a), (tb, b) = bs.two_sides(ROW)
    assert (ta, a["gf"], a["ga"], a["s"], a["sa"], a["h"], a["ow"], a["ol"], a["ref"]) == ("A", 2, 1, 10, 7, 1, 2.0, 4.0, "Ana")
    assert (tb, b["gf"], b["ga"], b["h"], b["ow"], b["ol"]) == ("B", 1, 2, 0, 4.0, 2.0)
    assert a["c"] is None and a["ca"] == 3 and a["f"] is None


def test_gol_en_propia_suma_al_rival():
    sides = dict(bs.espn_sides([p("A", "H", gls="1"), p("B", "A", "2", og="1", fls="3")]))
    assert (sides["A"]["gf"], sides["A"]["ga"], sides["A"]["fa"]) == (2, 0, 3)
    assert sides["B"]["ga"] == 2 and "c" not in sides["A"]
    assert bs.espn_sides([p("A", "H")]) == []


def test_no_duplica_el_mismo_partido_con_un_dia_de_diferencia():
    off = [bs.two_sides(ROW)[0][1]]
    same = dict(off[0], d="2026-12-02")
    assert len(bs.merge_matches(off, [same])) == 1
    assert len(bs.merge_matches(off, [dict(same, d="2027-02-02")])) == 2


def test_traspaso_conserva_partidos_y_va_al_equipo_actual():
    rows = [p("A", "H", date="2026-09-01", sh="2"), p("B", "A", date="2026-12-01"), p("B", "A", "2", minutes="0")]
    log = bs.player_log(rows)
    assert list(log) == ["B"] and len(log["B"]) == 1 and len(log["B"][0]["rows"]) == 2


def test_escritura_estable(tmp_path):
    import pandas as pd
    assets = {"A": {"slug": "a", "league": "SP1"}, "B": {"slug": "b", "league": "SP1"}}
    old = dict(ROW, date="2010-01-01")
    args = (pd.DataFrame([ROW, old]), [p("A", "H"), p("B", "A", "2")], assets, 2026, tmp_path)
    assert bs.build(*args)["ficheros"] == 4 and bs.build(*args)["ficheros"] == 0
    team = json.loads((tmp_path / "team/a.json").read_text())
    assert team["older"] == 1 and len(team["matches"]) == 1 and team["players"][0]["id"] == "1"
    assert "NaN" not in (tmp_path / "team/a.json").read_text()


def test_concedido_por_linea_usa_la_posicion_habitual_del_suplente():
    rows = [p("B", "A", position="RF", sh="3"), p("B", "A", date="2026-12-09", position="SUB", sh="2", minutes="20"),
            p("B", "A", "7", position="CD-L", fls="2"), p("B", "A", "8", position="SUB", sh="9")]
    got = bs.allowed_by_line(rows)["A"]
    assert got["F"] == [["2026-12-02", "SP1", 1, 90, 3, 0, 0, 0, 0], ["2026-12-09", "SP1", 1, 20, 2, 0, 0, 0, 0]]
    assert got["D"][0][6] == 2 and set(got) == {"F", "D"}


def test_cuotas_de_una_sola_casa_y_marcadas_si_son_de_cierre():
    row = {"AvgCH": 2.1, "AvgCD": None, "AvgCA": 3.9, "B365H": 2.0, "B365D": 3.0, "B365A": 4.0}
    assert bs.pick_odds(row) == ([2.0, 3.0, 4.0], 0)
    assert bs.pick_odds({**row, "AvgCD": 3.3}) == ([2.1, 3.3, 3.9], 1)
    assert bs.pick_odds({}) == ([None, None, None], None)
