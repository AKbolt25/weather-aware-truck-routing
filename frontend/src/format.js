export const LEVELS = [
  { name: "Low", color: "#79b791", ink: "#14212b" },
  { name: "Moderate", color: "#f2c230", ink: "#14212b" },
  { name: "High", color: "#ec7a1c", ink: "#14212b" },
  { name: "Severe", color: "#c4202e", ink: "#ffffff" },
  { name: "No travel", color: "#47124f", ink: "#ffffff" },
];
export const UNKNOWN = { name: "No forecast", color: "#a9b4bb", ink: "#14212b" };
export const levelOf = (n) => LEVELS[n] ?? UNKNOWN;

export function duration(seconds) {
  const m = Math.round(seconds / 60);
  return m < 60 ? `${m} min` : `${Math.floor(m / 60)} h ${m % 60} min`;
}

export const clock = (unix, tz) =>
  new Intl.DateTimeFormat("en-US", {
    timeZone: tz,
    weekday: "short",
    hour: "numeric",
    minute: "2-digit",
    timeZoneName: "short",
  }).format(unix * 1000);

/** Where along a route the truck is, `seconds` after leaving. */
export function positionAt(route, seconds) {
  const t = route.geometry_seconds;
  if (seconds >= t[t.length - 1]) return route.geometry[t.length - 1];
  const i = Math.max(1, t.findIndex((s) => s > seconds));
  const f = (seconds - t[i - 1]) / (t[i] - t[i - 1] || 1);
  const [a, b] = [route.geometry[i - 1], route.geometry[i]];
  return [a[0] + f * (b[0] - a[0]), a[1] + f * (b[1] - a[1])];
}

/** Line pieces, each coloured by the nearest checkpoint's risk. */
export function riskSegments(route) {
  const { checkpoints: cps, geometry, geometry_seconds: secs } = route;
  const start = cps[0].eta;
  const out = [];
  let at = 0;
  cps.forEach((cp, i) => {
    const until = i + 1 < cps.length ? (cp.eta + cps[i + 1].eta) / 2 - start : Infinity;
    const from = at;
    while (at < geometry.length - 1 && secs[at] < until) at++;
    if (at > from) out.push({ level: cp.level, line: geometry.slice(from, at + 1) });
  });
  return out;
}
