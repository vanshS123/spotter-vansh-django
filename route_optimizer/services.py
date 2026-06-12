import logging
import math
import urllib.parse
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Dict, List, Optional, Tuple

import requests
from django.conf import settings

from .fuel_data import load_fuel_data

logger = logging.getLogger(__name__)

MAX_RANGE_MILES: float = getattr(settings, "VEHICLE_MAX_RANGE_MILES", 500)
MPG: float = getattr(settings, "VEHICLE_MPG", 10)
RANGE_BUFFER: float = getattr(settings, "VEHICLE_RANGE_BUFFER", 0.80)
SEARCH_RADIUS_MILES: float = 50.0
ORS_BASE_URL = "https://api.openrouteservice.org"


def _haversine_miles(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    R = 3958.8
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2) ** 2
    return 2 * R * math.asin(math.sqrt(min(1.0, a)))


def _build_cum_distances(waypoints: List[Tuple[float, float]]) -> List[float]:
    cum = [0.0]
    for i in range(1, len(waypoints)):
        d = _haversine_miles(
            waypoints[i - 1][0], waypoints[i - 1][1],
            waypoints[i][0], waypoints[i][1],
        )
        cum.append(cum[-1] + d)
    return cum


def _get_ors_api_key() -> str:
    key = settings.ORS_API_KEY
    if not key or key == "your-openrouteservice-api-key-here":
        raise ValueError(
            "ORS_API_KEY is not configured. "
            "Get a free key at https://openrouteservice.org/dev/#/home and add it to your .env file."
        )
    return key


def _geocode_location(query: str) -> Tuple[float, float]:
    """Resolve a free-text US location to (longitude, latitude) via ORS Pelias."""
    api_key = _get_ors_api_key()
    try:
        resp = requests.get(
            f"{ORS_BASE_URL}/geocode/search",
            params={"api_key": api_key, "text": query, "boundary.country": "US", "size": 1},
            timeout=10,
        )
        resp.raise_for_status()
    except requests.exceptions.Timeout:
        raise ValueError(f"Geocoding timed out for '{query}'. Please try again.")
    except requests.exceptions.RequestException as exc:
        raise ValueError(f"Geocoding failed for '{query}': {exc}")

    features = resp.json().get("features", [])
    if not features:
        raise ValueError(
            f"Could not geocode location: '{query}'. "
            "Try a more specific address such as 'Chicago, IL'."
        )

    coords = features[0]["geometry"]["coordinates"]
    return float(coords[0]), float(coords[1])


def _get_route(origin_lonlat: Tuple[float, float], dest_lonlat: Tuple[float, float]) -> Dict[str, Any]:
    """Fetch the driving route between two (lon, lat) pairs from ORS."""
    api_key = _get_ors_api_key()
    payload = {
        "coordinates": [list(origin_lonlat), list(dest_lonlat)],
        "format": "geojson",
        "units": "mi",
        "geometry": True,
        "instructions": False,
    }
    try:
        resp = requests.post(
            f"{ORS_BASE_URL}/v2/directions/driving-car/geojson",
            json=payload,
            headers={
                "Authorization": api_key,
                "Content-Type": "application/json",
                "Accept": "application/json, */*",
            },
            timeout=20,
        )
    except requests.exceptions.Timeout:
        raise ValueError("Route calculation timed out. Please try again.")
    except requests.exceptions.RequestException as exc:
        raise ValueError(f"Route API error: {exc}")

    if resp.status_code == 400:
        raise ValueError(
            "Could not find a driving route between those locations. "
            "Ensure both are valid US addresses accessible by road."
        )
    if resp.status_code == 403:
        raise ValueError(
            "Invalid or missing ORS API key. "
            "Get a free key at https://openrouteservice.org/dev/#/home"
        )
    resp.raise_for_status()
    return resp.json()


