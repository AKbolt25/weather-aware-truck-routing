import { clock, duration, LEVELS, levelOf } from "./format.js";

export function LevelTag({ level }) {
  const l = levelOf(level);
  return (
    <span className="tag" style={{ background: l.color, color: l.ink }}>
      {l.name}
    </span>
  );
}

/** One cell per checkpoint. All three strips share one mile scale. */
function RiskStrip({ route, longest, truckSeconds }) {
  const cps = route.checkpoints;
  const edges = cps.slice(1).map((c, i) => (c.mile + cps[i].mile) / 2);
  const widths = cps.map((_, i) => (edges[i] ?? route.miles) - (edges[i - 1] ?? 0));
  const progress = Math.min(1, truckSeconds / route.seconds);
  const counts = LEVELS.map((l, n) => [l.name, cps.filter((c) => c.level === n).length]);
  const summary = counts.filter(([, n]) => n).map(([name, n]) => `${n} ${name.toLowerCase()}`);
  return (
    <span
      className="strip"
      role="img"
      aria-label={`Checkpoints: ${summary.join(", ") || "no forecast"}`}
      style={{ width: `${(100 * route.miles) / longest}%` }}
    >
      {cps.map((c, i) => (
        <span key={i} style={{ flexGrow: widths[i], background: levelOf(c.level).color }} />
      ))}
      <i style={{ left: `${progress * 100}%` }} />
    </span>
  );
}

/** The riskiest miles of a route, in words. */
function exposure(route) {
  if (route.average === null) return "No forecast";
  const parts = [4, 3, 2]
    .filter((n) => route.level_miles[n] > 0)
    .map((n) => `${LEVELS[n].name} ${Math.max(1, Math.round(route.level_miles[n]))} mi`);
  return parts.join(", ") || "Nothing above moderate";
}

function Sign({ plan }) {
  const best = plan.routes.find((r) => r.id === plan.recommended);
  if (!best) {
    return (
      <section className="sign stop" aria-label="Recommendation">
        <h2>Don’t leave yet</h2>
        <p>{plan.reason}</p>
      </section>
    );
  }
  const end = best.checkpoints.at(-1);
  const severe = best.worst === 3;
  return (
    <section className={severe ? "sign caution" : "sign"} aria-label="Recommendation">
      <h2>
        {severe ? `Route ${best.id}, only with caution` : `Take route ${best.id}`}
        {best.name && <small>{best.name}</small>}
      </h2>
      <p className="arrive">
        {duration(best.seconds)}, arriving {clock(best.arrival, end.tz)}
      </p>
      <p>{plan.reason}</p>
    </section>
  );
}

function CheckpointTable({ route, focus, onFocus }) {
  return (
    <section className="checkpoints">
      <h2>Route {route.id} checkpoints</h2>
      <div className="scroll">
        <table>
          <thead>
            <tr>
              <th>Mile</th>
              <th>ETA</th>
              <th>Risk</th>
              <th>Wind mph</th>
              <th>Rain in/h</th>
              <th>Snow in/h</th>
            </tr>
          </thead>
          <tbody>
            {route.checkpoints.map((c, i) => (
              <tr key={i} className={focus === i ? "on" : undefined}>
                <td>
                  <button
                    type="button"
                    onClick={() => onFocus(i)}
                    aria-label={`Show mile ${Math.round(c.mile)} on the map`}
                  >
                    {Math.round(c.mile)}
                  </button>
                </td>
                <td>{clock(c.eta, c.tz)}</td>
                <td>
                  <LevelTag level={c.level} />
                </td>
                {c.weather ? (
                  <>
                    <td className={c.cause === "wind" ? "cause" : ""}>
                      {Math.round(c.weather.wind)}
                    </td>
                    <td className={c.cause === "rain" ? "cause" : ""}>
                      {c.weather.rain.toFixed(2)}
                    </td>
                    <td className={c.cause === "snow" ? "cause" : ""}>
                      {c.weather.snow.toFixed(2)}
                    </td>
                  </>
                ) : (
                  <td colSpan={3}>Beyond the forecast</td>
                )}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}

export default function Results({ plan, selected, onSelect, truckSeconds, focus, onFocus }) {
  const longest = Math.max(...plan.routes.map((r) => r.miles));
  const route = plan.routes.find((r) => r.id === selected);
  const notes = [...plan.notes, ...plan.load_notes];
  if (plan.routes.some((r) => r.seconds > 11 * 3600)) {
    notes.push("ETAs are driving time only. Add your rest stops: they shift every arrival after them.");
  }
  return (
    <div className="results">
      <Sign plan={plan} />
      <div className="routes" role="group" aria-label="Route options">
        {plan.routes.map((r) => (
          <button
            key={r.id}
            type="button"
            className="route"
            aria-pressed={r.id === selected}
            onClick={() => onSelect(r.id)}
          >
            <span className="route-head">
              <b>{r.id}</b>
              <span className="route-name">{r.name || `Route ${r.id}`}</span>
              <LevelTag level={r.worst} />
            </span>
            <RiskStrip route={r} longest={longest} truckSeconds={truckSeconds} />
            <span className="route-facts">
              <span>{duration(r.seconds)}</span>
              <span>{Math.round(r.miles)} mi</span>
              <span>{exposure(r)}</span>
              {r.average !== null && <span>Average risk {r.average.toFixed(1)} of 4</span>}
            </span>
          </button>
        ))}
      </div>
      {notes.length > 0 && (
        <ul className="notes">
          {notes.map((n) => (
            <li key={n}>{n}</li>
          ))}
        </ul>
      )}
      <CheckpointTable route={route} focus={focus} onFocus={onFocus} />
    </div>
  );
}
