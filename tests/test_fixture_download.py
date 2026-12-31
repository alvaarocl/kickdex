from app.data.fixture_download import _canonical_team, fixture_download_slugs


def test_canonical_team_matches_suffix_names():
    teams = ["Blackburn", "Leicester", "QPR", "Sheffield Weds"]

    assert _canonical_team("Blackburn Rovers", teams) == "Blackburn"
    assert _canonical_team("Leicester City", teams) == "Leicester"
    assert _canonical_team("Queens Park Rangers", teams) == "QPR"
    assert _canonical_team("Sheffield Wednesday", teams) == "Sheffield Weds"


def test_fixture_download_slugs_follow_current_season():
    assert fixture_download_slugs(2026)["SP1"] == "la-liga-2026"
    assert fixture_download_slugs(2026)["E0"] == "epl-2026"


def test_canonical_team_handles_current_season_feed_names():
    assert _canonical_team("R. Racing Club", ["Santander", "Elche"]) == "Santander"
    assert _canonical_team("Atl. Madrid", ["Ath Madrid", "Malaga"]) == "Ath Madrid"
    assert _canonical_team(
        "RCD Espanyol de Barcelona", ["Barcelona", "Espanol"]
    ) == "Espanol"
    assert _canonical_team("Internazionale", ["Inter", "Milan"]) == "Inter"
    assert _canonical_team("Fortuna Sittard", ["For Sittard", "Ajax"]) == "For Sittard"


def test_midnight_utc_is_treated_as_unconfirmed_kickoff():
    from datetime import datetime, timezone
    from zoneinfo import ZoneInfo
    from app.data.fixture_download import _local_date_time

    madrid = ZoneInfo("Europe/Madrid")
    # Marcador de FixtureDownload: no es "viernes 02:00" en Madrid.
    assert _local_date_time(datetime(2026, 10, 9, 0, 0, tzinfo=timezone.utc), madrid) == ("2026-10-09", "")
    assert _local_date_time(datetime(2026, 10, 10, 13, 30, tzinfo=timezone.utc), madrid) == ("2026-10-10", "15:30")


def _match(date, time, **extra):
    return {"league": "SP1", "date": date, "time": time, "home": "Vallecano", "away": "Athletic Club", **extra}


def test_rescheduled_match_is_counted_once():
    from scripts.build_data import _align_rescheduled, _merge_fixture_lists

    # Suspendido el 10 de octubre y terminado el 9 de diciembre.
    csv = [_match("2026-10-10", "13:00", home_score=0, away_score=5, status="finished")]
    feed = [_match("2026-12-09", "20:00", status="finished", round=8)]
    _align_rescheduled(csv, feed)
    merged = _merge_fixture_lists(primary=csv, secondary=feed)
    assert len(merged) == 1
    assert (merged[0]["date"], merged[0]["time"], merged[0]["away_score"], merged[0]["round"]) == ("2026-12-09", "20:00", 5, 8)


def test_provisional_feed_date_gives_way_to_the_played_one():
    from scripts.build_data import _align_rescheduled, _merge_fixture_lists

    csv = [_match("2026-10-10", "13:00", status="finished")]
    feed = [_match("2026-10-09", "", status="finished")]
    _align_rescheduled(csv, feed)
    merged = _merge_fixture_lists(primary=csv, secondary=feed)
    assert [m["date"] for m in merged] == ["2026-10-10"]
