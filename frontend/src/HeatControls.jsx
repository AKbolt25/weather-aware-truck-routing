import { clock, LEVELS } from "./format.js";

const METRICS = [
  ["all", "All weather"],
  ["wind", "Wind"],
  ["rain", "Rain"],
  ["snow", "Snow"],
];

export default function HeatControls({ plan, route, heat, error, onRetry, hour, setHour, metric, setMetric }) {
  const now = plan.departure + hour * 3600;
  const tz = plan.routes[0].checkpoints[0].tz;
  const arrived = hour * 3600 >= route.seconds;
  return (
    <section className="dock" aria-label="Forecast heatmap">
      <div className="dock-top">
        <p>
          <strong>{clock(now, tz)}</strong>
          <span>
            {hour === 0 ? "At departure" : `${hour} h after departure`}
            {arrived && ", truck has arrived"}
          </span>
        </p>
        <div className="metrics" role="group" aria-label="Weather shown">
          {METRICS.map(([key, name]) => (
            <button key={key} type="button" aria-pressed={metric === key} onClick={() => setMetric(key)}>
              {name}
            </button>
          ))}
        </div>
      </div>
      <input
        type="range"
        min="0"
        max="48"
        step="1"
        value={hour}
        onChange={(e) => setHour(Number(e.target.value))}
        aria-label="Hours after departure"
        aria-valuetext={`${hour} hours after departure, ${clock(now, tz)}`}
      />
      <div className="ticks" aria-hidden="true">
        {[0, 12, 24, 36, 48].map((h) => (
          <span key={h}>{h} h</span>
        ))}
      </div>
      <div className="legend">
        {LEVELS.map((l) => (
          <span key={l.name}>
            <i style={{ background: l.color }} />
            {l.name}
          </span>
        ))}
        {error ? (
          <span role="alert">
            Heatmap didn’t load. {error}{" "}
            <button type="button" className="link" onClick={onRetry}>
              Try again
            </button>
          </span>
        ) : (
          !heat && <span role="status">Loading heatmap…</span>
        )}
      </div>
    </section>
  );
}
