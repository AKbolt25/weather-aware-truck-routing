# Weather-aware truck routing

A React + Django app that compares three truck routes and recommends the safest one, using
the forecast for the hour the truck reaches each point.

## Run it

You need Python 3.12 or newer. No API keys.

- **Windows:** double-click `start.bat`
- **Mac or Linux:** run `./start.sh`

Then open http://localhost:8000. The first start takes a minute to install packages.

**Demo mode** (`start.bat demo` or `./start.sh demo`) shows every risk level even on a calm
day. Try Denver to Chicago: the roads are real, the storms are made up.

### Developing

Django serves the built React app from `frontend/dist`. To work on the frontend with live
reload you also need Node 20.19 or newer:

```bash
cd frontend
npm install
npm run dev        # http://localhost:5173, with the backend running on port 8000
npm run build      # update what Django serves
```

Tests: `cd backend`, then `.venv/bin/python manage.py test`
(Windows: `.venv\Scripts\python manage.py test`)

## How it decides

**1. Routes.** Valhalla's truck profile gives the main route and its alternatives, using the
load plus 35,000 lb for the tractor and trailer. If there are fewer than three different
routes, the app asks for detours to either side. Trips over 750 miles are routed in legs,
because the public server limits truck trips to 1,500 km.

**2. Checkpoints.** The start, every 10, 25 or 50 miles, and the end. Each arrival time comes
from the router's own time for that stretch of road.

**3. Weather.** Open-Meteo's hourly forecast for the hour the truck is there. Sustained wind
is what counts; gusts are shown in the map popup.

**4. Risk.** The worst of wind, rain and snow:

| Condition | Low | Moderate | High | Severe | No travel |
| --- | --- | --- | --- | --- | --- |
| Wind (mph) | under 25 | 25-34 | 35-44 | 45-54 | 55 or more |
| Rain (in/hr) | under 0.10 | 0.10-0.25 | 0.25-0.50 | 0.50-1.00 | over 1.00 |
| Snow (in/hr) | under 0.5 | 0.5-1.0 | 1.0-2.0 | 2.0-3.0 | over 3.0 |

Load rules:

- 55 mph or more: no travel for any load
- 45-54 mph with a load over 30,000 lb: no travel
- 35-44 mph with a load over 40,000 lb: severe

**5. Recommendation.** Routes are compared in this order, moving on only when they tie:

1. Avoid no-travel weather
2. Fewest severe miles
3. Fewest high-risk miles
4. Lowest average risk, weighted by miles
5. Shortest travel time

If every route crosses no-travel weather, the app says not to leave yet. The app always says
which rule decided the pick. All of this is in `backend/planner/rules.py`.

## Choices worth knowing

- Values on a shared edge, such as 0.25 in/hr, take the higher level.
- Each checkpoint stands for the road halfway to its neighbours, so every mile counts once.
- Miles are compared as whole miles, and average risk to one decimal.
- A stretch with no forecast counts against a route. Missing data is not good weather.
- The 0-48 hour slider starts at departure, so it lines up with the trip.
- Departure time is local time at the origin.

## Limits

- Arrival times are driving time only, without rest breaks or live traffic.
- Truck routing uses weight, but not trailer height, length or hazmat.
- If the truck router is down, the app uses car routes with times raised 15% and says so.
- The free weather service allows 600 places a minute and 10,000 a day. Forecasts are cached
  for 30 minutes. Checking a coast-to-coast trip every 10 miles uses a coarser weather grid.

## Hosting it

One web process serves everything. From `backend`, after `pip install -r requirements.txt`:

```bash
python manage.py migrate
gunicorn config.wsgi --bind 0.0.0.0:8000 --timeout 120
```

Set `DJANGO_DEBUG=0`, `DJANGO_SECRET_KEY` (any long random text) and `DJANGO_ALLOWED_HOSTS`
(your domain). Also set `HTTP_USER_AGENT` to something with your contact address, which
OpenStreetMap's services ask for.

Other optional settings: `DEMO_DATA`, `OPEN_METEO_API_KEY` (paid key, no daily limit),
`VALHALLA_URL`, `OSRM_URL`.

## API

| Request | Returns |
| --- | --- |
| `GET /api/places/?q=denver` | Place suggestions |
| `POST /api/plan/` | Routes, checkpoints and the recommendation |
| `GET /api/plans/<id>/heatmap/` | 49 hours of risk for the corridor |

Map data (c) OpenStreetMap contributors. Weather by Open-Meteo (CC BY 4.0).
