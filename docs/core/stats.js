// Motor de análisis: funciones puras sobre las filas de docs/data/team/*.json.
// Regla de la casa: toda frecuencia viaja con su muestra, y "sin dato" no es 0.

export function decode(cols, rows) {
  return rows.map(r => Object.fromEntries(cols.map((c, i) => [c, r[i] ?? null])));
}

const avg = xs => (xs.length ? xs.reduce((a, b) => a + b, 0) / xs.length : null);

// venue: "home" | "away" | null. `last` se aplica al final: "los 10 últimos
// partidos fuera como titular", no "los de fuera dentro de los 10 últimos".
export function filterRows(rows, { venue, leagues, starter, minMinutes, rival, from, to, last } = {}) {
  const out = rows.filter(r =>
    (!venue || r.h === (venue === "home" ? 1 : 0)) &&
    (!leagues?.length || leagues.includes(r.lg)) &&
    (!starter || r.xi === 1) &&
    (!minMinutes || (r.min ?? 0) >= minMinutes) &&
    (!rival || r.opp === rival) &&
    (!from || r.d >= from) && (!to || r.d <= to));
  return last ? out.slice(-last) : out;
}

// Intervalo de Wilson al 90 %: qué frecuencia real es compatible con la muestra.
// 5 de 5 no es "100 %", es "entre 65 % y 100 %".
export function interval(hits, total, z = 1.645) {
  if (!total) return null;
  const p = hits / total, z2 = z * z, d = 1 + z2 / total;
  const mid = (p + z2 / (2 * total)) / d;
  const half = (z * Math.sqrt((p * (1 - p)) / total + z2 / (4 * total * total))) / d;
  return [Math.max(0, mid - half), Math.min(1, mid + half)];
}

// Cuántas veces llegó a `line` o más. `value` puede ser una columna o una función
// (p. ej. r => r.c + r.ca para los córners del partido).
export function hitRate(rows, value, line) {
  const get = typeof value === "function" ? value : r => r[value];
  const vals = rows.map(get).filter(v => v !== null && Number.isFinite(v));
  const hits = vals.filter(v => v >= line).length;
  return { hits, total: vals.length, rate: vals.length ? hits / vals.length : null, range: interval(hits, vals.length), mean: avg(vals) };
}

// Suma de dos columnas que es null si falta alguna.
export const both = (a, b) => r => (r[a] === null || r[b] === null ? null : r[a] + r[b]);

export function per90(rows, col) {
  const ok = rows.filter(r => r[col] !== null && r.min);
  const min = ok.reduce((t, r) => t + r.min, 0);
  return min ? (ok.reduce((t, r) => t + r[col], 0) / min) * 90 : null;
}

// Cuota mínima para que una frecuencia deje de perder dinero a la larga. Es
// aritmética (1/p), no un pronóstico: con 8 de 10 hace falta al menos 1,25.
export const breakEven = rate => (rate > 0 ? 1 / rate : null);

const LINES = {
  G: ["G"], D: ["D", "CD", "CB", "LB", "RB", "LWB", "RWB", "SW"],
  M: ["M", "CM", "DM", "AM", "LM", "RM", "RCM", "LCM"], F: ["F", "CF", "LF", "RF", "ST", "LW", "RW", "S", "RCF", "LCF"],
};
export function lineOf(position) {
  const code = (position || "").split("-")[0];
  return Object.keys(LINES).find(k => LINES[k].includes(code)) || null;
}

// Cruce jugador × rival: qué hace él por 90 min y qué concede ese rival a su línea
// respecto a la media de su liga. Son dos hechos puestos juntos, no una predicción.
export function matchup({ rows, line, col, allowed, leagueMean }) {
  const own = per90(rows, col);
  const faced = per90(allowed || [], col);
  return {
    line, own, sample: rows.length,
    conceded: faced, concededSample: (allowed || []).length,
    versusLeague: faced !== null && leagueMean ? faced / leagueMean - 1 : null,
  };
}

// Perfil de un árbitro a partir de partidos (sin repetir el mismo partido visto
// por los dos equipos) y comparado con el resto de la liga.
export function refereeProfile(matches, name) {
  const unique = new Map();
  for (const m of matches) {
    if (m.h !== 1) continue;
    unique.set(`${m.d}|${m.lg}|${m.opp}|${m.team ?? ""}`, m);
  }
  const all = [...unique.values()], his = all.filter(m => m.ref === name);
  const mean = (list, a, b) => avg(list.map(both(a, b)).filter(v => v !== null));
  const block = list => ({ matches: list.length, yellows: mean(list, "y", "ya"), reds: mean(list, "r", "ra"), fouls: mean(list, "f", "fa") });
  return { season: block(his), last20: block(his.slice(-20)), league: block(all) };
}
