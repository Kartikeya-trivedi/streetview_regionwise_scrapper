"""Geocoding utilities for getting region boundaries."""

import logging
from typing import Dict, Tuple, Optional
import requests

logger = logging.getLogger(__name__)

# Common country/region bounds (lat, lng)
REGION_BOUNDS = {
    "usa": {"min_lat": 24.396308, "max_lat": 49.384358, "min_lng": -125.0, "max_lng": -66.93457},
    "united states": {"min_lat": 24.396308, "max_lat": 49.384358, "min_lng": -125.0, "max_lng": -66.93457},
    "us": {"min_lat": 24.396308, "max_lat": 49.384358, "min_lng": -125.0, "max_lng": -66.93457},
    "uk": {"min_lat": 49.959999, "max_lat": 60.84, "min_lng": -8.18, "max_lng": 1.77},
    "united kingdom": {"min_lat": 49.959999, "max_lat": 60.84, "min_lng": -8.18, "max_lng": 1.77},
    "france": {"min_lat": 41.3253, "max_lat": 51.1242, "min_lng": -5.5591, "max_lng": 9.6625},
    "germany": {"min_lat": 47.2701, "max_lat": 55.0815, "min_lng": 5.8663, "max_lng": 15.0419},
    "spain": {"min_lat": 35.1736, "max_lat": 43.7913, "min_lng": -9.3014, "max_lng": 4.3278},
    "italy": {"min_lat": 36.6448, "max_lat": 47.0921, "min_lng": 6.6267, "max_lng": 18.7975},
    "japan": {"min_lat": 24.2129, "max_lat": 45.5148, "min_lng": 122.9336, "max_lng": 153.9867},
    "china": {"min_lat": 18.1597, "max_lat": 53.5608, "min_lng": 73.4997, "max_lng": 134.7728},
    "india": {"min_lat": 6.4627, "max_lat": 35.5087, "min_lng": 68.1766, "max_lng": 97.4025},
    "australia": {"min_lat": -43.6345, "max_lat": -10.6681, "min_lng": 113.3389, "max_lng": 153.5694},
    "canada": {"min_lat": 41.6751, "max_lat": 83.1106, "min_lng": -141.0019, "max_lng": -52.6363},
    "brazil": {"min_lat": -33.7511, "max_lat": 5.2718, "min_lng": -73.9851, "max_lng": -32.3929},
    "mexico": {"min_lat": 14.5388, "max_lat": 32.7167, "min_lng": -118.4539, "max_lng": -86.8119},
    "russia": {"min_lat": 41.1885, "max_lat": 81.8586, "min_lng": 19.6389, "max_lng": 169.05},
    "new york": {"min_lat": 40.4774, "max_lat": 40.9176, "min_lng": -74.2591, "max_lng": -73.7004},
    "los angeles": {"min_lat": 33.7037, "max_lat": 34.3373, "min_lng": -118.6682, "max_lng": -118.1553},
    "san francisco": {"min_lat": 37.6398, "max_lat": 37.9298, "min_lng": -122.5149, "max_lng": -122.2818},
    "london": {"min_lat": 51.2868, "max_lat": 51.6919, "min_lng": -0.5104, "max_lng": 0.3340},
    "tokyo": {"min_lat": 35.4232, "max_lat": 35.7961, "min_lng": 139.4636, "max_lng": 139.9344},
    "paris": {"min_lat": 48.8156, "max_lat": 48.9021, "min_lng": 2.2241, "max_lng": 2.4699},
}


def get_region_bounds(region: str) -> Optional[Dict[str, float]]:
    """
    Get bounding box for a region/country.
    
    Args:
        region: Region or country name (case-insensitive)
        
    Returns:
        Dictionary with min_lat, max_lat, min_lng, max_lng or None if not found
    """
    region_lower = region.lower().strip()
    
    # Check predefined regions
    if region_lower in REGION_BOUNDS:
        return REGION_BOUNDS[region_lower]
    
    # Try geocoding API to get bounds
    try:
        bounds = geocode_region(region)
        if bounds:
            return bounds
    except Exception as e:
        logger.warning(f"Geocoding failed for {region}: {e}")
    
    return None


