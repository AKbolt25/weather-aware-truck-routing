import L from "leaflet";
import { Fragment, useEffect, useMemo } from "react";
import {
  CircleMarker,
  ImageOverlay,
  MapContainer,
  Marker,
  Polyline,
  Popup,
  TileLayer,
  useMap,
} from "react-leaflet";
import { clock, levelOf, positionAt, riskSegments } from "./format.js";
import { paintHeat } from "./heat.js";

const badge = (text, className) =>
  L.divIcon({ html: text, className: `badge ${className}`, iconSize: [26, 26] });
const truckIcon = L.divIcon({
  className: "truck",
  iconSize: [34, 34],
  html: `<svg viewBox="0 0 34 34" aria-hidden="true"><circle cx="17" cy="17" r="16"/><path d="M7 12h12v9H7zM20 15h4l3 3v3h-7z"/><circle class="w" cx="11" cy="22" r="2.2"/><circle class="w" cx="23" cy="22" r="2.2"/></svg>`,
});

function Fit({ plan }) {
  const map = useMap();
  useEffect(() => {
    if (plan) {
      map.fitBounds(L.latLngBounds(plan.routes.flatMap((r) => r.geometry)), { padding: [36, 36] });
    }
  }, [map, plan]);
  useEffect(() => {
    const watcher = new ResizeObserver(() => map.invalidateSize());
    watcher.observe(map.getContainer());
    return () => watcher.disconnect();
  }, [map]);
  return null;
}

function CheckpointPopup({ route, index, onClose }) {
  const c = route.checkpoints[index];
  const w = c.weather;
  return (
    <Popup position={[c.lat, c.lon]} eventHandlers={{ remove: onClose }}>
      <strong>
        Mile {Math.round(c.mile)}: {levelOf(c.level).name.toLowerCase()}
        {c.level !== null && " risk"}
      </strong>
      <br />
      {clock(c.eta, c.tz)}
      {w && (
        <>
          <br />
          Wind {Math.round(w.wind)} mph{w.gust !== null && `, gusts ${Math.round(w.gust)}`}
          {c.load_raised && (
            <>
              <br />
              Raised by this load’s weight
            </>
          )}
          <br />
          Rain {w.rain} in/h, snow {w.snow} in/h
          {w.temp !== null && (
            <>
              <br />
              {Math.round(w.temp)}°F
            </>
          )}
        </>
      )}
    </Popup>
  );
}

export default function MapView({ plan, selected, onSelect, heat, hour, metric, focus, onFocus }) {
  const route = plan?.routes.find((r) => r.id === selected);
  const image = useMemo(() => heat && paintHeat(heat, hour, metric), [heat, hour, metric]);
  const segments = useMemo(() => route && riskSegments(route), [route]);

  return (
    <MapContainer center={[39.5, -98.5]} zoom={5} className="map">
      <TileLayer
        className="tiles"
        attribution='&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors, weather by <a href="https://open-meteo.com/">Open-Meteo</a>'
        url="https://tile.openstreetmap.org/{z}/{x}/{y}.png"
        maxZoom={19}
      />
      <Fit plan={plan} />
      {image && <ImageOverlay url={image} bounds={heat.bounds} className="heat" />}
      {plan?.routes
        .filter((r) => r.id !== selected)
        .map((r) => (
          <Fragment key={`${plan.id}${r.id}`}>
            <Polyline positions={r.geometry} color="#fff" weight={7} interactive={false} />
            <Polyline
              positions={r.geometry}
              color="#5c6d78"
              weight={4}
              eventHandlers={{ click: () => onSelect(r.id) }}
            />
          </Fragment>
        ))}
      {route && (
        <Fragment key={`${plan.id}${route.id}`}>
          <Polyline positions={route.geometry} color="#14212b" weight={11} interactive={false} />
          {segments.map((s, i) => (
            <Polyline
              key={i}
              positions={s.line}
              color={levelOf(s.level).color}
              weight={6}
              lineCap="butt"
              interactive={false}
            />
          ))}
          {route.checkpoints.map((c, i) => (
            <CircleMarker
              key={i}
              center={[c.lat, c.lon]}
              radius={focus === i ? 9 : 6}
              color="#14212b"
              weight={2}
              fillColor={levelOf(c.level).color}
              fillOpacity={1}
              eventHandlers={{ click: () => onFocus(i) }}
            />
          ))}
          {focus !== null && (
            <CheckpointPopup key={focus} route={route} index={focus} onClose={() => onFocus(null, focus)} />
          )}
        </Fragment>
      )}
      {plan?.routes.map((r) => (
        <Marker
          key={r.id}
          position={positionAt(r, r.seconds * 0.4)}
          icon={badge(r.id, r.id === selected ? "on" : "")}
          title={`Route ${r.id}`}
          eventHandlers={{ click: () => onSelect(r.id) }}
        />
      ))}
      {route && (
        <Marker
          position={positionAt(route, hour * 3600)}
          icon={truckIcon}
          interactive={false}
          zIndexOffset={500}
        />
      )}
    </MapContainer>
  );
}
