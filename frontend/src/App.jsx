import { useCallback, useEffect, useRef, useState } from "react";
import { getConfig, getHeatmap, planTrip } from "./api.js";
import HeatControls from "./HeatControls.jsx";
import MapView from "./MapView.jsx";
import Results from "./Results.jsx";
import TripForm from "./TripForm.jsx";

export default function App() {
  const [demo, setDemo] = useState(false);
  const [plan, setPlan] = useState(null);
  const [selected, setSelected] = useState(null);
  const [focus, setFocus] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const [heat, setHeat] = useState(null);
  const [heatError, setHeatError] = useState(null);
  const [hour, setHour] = useState(0);
  const [metric, setMetric] = useState("all");
  const current = useRef(null);
  const main = useRef(null);

  useEffect(() => {
    getConfig().then((c) => setDemo(c.demo), () => {});
  }, []);

  function loadHeat(id) {
    setHeat(null);
    setHeatError(null);
    // Ignore an answer that arrives after the driver has planned another trip.
    getHeatmap(id).then(
      (h) => current.current === id && setHeat(h),
      (e) => current.current === id && setHeatError(e.message),
    );
  }

  async function submit(trip) {
    setBusy(true);
    setError(null);
    try {
      const next = await planTrip(trip);
      current.current = next.id;
      setPlan(next);
      setSelected(next.ranking[0]);
      setFocus(null);
      setHour(0);
      loadHeat(next.id);
      // On a phone the answer is below the form, so bring it into view.
      showMapOnPhone();
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  }

  function showMapOnPhone() {
    if (matchMedia("(max-width: 860px)").matches) main.current.scrollIntoView();
  }

  const select = useCallback((id) => {
    setSelected(id);
    setFocus(null);
  }, []);
  // Closing a popup must not clear a newer one that has just opened.
  const focusOn = useCallback((i, closing) => {
    setFocus((f) => (closing === undefined || f === closing ? i : f));
  }, []);

  return (
    <div className={`app ${plan ? "has-plan" : ""}`}>
      <aside>
        <header>
          <h1>Weather-aware truck routing</h1>
          {demo && <p className="demo">Demo mode: the storms are made up.</p>}
        </header>
        <TripForm busy={busy} onSubmit={submit} />
        {error && (
          <p className="error" role="alert">
            {error}
          </p>
        )}
        {plan && (
          <Results
            plan={plan}
            selected={selected}
            onSelect={select}
            truckSeconds={hour * 3600}
            focus={focus}
            onFocus={(i) => {
              focusOn(i);
              showMapOnPhone();
            }}
          />
        )}
      </aside>
      <main ref={main}>
        <MapView
          plan={plan}
          selected={selected}
          onSelect={select}
          heat={heat}
          hour={hour}
          metric={metric}
          focus={focus}
          onFocus={focusOn}
        />
        {plan && (
          <HeatControls
            plan={plan}
            route={plan.routes.find((r) => r.id === selected)}
            heat={heat}
            error={heatError}
            onRetry={() => loadHeat(plan.id)}
            hour={hour}
            setHour={setHour}
            metric={metric}
            setMetric={setMetric}
          />
        )}
      </main>
    </div>
  );
}
