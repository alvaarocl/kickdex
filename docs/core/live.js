// Directo: una única fuente de verdad para toda la web.
//
// ESPN publica en `soccer/all/scoreboard` todos los partidos del día en una sola
// respuesta (CORS abierto, caché de 1-10 s). Un solo sondeo cada 5 s sustituye a
// las 12 peticiones por liga. `soccer/all/summary` añade estadísticas de equipo
// y de jugador. Es una API pública no oficial: por eso cada dato lleva la hora en
// que se recibió y la interfaz deja de llamarlo "en directo" cuando envejece.

export const LEAGUES = {
  740: "SP1", 3921: "SP2", 700: "E0", 3914: "E1", 730: "I1", 3931: "I2",
  720: "D1", 3927: "D2", 710: "F1", 3926: "F2", 725: "N1", 775: "CL",
};
const BASE = "https://site.api.espn.com/apis/site/v2/sports/soccer/all";

export const POLL = { live: 5_000, soon: 20_000, idle: 120_000, detail: 10_000 };
export const STALE_MS = 45_000;

// ── Normalización ───────────────────────────────────────────────────────────

const num = v => {
  if (v === null || v === undefined || v === "") return null;
  const n = Number(v);
  return Number.isFinite(n) ? n : null;
};

const TEAM_STATS = {
  foulsCommitted: "fouls", wonCorners: "corners", possessionPct: "possession",
  shotsOnTarget: "shotsOn", totalShots: "shots", yellowCards: "yellows",
  redCards: "reds", offsides: "offsides", saves: "saves",
};
const PLAYER_STATS = {
  foulsCommitted: "fouls", foulsSuffered: "fouled", shotsOnTarget: "shotsOn",
  totalShots: "shots", yellowCards: "yellows", redCards: "reds",
  totalGoals: "goals", goalAssists: "assists", saves: "saves",
};

// Solo incluye lo que la fuente trae: un dato ausente nunca se convierte en 0.
function pickStats(list, map) {
  const out = {};
  for (const s of list || []) {
    const key = map[s.name];
    const value = num(s.displayValue ?? s.value);
    if (key && value !== null) out[key] = value;
  }
  return out;
}

export function leagueOf(event) {
  const id = /~l:(\d+)/.exec(event?.uid || "")?.[1];
  return LEAGUES[id] || null;
}

export function phaseOf(status) {
  const { state, name = "" } = status?.type || {};
  if (/POSTPONED|CANCELED|CANCELLED|ABANDONED|SUSPENDED|FORFEIT/.test(name)) return "off";
  if (/HALFTIME/.test(name)) return "break";
  return { pre: "pre", in: "live", post: "final" }[state] || "pre";
}

export function parseEvent(event) {
  const league = leagueOf(event);
  const comp = event?.competitions?.[0];
  const side = where => comp?.competitors?.find(c => c.homeAway === where);
  const [h, a] = [side("home"), side("away")];
  if (!league || !h || !a) return null;
  const status = event.status || comp.status || {};
  const phase = phaseOf(status);
  const team = c => ({
    id: String(c.team?.id ?? ""),
    name: c.team?.displayName || c.team?.name || "",
    score: phase === "pre" ? null : num(c.score),
    stats: phase === "pre" ? {} : pickStats(c.statistics, TEAM_STATS),
  });
  return {
    id: String(event.id),
    league,
    kickoff: Date.parse(event.date),
    timeConfirmed: comp.timeValid !== false,
    phase,
    reason: phase === "off" ? status.type?.name : null,
    clock: phase === "live" ? status.displayClock || "" : "",
    home: team(h),
    away: team(a),
    events: (comp.details || []).map(d => {
      const kind = d.redCard ? "red" : d.yellowCard ? "yellow" : d.scoringPlay && !d.shootout ? "goal" : null;
      return kind && {
        kind,
        side: String(d.team?.id) === String(h.team?.id) ? "home" : "away",
        minute: d.clock?.displayValue || "",
        player: d.athletesInvolved?.[0]?.displayName || "",
        own: !!d.ownGoal,
        penalty: !!d.penaltyKick,
      };
    }).filter(Boolean),
  };
}

export function parseSummary(data) {
  const comp = data?.header?.competitions?.[0];
  const homeId = String(comp?.competitors?.find(c => c.homeAway === "home")?.id ?? "");
  const where = (id, fallback) => (homeId ? (String(id) === homeId ? "home" : "away") : fallback);
  const out = {
    home: { stats: {}, formation: null, players: [] },
    away: { stats: {}, formation: null, players: [] },
    referee: (data?.gameInfo?.officials || [])[0]?.displayName || null,
    plays: (data?.commentary || []).map(c => ({
      minute: c.time?.displayValue || "", text: c.text || "", type: c.play?.type?.type || null,
    })),
  };
  for (const t of data?.boxscore?.teams || []) {
    out[where(t.team?.id, t.homeAway)].stats = pickStats(t.statistics, TEAM_STATS);
  }
  for (const r of data?.rosters || []) {
    const side = out[where(r.team?.id, r.homeAway)];
    side.formation = r.formation || null;
    side.players = (r.roster || []).map(p => ({
      id: String(p.athlete?.id ?? ""),
      name: p.athlete?.displayName || "",
      number: p.jersey || null,
      position: p.position?.abbreviation || null,
      starter: !!p.starter,
      played: !!p.starter || !!p.subbedIn,
      on: (!!p.starter || !!p.subbedIn) && !p.subbedOut,
      stats: pickStats(p.stats, PLAYER_STATS),
    }));
  }
  return out;
}

