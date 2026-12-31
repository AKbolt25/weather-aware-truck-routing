import { useEffect, useId, useRef, useState } from "react";
import { searchPlaces } from "./api.js";

function PlaceInput({ label, place, onChange, placeholder }) {
  const id = useId();
  const [options, setOptions] = useState([]);
  const [active, setActive] = useState(-1);
  const typed = useRef(false);

  useEffect(() => {
    if (!typed.current || place.label.trim().length < 2) {
      setOptions([]);
      return;
    }
    const abort = new AbortController();
    const timer = setTimeout(() => {
      // If suggestions fail the typed text still works: the server looks it up.
      searchPlaces(place.label, abort.signal)
        .then((found) => {
          setOptions(found);
          setActive(-1);
        })
        .catch(() => {});
    }, 250);
    return () => {
      clearTimeout(timer);
      abort.abort();
    };
  }, [place.label]);

  function choose(option) {
    typed.current = false;
    onChange(option);
    setOptions([]);
  }

  function onKeyDown(e) {
    if (!options.length) return;
    if (e.key === "ArrowDown" || e.key === "ArrowUp") {
      e.preventDefault();
      const step = e.key === "ArrowDown" ? 1 : -1;
      setActive((active + step + options.length) % options.length);
    } else if (e.key === "Enter" && active >= 0) {
      e.preventDefault();
      choose(options[active]);
    } else if (e.key === "Escape") setOptions([]);
  }

  return (
    <div className="field place">
      <label htmlFor={id}>{label}</label>
      <input
        id={id}
        required
        maxLength={200}
        autoComplete="off"
        placeholder={placeholder}
        value={place.label}
        role="combobox"
        aria-expanded={options.length > 0}
        aria-controls={`${id}-list`}
        aria-activedescendant={active >= 0 ? `${id}-${active}` : undefined}
        onChange={(e) => {
          typed.current = true;
          onChange({ label: e.target.value });
        }}
        onKeyDown={onKeyDown}
        onBlur={() => setOptions([])}
      />
      <ul id={`${id}-list`} role="listbox" aria-label={`${label} suggestions`} hidden={!options.length}>
        {options.map((o, i) => (
          <li
            key={`${o.lat},${o.lon}`}
            id={`${id}-${i}`}
            role="option"
            aria-selected={i === active}
            onMouseDown={(e) => {
              e.preventDefault();
              choose(o);
            }}
          >
            {o.label}
          </li>
        ))}
      </ul>
    </div>
  );
}

function inTwoHours() {
  const d = new Date(Date.now() + 2 * 3600e3);
  d.setMinutes(0);
  return new Date(d - d.getTimezoneOffset() * 60e3).toISOString().slice(0, 16);
}

export default function TripForm({ busy, onSubmit }) {
  const [origin, setOrigin] = useState({ label: "" });
  const [destination, setDestination] = useState({ label: "" });
  const [departure, setDeparture] = useState(inTwoHours);
  const [load, setLoad] = useState("35000");
  const [every, setEvery] = useState(25);

  return (
    <form
      className="trip"
      onSubmit={(e) => {
        e.preventDefault();
        onSubmit({ origin, destination, departure, load_lb: Number(load), every });
      }}
    >
      <PlaceInput label="Origin" place={origin} onChange={setOrigin} placeholder="City or address" />
      <PlaceInput
        label="Destination"
        place={destination}
        onChange={setDestination}
        placeholder="City or address"
      />
      <div className="pair">
        <div className="field">
          <label htmlFor="departure">Departure, origin’s local time</label>
          <input
            id="departure"
            type="datetime-local"
            required
            value={departure}
            onChange={(e) => setDeparture(e.target.value.slice(0, 16))}
          />
        </div>
        <div className="field">
          <label htmlFor="load">Load weight (lb)</label>
          <input
            id="load"
            type="number"
            required
            min="0"
            max="80000"
            step="1"
            value={load}
            onChange={(e) => setLoad(e.target.value)}
          />
        </div>
      </div>
      <fieldset className="every">
        <legend>Check weather every</legend>
        {[10, 25, 50].map((n) => (
          <label key={n}>
            <input type="radio" name="every" checked={every === n} onChange={() => setEvery(n)} />
            <span>{n} mi</span>
          </label>
        ))}
      </fieldset>
      <button className="primary" disabled={busy}>
        {busy ? "Checking routes and weather…" : "Compare routes"}
      </button>
    </form>
  );
}