def _find_cheapest_stop_near_waypoints(
    waypoints: List[Tuple[float, float]],
    start_idx: int,
    end_idx: int,
    fuel_df,
    excluded_ids: set,
) -> Optional[Dict]:
    """
    Return the cheapest truck stop within SEARCH_RADIUS_MILES of any waypoint
    in the window [start_idx, end_idx), using vectorised numpy distance.
    """
    import numpy as np

    window = waypoints[start_idx:end_idx]
    if not window:
        return None

    df = fuel_df[~fuel_df["truckstop_id"].isin(excluded_ids)]
    if df.empty:
        return None

    lats   = df["latitude"].to_numpy()
    lons   = df["longitude"].to_numpy()
    prices = df["retail_price"].to_numpy()

    best_row  = None
    best_price = float("inf")
    stride = max(1, len(window) // 30)

    for lat, lon in window[::stride]:
        lat_margin = SEARCH_RADIUS_MILES / 69.0
        lon_margin = SEARCH_RADIUS_MILES / (math.cos(math.radians(lat)) * 69.0 + 1e-9)

        mask = (
            (lats >= lat - lat_margin) & (lats <= lat + lat_margin) &
            (lons >= lon - lon_margin) & (lons <= lon + lon_margin)
        )
        if not mask.any():
            continue

        sub_lats   = lats[mask]
        sub_lons   = lons[mask]
        sub_prices = prices[mask]
        sub_idx    = np.where(mask)[0]

        R    = 3958.8
        phi1 = math.radians(lat)
        dphi    = np.radians(sub_lats - lat)
        dlambda = np.radians(sub_lons - lon)
        a = (np.sin(dphi / 2) ** 2
             + math.cos(phi1) * np.cos(np.radians(sub_lats)) * np.sin(dlambda / 2) ** 2)
        dist_mi = 2 * R * np.arcsin(np.sqrt(np.clip(a, 0, 1)))

        in_radius = dist_mi <= SEARCH_RADIUS_MILES
        if not in_radius.any():
            continue

        local_prices = sub_prices[in_radius]
        local_orig   = sub_idx[in_radius]
        best_local_i = np.argmin(local_prices)

        if local_prices[best_local_i] < best_price:
            best_price = local_prices[best_local_i]
            best_row   = df.iloc[local_orig[best_local_i]]

    return best_row.to_dict() if best_row is not None else None


def optimize_route(start: str, end: str) -> Dict[str, Any]:
    """
    Geocode start/end in parallel, fetch one route from ORS, then greedily
    place the cheapest fuel stops every ~400 miles using offline CSV data.
    """
    fuel_df = load_fuel_data()

    with ThreadPoolExecutor(max_workers=2) as pool:
        fut_origin = pool.submit(_geocode_location, start)
        fut_dest   = pool.submit(_geocode_location, end)
        origin_lon, origin_lat = fut_origin.result()
        dest_lon,   dest_lat   = fut_dest.result()

    route_data = _get_route((origin_lon, origin_lat), (dest_lon, dest_lat))

    features = route_data.get("features", [])
    if not features:
        raise ValueError("The routing service returned no route. Please check your locations.")

    feature  = features[0]
    geometry = feature["geometry"]
    summary  = feature["properties"].get("summary", {})

    total_distance_miles:   float = float(summary.get("distance", 0.0))
    total_duration_seconds: float = float(summary.get("duration", 0.0))

    raw_coords    = geometry["coordinates"]
    raw_waypoints = [(float(c[1]), float(c[0])) for c in raw_coords]

    if not raw_waypoints:
        raise ValueError("Route returned no waypoints.")

    MAX_INTERP_GAP = 8.0
    waypoints: List[Tuple[float, float]] = []
    for i, pt in enumerate(raw_waypoints):
        waypoints.append(pt)
        if i < len(raw_waypoints) - 1:
            nxt      = raw_waypoints[i + 1]
            seg_dist = _haversine_miles(pt[0], pt[1], nxt[0], nxt[1])
            if seg_dist > MAX_INTERP_GAP:
                n_interp = int(seg_dist / MAX_INTERP_GAP)
                for k in range(1, n_interp + 1):
                    t = k / (n_interp + 1)
                    waypoints.append((pt[0] + t * (nxt[0] - pt[0]), pt[1] + t * (nxt[1] - pt[1])))

    cum_dist        = _build_cum_distances(waypoints)
    total_route_miles = cum_dist[-1]
    refuel_trigger  = MAX_RANGE_MILES * (1 - RANGE_BUFFER)

    stops: List[Dict]  = []
    excluded_ids: set  = set()

    stops.append({
        "stop_number": 0,
        "type": "origin",
        "name": start,
        "address": None,
        "city": None,
        "state": None,
        "latitude": round(origin_lat, 6),
        "longitude": round(origin_lon, 6),
        "retail_price_per_gallon": None,
        "gallons_purchased": None,
        "cost_at_stop": None,
        "cumulative_distance_miles": 0.0,
    })

    tank_miles     = MAX_RANGE_MILES
    last_stop_dist = 0.0
    stop_number    = 1
    total_fuel_cost = 0.0
    CHECK_INTERVAL_MILES = 15.0

    wp_idx = 0
    while wp_idx < len(waypoints):
        dist_traveled  = cum_dist[wp_idx] - last_stop_dist
        remaining_range = tank_miles - dist_traveled
        dist_to_dest   = total_route_miles - cum_dist[wp_idx]

        needs_refuel = (
            dist_to_dest > 10.0 and
            (remaining_range <= refuel_trigger or remaining_range <= 0)
        )

        if needs_refuel:
            search_end    = wp_idx
            search_horizon = cum_dist[wp_idx] + (remaining_range * 0.85)
            while search_end < len(waypoints) - 1 and cum_dist[search_end] <= search_horizon:
                search_end += 1

            candidate = _find_cheapest_stop_near_waypoints(
                waypoints, wp_idx, max(wp_idx + 1, search_end), fuel_df, excluded_ids
            )

            if candidate:
                excluded_ids.add(candidate["truckstop_id"])

                gallons_to_fill = round(MAX_RANGE_MILES / MPG, 2)
                cost = round(float(candidate["retail_price"]) * gallons_to_fill, 2)
                total_fuel_cost += cost

                stops.append({
                    "stop_number": stop_number,
                    "type": "fuel_stop",
                    "name": str(candidate["name"]),
                    "address": str(candidate["address"]),
                    "city": str(candidate["city"]),
                    "state": str(candidate["state"]),
                    "latitude": round(float(candidate["latitude"]), 6),
                    "longitude": round(float(candidate["longitude"]), 6),
                    "retail_price_per_gallon": round(float(candidate["retail_price"]), 4),
                    "gallons_purchased": gallons_to_fill,
                    "cost_at_stop": cost,
                    "cumulative_distance_miles": round(cum_dist[wp_idx], 1),
                })

                tank_miles     = MAX_RANGE_MILES
                last_stop_dist = cum_dist[wp_idx]
                stop_number   += 1

                safe_advance = cum_dist[wp_idx] + CHECK_INTERVAL_MILES
                new_idx = wp_idx + 1
                while new_idx < len(waypoints) - 1 and cum_dist[new_idx] < safe_advance:
                    new_idx += 1
                wp_idx = new_idx
                continue

        next_checkpoint = cum_dist[wp_idx] + CHECK_INTERVAL_MILES
        lo, hi = wp_idx + 1, len(waypoints) - 1
        while lo < hi:
            mid = (lo + hi) // 2
            if cum_dist[mid] < next_checkpoint:
                lo = mid + 1
            else:
                hi = mid
        if lo == wp_idx:
            break
        wp_idx = lo

    stops.append({
        "stop_number": stop_number,
        "type": "destination",
        "name": end,
        "address": None,
        "city": None,
        "state": None,
        "latitude": round(dest_lat, 6),
        "longitude": round(dest_lon, 6),
        "retail_price_per_gallon": None,
        "gallons_purchased": None,
        "cost_at_stop": None,
        "cumulative_distance_miles": round(total_route_miles, 1),
    })

    total_gallons_used = round(total_route_miles / MPG, 2)
    total_fuel_cost    = round(total_fuel_cost, 2)
    map_url = f"/map/?start={urllib.parse.quote(start)}&end={urllib.parse.quote(end)}"

    return {
        "success": True,
        "route_summary": {
            "start":                    start,
            "end":                      end,
            "total_distance_miles":     round(total_route_miles, 1),
            "estimated_duration_hours": round(total_duration_seconds / 3600, 2),
            "total_fuel_stops":         stop_number - 1,
            "total_gallons_used":       total_gallons_used,
            "total_fuel_cost_usd":      total_fuel_cost,
            "vehicle_range_miles":      MAX_RANGE_MILES,
            "vehicle_mpg":              MPG,
        },
        "map_url":      map_url,
        "map_url_full": f"http://127.0.0.1:8000{map_url}",
        "fuel_stops":   stops,
        "route_geometry": geometry,
    }