def geocode_region(region: str) -> Optional[Dict[str, float]]:
    """
    Geocode a region using Nominatim (OpenStreetMap) API.
    
    Args:
        region: Region or country name
        
    Returns:
        Bounding box dictionary or None
    """
    try:
        url = "https://nominatim.openstreetmap.org/search"
        params = {
            "q": region,
            "format": "json",
            "limit": 1,
            "addressdetails": 1
        }
        headers = {
            "User-Agent": "StreetViewDownloader/1.0"
        }
        
        response = requests.get(url, params=params, headers=headers, timeout=10)
        if response.status_code == 200:
            data = response.json()
            if data and len(data) > 0:
                bbox = data[0].get("boundingbox")
                if bbox and len(bbox) == 4:
                    return {
                        "min_lat": float(bbox[0]),
                        "max_lat": float(bbox[1]),
                        "min_lng": float(bbox[2]),
                        "max_lng": float(bbox[3])
                    }
    except Exception as e:
        logger.error(f"Geocoding error: {e}")
    
    return None


def generate_grid_coordinates(
    bounds: Dict[str, float],
    grid_size: int = 20
) -> list[Tuple[float, float]]:
    """
    Generate grid-based coordinates within bounds for systematic search.
    
    Args:
        bounds: Dictionary with min_lat, max_lat, min_lng, max_lng
        grid_size: Number of grid points per dimension (total = grid_size^2)
        
    Returns:
        List of (lat, lng) tuples in grid pattern
    """
    coords = []
    lat_step = (bounds["max_lat"] - bounds["min_lat"]) / grid_size
    lng_step = (bounds["max_lng"] - bounds["min_lng"]) / grid_size
    
    for i in range(grid_size):
        for j in range(grid_size):
            lat = bounds["min_lat"] + (i * lat_step) + (lat_step / 2)
            lng = bounds["min_lng"] + (j * lng_step) + (lng_step / 2)
            coords.append((lat, lng))
    
    return coords


def get_major_cities_in_region(region: str) -> list[Tuple[float, float]]:
    """
    Get coordinates of major cities in a region for Street View search.
    
    Args:
        region: Region or country name
        
    Returns:
        List of (lat, lng) tuples for major cities
    """
    region_lower = region.lower().strip()
    
    # Major cities by region
    city_coords = {
        "usa": [
            (40.7128, -74.0060),   # New York
            (34.0522, -118.2437),   # Los Angeles
            (41.8781, -87.6298),    # Chicago
            (29.7604, -95.3698),    # Houston
            (33.4484, -112.0740),   # Phoenix
            (39.9526, -75.1652),    # Philadelphia
            (32.7767, -96.7970),    # Dallas
            (37.7749, -122.4194),   # San Francisco
            (25.7617, -80.1918),    # Miami
            (47.6062, -122.3321),   # Seattle
        ],
        "united states": [
            (40.7128, -74.0060), (34.0522, -118.2437), (41.8781, -87.6298),
            (29.7604, -95.3698), (33.4484, -112.0740), (39.9526, -75.1652),
            (32.7767, -96.7970), (37.7749, -122.4194), (25.7617, -80.1918),
            (47.6062, -122.3321),
        ],
        "uk": [
            (51.5074, -0.1278),     # London
            (53.4808, -2.2426),     # Manchester
            (52.4862, -1.8904),     # Birmingham
            (55.9533, -3.1883),     # Edinburgh
            (53.4084, -2.9916),     # Liverpool
        ],
        "united kingdom": [
            (51.5074, -0.1278), (53.4808, -2.2426), (52.4862, -1.8904),
            (55.9533, -3.1883), (53.4084, -2.9916),
        ],
        "france": [
            (48.8566, 2.3522),      # Paris
            (45.7640, 4.8357),      # Lyon
            (43.2965, 5.3698),      # Marseille
            (43.6047, 1.4442),      # Toulouse
            (50.6292, 3.0573),      # Lille
        ],
        "germany": [
            (52.5200, 13.4050),     # Berlin
            (48.1351, 11.5820),     # Munich
            (50.9375, 6.9603),      # Cologne
            (53.5511, 9.9937),      # Hamburg
            (51.2277, 6.7735),      # Düsseldorf
        ],
        "japan": [
            (35.6762, 139.6503),    # Tokyo
            (34.6937, 135.5023),    # Osaka
            (35.0116, 135.7681),    # Kyoto
            (35.1815, 136.9066),    # Nagoya
            (43.0642, 141.3469),    # Sapporo
        ],
    }
    
    if region_lower in city_coords:
        return city_coords[region_lower]
    
    # Default: return empty, will use grid search
    return []