// Diferencias entre dos fotos del mismo partido, para avisar de goles y rojas.
export function diffMatch(prev, next) {
  if (!prev) return [];
  const out = [];
  for (const side of ["home", "away"]) {
    const d = (next[side].score ?? 0) - (prev[side].score ?? 0);
    if (d > 0) out.push({ kind: "goal", side });
    if (d < 0) out.push({ kind: "annulled", side });
    const reds = m => m.events.filter(e => e.kind === "red" && e.side === side).length;
    if (reds(next) > reds(prev)) out.push({ kind: "red", side });
  }
  if (prev.phase !== next.phase) out.push({ kind: "phase", from: prev.phase, to: next.phase });
  return out;
}

// La jornada de ESPN no cambia a medianoche española: de madrugada hay que pedir
// también el día anterior para no perder un partido que sigue en juego.
export function dayStamps(now = new Date()) {
  const stamp = d => `${d.getFullYear()}${String(d.getMonth() + 1).padStart(2, "0")}${String(d.getDate()).padStart(2, "0")}`;
  const days = [stamp(now)];
  if (now.getHours() < 6) days.push(stamp(new Date(now.getFullYear(), now.getMonth(), now.getDate() - 1)));
  return days;
}

export function nextDelay(matches, now = Date.now()) {
  if (matches.some(m => m.phase === "live" || m.phase === "break")) return POLL.live;
  // Un partido ya debería haber empezado, o empieza en menos de 15 min.
  if (matches.some(m => m.phase === "pre" && m.kickoff - now < 15 * 60_000)) return POLL.soon;
  return POLL.idle;
}

// ── Sondeo ──────────────────────────────────────────────────────────────────

async function getJSON(url, fetcher, ms = 8_000) {
  const ctrl = new AbortController();
  const timer = setTimeout(() => ctrl.abort(), ms);
  try {
    const res = await fetcher(url, { signal: ctrl.signal });
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    return await res.json();
  } finally {
    clearTimeout(timer);
  }
}

// Sondeo que no se solapa, se para con la pestaña oculta y espacia los reintentos.
function poller(task, { doc = globalThis.document } = {}) {
  let timer = null, running = false, stopped = true, fails = 0;
  const run = async () => {
    clearTimeout(timer);
    if (running || stopped || doc?.hidden) return;
    running = true;
    let delay;
    try {
      delay = await task();
      fails = 0;
    } catch {
      fails += 1;
      delay = Math.min(60_000, POLL.live * 2 ** (fails - 1));
    }
    running = false;
    if (!stopped) timer = setTimeout(run, delay);
  };
  const wake = () => { if (!doc?.hidden) run(); };
  return {
    start() { if (!stopped) return; stopped = false; doc?.addEventListener("visibilitychange", wake); run(); },
    stop() { stopped = true; clearTimeout(timer); doc?.removeEventListener("visibilitychange", wake); },
  };
}

export function createLive({ fetcher = (...a) => fetch(...a), doc, now = () => new Date() } = {}) {
  let state = { matches: [], receivedAt: null, error: null };
  const subs = new Set();
  const emit = changes => subs.forEach(fn => fn(state, changes));

  const loop = poller(async () => {
    try {
      const pages = await Promise.all(dayStamps(now()).map(d =>
        getJSON(`${BASE}/scoreboard?dates=${d}&limit=500`, fetcher)));
      if (pages.some(p => !Array.isArray(p.events))) throw new Error("respuesta sin partidos");
      const before = new Map(state.matches.map(m => [m.id, m]));
      const byId = new Map();
      for (const ev of pages.flatMap(p => p.events)) {
        const m = parseEvent(ev);
        if (m) byId.set(m.id, m);
      }
      const matches = [...byId.values()].sort((x, y) => x.kickoff - y.kickoff);
      const changes = matches.flatMap(m => diffMatch(before.get(m.id), m).map(c => ({ ...c, match: m })));
      state = { matches, receivedAt: +now(), error: null };
      emit(changes);
      return nextDelay(matches, +now());
    } catch (error) {
      state = { ...state, error }; // se conserva el último dato bueno, con su hora
      emit([]);
      throw error;
    }
  }, { doc });

  return {
    get state() { return state; },
    isFresh: () => state.receivedAt !== null && +now() - state.receivedAt < STALE_MS,
    subscribe(fn) {
      subs.add(fn);
      if (subs.size === 1) loop.start();
      if (state.receivedAt || state.error) fn(state, []);
      return () => { subs.delete(fn); if (!subs.size) loop.stop(); };
    },
  };
}

// Detalle de un partido: estadísticas de jugador, alineaciones y narración.
export function watchMatch(id, onData, { fetcher = (...a) => fetch(...a), doc, now = () => new Date() } = {}) {
  const loop = poller(async () => {
    const raw = await getJSON(`${BASE}/summary?event=${encodeURIComponent(id)}`, fetcher);
    const phase = phaseOf(raw?.header?.competitions?.[0]?.status);
    onData({ ...parseSummary(raw), phase, receivedAt: +now() });
    return phase === "live" || phase === "break" ? POLL.detail : phase === "pre" ? 60_000 : 300_000;
  }, { doc });
  loop.start();
  return loop.stop;
}
