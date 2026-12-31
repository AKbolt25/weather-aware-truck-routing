async function call(path, options) {
  let res;
  try {
    res = await fetch(`/api/${path}`, options);
  } catch (e) {
    if (e.name === "AbortError") throw e;
    throw new Error("Can't reach the server. Check that the backend is running.");
  }
  const data = await res.json().catch(() => null);
  if (!res.ok || data === null) {
    throw new Error(data?.error ?? "The server couldn't answer. Check that the backend is running.");
  }
  return data;
}

export const getConfig = () => call("config/");
export const searchPlaces = (q, signal) => call(`places/?q=${encodeURIComponent(q)}`, { signal });
export const getHeatmap = (id) => call(`plans/${id}/heatmap/`);
export const planTrip = (body) =>
  call("plan/", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
