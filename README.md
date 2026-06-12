# Fuel Route Optimizer API

A Django REST API that accepts a start and end US location and returns the most cost-effective fuel stops along the route, the full route geometry for map rendering, and total fuel cost for the trip.

---

## Setup

### Prerequisites
- Python 3.9+
- A free [OpenRouteService API key](https://openrouteservice.org/dev/#/home)

### Install

```bash
git clone https://github.com/vanshS123/spotter-vansh-django.git
cd spotter-vansh-django
python -m venv venv
source venv/bin/activate
pip install -r requirements.txt
```

### Configure environment

```bash
cp .env.example .env
```

Edit `.env` and set your key:

```
ORS_API_KEY=your-openrouteservice-api-key-here
```

**Never commit `.env` — it is in `.gitignore`.**

### Run

```bash
python manage.py migrate
python manage.py runserver
```

---

## API

### `POST /api/route/optimize/`

**Request body:**
```json
{
    "start": "New York, NY",
    "end":   "Los Angeles, CA"
}
```

**Response:**
```json
{
    "success": true,
    "route_summary": {
        "start": "New York, NY",
        "end": "Los Angeles, CA",
        "total_distance_miles": 2797.3,
        "estimated_duration_hours": 40.32,
        "total_fuel_stops": 5,
        "total_gallons_used": 279.73,
        "total_fuel_cost_usd": 767.84,
        "vehicle_range_miles": 500,
        "vehicle_mpg": 10
    },
    "map_url": "/map/?start=New+York%2C+NY&end=Los+Angeles%2C+CA",
    "map_url_full": "http://127.0.0.1:8000/map/?start=New+York%2C+NY&end=Los+Angeles%2C+CA",
    "fuel_stops": [
        { "stop_number": 0, "type": "origin", ... },
        { "stop_number": 1, "type": "fuel_stop", "name": "...", "retail_price_per_gallon": 3.06, "gallons_purchased": 50.0, "cost_at_stop": 153.28 },
        ...
        { "stop_number": 6, "type": "destination", ... }
    ],
    "route_geometry": { "type": "LineString", "coordinates": [[...], ...] }
}
```

### `GET /api/health/`

Liveness check — confirms server is running and all 6,626 fuel stops are loaded.

### `GET /map/`

Interactive Leaflet map page. Accepts `?start=...&end=...` query params to auto-load a route.

---

## How it works

1. Both locations are geocoded in **parallel** via ORS Pelias (2 API calls)
2. The full driving route is fetched from ORS Directions (1 API call)
3. Fuel stop selection is entirely **offline** — no extra API calls
   - The OPIS CSV (6,626 US truck stops) is loaded once at startup into memory
   - A greedy algorithm walks the route, and every ~400 miles picks the **cheapest** stop within 50 miles of the route using vectorised numpy search
4. Total: **3 external API calls maximum** per request

---

## Vehicle assumptions

| Parameter | Value |
|-----------|-------|
| Max range | 500 miles |
| Fuel efficiency | 10 MPG |
| Tank size | 50 gallons |
| Refuel strategy | Fill to full at each stop |

---

## Free API used

**[OpenRouteService](https://openrouteservice.org)** — geocoding + routing  
Free tier: 2,000 requests/day, no credit card required.

---

## Stack

| | |
|--|--|
| Django | 5.2.6 LTS (Python 3.11) |
| Django REST Framework | 3.15.2 |
| Routing API | OpenRouteService (free tier) |
| Fuel data | OPIS CSV — 6,626 US truck stops |
| Map UI | Leaflet.js + Esri satellite tiles |

---

## Project structure

```
fuel_route_project/     Django project config
route_optimizer/
  ├── fuel_data.py      CSV loader + offline city coordinates (loads once, cached)
  ├── services.py       Core optimization algorithm
  ├── serializers.py    Request/response validation
  ├── views.py          API endpoints
  └── urls.py           URL routing
templates/
  └── route_map.html    Satellite Leaflet map UI
```
