import test from "node:test";
import assert from "node:assert/strict";
import * as S from "../../docs/core/stats.js";

const rows = S.decode(["d", "lg", "opp", "h", "xi", "min", "sh"], [
  ["2026-09-01", "SP1", "A", 1, 1, 90, 3], ["2026-09-08", "CL", "B", 0, 1, 80, 1],
  ["2026-09-15", "SP1", "C", 0, 0, 20, 0], ["2026-09-22", "SP1", "A", 1, 1, 90, null],
  ["2026-09-29", "SP1", "D", 0, 1, 90, 2],
]);

test("`last` se aplica después de los demás filtros", () => {
  assert.deepEqual(S.filterRows(rows, { venue: "away", last: 2 }).map(r => r.opp), ["C", "D"]);
  assert.deepEqual(S.filterRows(rows, { venue: "away", starter: true }).map(r => r.opp), ["B", "D"]);
  assert.equal(S.filterRows(rows, { leagues: ["SP1"], minMinutes: 60 }).length, 3);
});

test("un partido sin dato no cuenta ni como acierto ni como fallo", () => {
  const h = S.hitRate(rows, "sh", 2);
  assert.deepEqual([h.hits, h.total, h.mean], [2, 4, 1.5]);
  assert.equal(S.hitRate([], "sh", 1).rate, null);
});

test("5 de 5 no es certeza", () => {
  const [lo, hi] = S.interval(5, 5);
  assert.ok(lo > 0.6 && lo < 0.7 && hi === 1);
  const big = S.interval(50, 100), small = S.interval(5, 10);
  assert.ok(big[1] - big[0] < small[1] - small[0]);
  assert.equal(S.interval(0, 0), null);
});

test("por 90 minutos ignora los partidos sin dato", () => {
  assert.equal(S.per90(rows, "sh").toFixed(3), ((6 / 280) * 90).toFixed(3));
});

test("suma de columnas y cuota de equilibrio", () => {
  assert.equal(S.both("a", "b")({ a: 1, b: null }), null);
  assert.equal(S.breakEven(0.8), 1.25);
  assert.equal(S.breakEven(0), null);
});

test("cruce contra el rival", () => {
  const allowed = [{ min: 270, sh: 9 }, { min: 270, sh: 3 }];
  const m = S.matchup({ rows: rows.slice(0, 2), line: "F", col: "sh", allowed, leagueMean: 1.6 });
  assert.equal(m.conceded, 2);
  assert.equal(m.versusLeague.toFixed(2), "0.25");
  assert.equal(S.matchup({ rows, line: "F", col: "sh", allowed: [], leagueMean: 1.6 }).versusLeague, null);
});

test("el árbitro no cuenta dos veces el mismo partido", () => {
  const g = (d, h, ref, y, ya) => ({ d, lg: "E0", opp: "X", h, ref, y, ya, r: 0, ra: 0, f: null, fa: 10 });
  const p = S.refereeProfile([g("1", 1, "Ana", 2, 3), g("1", 0, "Ana", 3, 2), g("2", 1, "Leo", 1, 0)], "Ana");
  assert.deepEqual([p.season.matches, p.season.yellows, p.season.fouls, p.league.matches], [1, 5, null, 2]);
});

test("líneas del campo", () => {
  assert.deepEqual(["CD-L", "AM-R", "RF", "G", "SUB", null].map(S.lineOf), ["D", "M", "F", "G", null, null]);
});
