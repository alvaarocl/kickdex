import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import * as L from "../../docs/core/live.js";

const load = f => JSON.parse(readFileSync(new URL(`fixtures/${f}.json`, import.meta.url)));
const board = load("scoreboard"), summary = load("summary");
const ok = body => ({ ok: true, json: async () => body });

test("lee un partido real en juego y descarta ligas no cubiertas", () => {
  const all = board.events.map(L.parseEvent);
  assert.ok(all.includes(null));
  const m = all.find(x => x?.id === "401875057");
  assert.equal(m.league, "I1");
  assert.equal(m.phase, "live");
  assert.deepEqual([m.home.name, m.home.score, m.away.name, m.away.score], ["Cagliari", 1, "Genoa", 1]);
  assert.equal(m.home.stats.fouls, 7);
  assert.equal(m.events.filter(e => e.kind === "goal").length, 2);
});

test("antes de empezar no hay marcador 0-0 ni estadísticas", () => {
  const m = board.events.map(L.parseEvent).find(x => x?.phase === "pre");
  assert.equal(m.home.score, null);
  assert.deepEqual(m.home.stats, {});
});

test("un dato ausente no se convierte en cero", () => {
  const s = L.parseSummary({ rosters: [{ homeAway: "home", roster: [{ starter: true, athlete: { id: 1 }, stats: [] }] }] });
  assert.deepEqual(s.home.players[0].stats, {});
});

test("las estadísticas de jugador cuadran con las del equipo", () => {
  const s = L.parseSummary(summary);
  for (const side of ["home", "away"]) {
    assert.equal(s[side].players.filter(p => p.starter).length, 11);
    const fouls = s[side].players.reduce((t, p) => t + (p.stats.fouls || 0), 0);
    assert.equal(fouls, s[side].stats.fouls);
  }
});

test("aplazados, descanso y goles anulados", () => {
  assert.equal(L.phaseOf({ type: { state: "post", name: "STATUS_POSTPONED" } }), "off");
  assert.equal(L.phaseOf({ type: { state: "in", name: "STATUS_HALFTIME" } }), "break");
  const m = (h, phase = "live") => ({ home: { score: h }, away: { score: 0 }, events: [], phase });
  assert.deepEqual(L.diffMatch(m(0), m(1)), [{ kind: "goal", side: "home" }]);
  assert.deepEqual(L.diffMatch(m(1), m(0)), [{ kind: "annulled", side: "home" }]);
  assert.deepEqual(L.diffMatch(null, m(1)), []);
});

test("de madrugada pide también el día anterior", () => {
  assert.deepEqual(L.dayStamps(new Date(2027, 0, 1, 0, 30)), ["20270101", "20261231"]);
  assert.deepEqual(L.dayStamps(new Date(2027, 0, 1, 15, 0)), ["20270101"]);
});

test("la cadencia se acelera cuando hay partido", () => {
  const now = 1e12;
  assert.equal(L.nextDelay([{ phase: "live" }], now), L.POLL.live);
  assert.equal(L.nextDelay([{ phase: "pre", kickoff: now + 60_000 }], now), L.POLL.soon);
  assert.equal(L.nextDelay([{ phase: "pre", kickoff: now + 9e6 }], now), L.POLL.idle);
});

test("si la fuente cae, conserva el último dato y deja de ser fresco", async () => {
  let t = new Date(2027, 0, 2, 13), fail = false;
  const live = L.createLive({ now: () => t, fetcher: async () => { if (fail) throw new Error("red"); return ok(board); } });
  const seen = await new Promise(res => { const off = live.subscribe(s => { off(); res(s); }); });
  assert.ok(seen.matches.length && live.isFresh());
  t = new Date(+t + L.STALE_MS + 1); fail = true;
  const after = await new Promise(res => { const off = live.subscribe(s => { if (s.error) { setTimeout(off); res(s); } }); });
  assert.equal(after.matches.length, seen.matches.length);
  assert.equal(live.isFresh(), false);
});
