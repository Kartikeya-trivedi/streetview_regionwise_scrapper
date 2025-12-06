#!/usr/bin/env python3
"""
Find GPS coordinates with Google Street View coverage.

This script:
1. Converts a region name to bounding box using Geocoding API
2. Generates a grid of coordinates within the bounding box
3. Checks each coordinate with Street View Metadata API
4. Saves only valid Street View locations (status=OK) to CSV

Why metadata probing is necessary:
- Street View coverage is sparse and irregular
- Random coordinates have low success rate
- Metadata API is the only reliable way to verify coverage
- Browser tests may work because they use different endpoints/keys

Why REQUEST_DENIED happens:
- API key not authorized for Street View Static API
- API restrictions blocking the service
- Billing not enabled
- Wrong API key or key expired
"""

import argparse
import csv
import json
import os
import sys
import time
from pathlib import Path
from typing import Dict, List, Optional, Tuple
from urllib.parse import urlencode

import requests
from dotenv import load_dotenv

# Load environment variables
load_dotenv(override=True)

# API endpoints
GEOCODING_API = "https://maps.googleapis.com/maps/api/geocode/json"
STREETVIEW_METADATA_API = "https://maps.googleapis.com/maps/api/streetview/metadata"

# Rate limiting
DEFAULT_RATE_LIMIT = 1.0  # requests per second
MAX_RETRIES = 5


def get_api_key() -> str:
    """Get API key from environment or exit with error."""
    api_key = os.getenv("GOOGLE_API_KEY")
    if not api_key:
        print("ERROR: GOOGLE_API_KEY not found in environment variables or .env file")
        print("\nTo fix this:")
        print("1. Create a .env file in the script directory")
        print("2. Add: GOOGLE_API_KEY=your_api_key_here")
        print("3. Or set environment variable: export GOOGLE_API_KEY=your_key")
        sys.exit(1)
    
    # Strip any accidental prefixes
    if api_key.startswith("GOOGLE_API_KEY="):
        api_key = api_key.replace("GOOGLE_API_KEY=", "", 1)
    api_key = api_key.strip()
    
    return api_key


def geocode_region(region: str, api_key: str) -> Optional[Dict[str, float]]:
    """
    Convert region name to bounding box using Geocoding API.
    
    Args:
        region: Region or country name
        api_key: Google Maps API key
        
    Returns:
        Dictionary with bounds: {northeast: {lat, lng}, southwest: {lat, lng}}
        or None if geocoding fails
    """
    params = {
        "address": region,
        "key": api_key
    }
    
    try:
        response = requests.get(GEOCODING_API, params=params, timeout=10)
        if response.status_code != 200:
            print(f"ERROR: Geocoding API returned status {response.status_code}")
            return None
        
        data = response.json()
        
        if data.get("status") != "OK":
            print(f"ERROR: Geocoding failed with status: {data.get('status')}")
            if data.get("status") == "REQUEST_DENIED":
                print("\nREQUEST_DENIED in Geocoding API means:")
                print("1. API key is invalid or expired")
                print("2. Geocoding API is not enabled for this key")
                print("3. API key has restrictions blocking Geocoding API")
                print("4. Billing is not enabled on the Google Cloud project")
                print("\nTo fix:")
                print("- Go to https://console.cloud.google.com/apis/library")
                print("- Enable 'Geocoding API'")
                print("- Check API key restrictions at https://console.cloud.google.com/apis/credentials")
            return None
        
        results = data.get("results", [])
        if not results:
            print(f"ERROR: No results found for region: {region}")
            return None
        
        # Get viewport bounds (preferred) or bounds
        geometry = results[0].get("geometry", {})
        viewport = geometry.get("viewport", {})
        
        if viewport:
            northeast = viewport.get("northeast", {})
            southwest = viewport.get("southwest", {})
        else:
            # Fallback to bounds
            bounds = geometry.get("bounds", {})
            if not bounds:
                print("ERROR: No bounds found in geocoding result")
                return None
            northeast = bounds.get("northeast", {})
            southwest = bounds.get("southwest", {})
        
        return {
            "northeast": {
                "lat": float(northeast.get("lat", 0)),
                "lng": float(northeast.get("lng", 0))
            },
            "southwest": {
                "lat": float(southwest.get("lat", 0)),
                "lng": float(southwest.get("lng", 0))
            }
        }
        
    except requests.exceptions.RequestException as e:
        print(f"ERROR: Geocoding request failed: {e}")
        return None
    except Exception as e:
        print(f"ERROR: Geocoding parsing failed: {e}")
        return None


def get_road_coordinates_fast(
    bounds: Dict,
    api_key: str,
    target_count: int = 1000
) -> List[Tuple[float, float]]:
    """
    Fast approach: Use Places API to find roads/addresses, then check those.
    Much faster than grid search since Street View only exists on roads.
    
    Args:
        bounds: Dictionary with northeast and southwest lat/lng
        api_key: Google Maps API key
        target_count: Target number of coordinates to check
        
    Returns:
        List of (lat, lng) tuples from roads/addresses
    """
    from concurrent.futures import ThreadPoolExecutor, as_completed
    
    ne = bounds["northeast"]
    sw = bounds["southwest"]
    
    # Calculate center and radius
    center_lat = (ne["lat"] + sw["lat"]) / 2
    center_lng = (ne["lng"] + sw["lng"]) / 2
    
    # Use Places API to find roads/addresses
    # Strategy: Search for common road types and addresses
    coords = []
    
    # Method 1: Use reverse geocoding on a sparse grid to find addresses
    print("Finding roads and addresses using reverse geocoding...")
    
    # Sparse grid to find addresses (much fewer points than full grid)
    spacing = 0.05  # 5.5km spacing - just to find address clusters
    min_lat = sw["lat"]
    max_lat = ne["lat"]
    min_lng = sw["lng"]
    max_lng = ne["lng"]
    
    if min_lat > max_lat:
        min_lat, max_lat = max_lat, min_lat
    if min_lng > max_lng:
        min_lng, max_lng = max_lng, min_lng
    
    # Generate sparse grid for reverse geocoding
    # For small regions, use smaller spacing
    area = (max_lat - min_lat) * (max_lng - min_lng)
    if area < 0.01:  # Very small region (< 1 square degree)
        spacing = 0.01  # Use 1km spacing for small regions
    elif area < 0.1:  # Small region
        spacing = 0.02  # Use 2km spacing
    else:
        spacing = 0.05  # Use 5.5km spacing for large regions
    
    sparse_coords = []
    lat = min_lat
    max_sparse = max(10, target_count // 10)  # At least 10 points
    while lat <= max_lat and len(sparse_coords) < max_sparse:
        lng = min_lng
        while lng <= max_lng and len(sparse_coords) < max_sparse:
            sparse_coords.append((lat, lng))
            lng += spacing
        lat += spacing
    
    # Reverse geocode to find actual addresses (roads)
    def reverse_geocode(lat, lng):
        """Reverse geocode a coordinate to get address."""
        params = {
            "latlng": f"{lat},{lng}",
            "key": api_key,
            "result_type": "street_address|route"  # Only roads/addresses
        }
        try:
            response = requests.get(GEOCODING_API, params=params, timeout=5)
            if response.status_code == 200:
                data = response.json()
                if data.get("status") == "OK" and data.get("results"):
                    # Return the coordinate (it's on a road)
                    return (lat, lng)
        except:
            pass
        return None
    
    # Parallel reverse geocoding
    print(f"Checking {len(sparse_coords)} points for roads...")
    with ThreadPoolExecutor(max_workers=10) as executor:
        futures = {executor.submit(reverse_geocode, lat, lng): (lat, lng) 
                  for lat, lng in sparse_coords}
        
        for future in as_completed(futures):
            result = future.result()
            if result:
                coords.append(result)
                if len(coords) % 10 == 0:
                    print(f"  Found {len(coords)} road coordinates...")
    
    # Method 2: If we need more, use Places API to find specific locations
    if len(coords) < target_count:
        print(f"Finding more locations using Places API...")
        # Search for common place types that are on roads
        place_types = ["gas_station", "restaurant", "store", "bank", "pharmacy"]
        
        for place_type in place_types:
            if len(coords) >= target_count:
                break
                
            # Places API search
            places_url = "https://maps.googleapis.com/maps/api/place/nearbysearch/json"
            params = {
                "location": f"{center_lat},{center_lng}",
                "radius": 50000,  # 50km radius
                "type": place_type,
                "key": api_key
            }
            
            try:
                response = requests.get(places_url, params=params, timeout=10)
                if response.status_code == 200:
                    data = response.json()
                    if data.get("status") == "OK":
                        for place in data.get("results", [])[:20]:  # Limit to 20 per type
                            location = place.get("geometry", {}).get("location", {})
                            if location:
                                coords.append((location.get("lat"), location.get("lng")))
                                if len(coords) >= target_count:
                                    break
            except:
                pass
    
    print(f"Found {len(coords)} road/address coordinates to check")
    return coords[:target_count]  # Limit to target count


def generate_grid(
    bounds: Dict,
    spacing: float = 0.01
) -> List[Tuple[float, float]]:
    """
    Generate grid of coordinates within bounding box.
    (Kept for fallback, but use get_road_coordinates_fast instead)
    """
    ne = bounds["northeast"]
    sw = bounds["southwest"]
    
    min_lat = sw["lat"]
    max_lat = ne["lat"]
    min_lng = sw["lng"]
    max_lng = ne["lng"]
    
    if min_lat > max_lat:
        min_lat, max_lat = max_lat, min_lat
    if min_lng > max_lng:
        min_lng, max_lng = max_lng, min_lng
    
    coords = []
    lat = min_lat
    while lat <= max_lat:
        lng = min_lng
        while lng <= max_lng:
            coords.append((lat, lng))
            lng += spacing
        lat += spacing
    
    return coords


def check_streetview_metadata(
    lat: float,
    lng: float,
    api_key: str,
    rate_limiter: Optional[float] = None,
    last_request_time: Optional[float] = None
) -> Tuple[Optional[Dict], Optional[float]]:
    """
    Check if a coordinate has Street View coverage.
    
    Args:
        lat: Latitude
        lng: Longitude
        api_key: Google Maps API key
        rate_limiter: Minimum seconds between requests
        last_request_time: Timestamp of last request
        
    Returns:
        Tuple of (metadata_dict or None, new_last_request_time)
    """
    # Rate limiting
    if rate_limiter and last_request_time:
        elapsed = time.time() - last_request_time
        if elapsed < rate_limiter:
            time.sleep(rate_limiter - elapsed)
    
    params = {
        "location": f"{lat},{lng}",
        "key": api_key
    }
    
    try:
        response = requests.get(
            STREETVIEW_METADATA_API,
            params=params,
            timeout=10
        )
        
        new_time = time.time()
        
        if response.status_code != 200:
            return ({"error": f"HTTP {response.status_code}"}, new_time)
        
        data = response.json()
        status = data.get("status", "UNKNOWN")
        
        if status == "OK":
            return (data, new_time)
        elif status in ["ZERO_RESULTS", "NOT_FOUND"]:
            return (None, new_time)  # No coverage, skip
        elif status == "REQUEST_DENIED":
            error_msg = data.get("error_message", "Unknown error")
            print(f"\n{'='*80}")
            print("REQUEST_DENIED ERROR")
            print("="*80)
            print(f"Error message: {error_msg}")
            print("\nWhy REQUEST_DENIED happens:")
            print("1. Street View Static API is not enabled for your API key")
            print("2. API key has restrictions that block Street View Static API")
            print("3. Billing is not enabled on your Google Cloud project")
            print("4. API key is invalid, expired, or revoked")
            print("\nWhy browser tests may work but Python fails:")
            print("- Browser may use different API endpoints or keys")
            print("- Browser may have cached/embedded keys")
            print("- Different rate limiting or restrictions apply")
            print("\nTo fix:")
            print("1. Go to https://console.cloud.google.com/apis/library")
            print("2. Search for 'Street View Static API' and click 'Enable'")
            print("3. Go to https://console.cloud.google.com/apis/credentials")
            print("4. Click your API key and check:")
            print("   - API restrictions: Ensure 'Street View Static API' is allowed")
            print("   - Or set to 'Don't restrict key' (for testing)")
            print("5. Ensure billing is enabled: https://console.cloud.google.com/billing")
            print("="*80)
            sys.exit(1)
        else:
            return ({"error": f"Status: {status}"}, new_time)
            
    except requests.exceptions.RequestException as e:
        return ({"error": str(e)}, time.time())
    except Exception as e:
        return ({"error": f"Parse error: {e}"}, time.time())


def download_streetview_image(
    pano_id: str,
    lat: float,
    lng: float,
    api_key: str,
    output_dir: Path,
    index: int,
    heading: int = 0,
    size: str = "640x640"
) -> Optional[Dict]:
    """
    Download a Street View image.
    
    Args:
        pano_id: Panorama ID
        lat: Latitude
        lng: Longitude
        api_key: Google Maps API key
        output_dir: Output directory
        index: Image index
        heading: Camera heading (0-360)
        size: Image size
        
    Returns:
        Metadata dict or None if failed
    """
    params = {
        "size": size,
        "pano": pano_id,
        "heading": str(heading),
        "key": api_key
    }
    
    try:
        url = f"https://maps.googleapis.com/maps/api/streetview?{urlencode(params)}"
        response = requests.get(url, timeout=30, stream=True)
        
        if response.status_code == 200:
            # Save image
            filename = f"{index}_{lat:.4f}_{lng:.4f}_{heading}.jpg"
            filepath = output_dir / filename
            filepath.write_bytes(response.content)
            return {
                "filename": filename,
                "bytes": len(response.content),
                "status": "success"
            }
        else:
            return {"status": "error", "http_status": response.status_code}
    except Exception as e:
        return {"status": "error", "error": str(e)}


def save_results(
    results: List[Dict],
    output_file: str
) -> None:
    """
    Save valid Street View locations to CSV.
    
    Args:
        results: List of result dictionaries
        output_file: Output CSV file path
    """
    if not results:
        print("No valid Street View locations found to save.")
        return
    
    fieldnames = ["lat", "lng", "pano_id", "date", "status", "raw_metadata"]
    
    with open(output_file, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(results)
    
    print(f"\nSaved {len(results)} valid Street View locations to: {output_file}")


def main():
    """Main function."""
    parser = argparse.ArgumentParser(
        description="Find GPS coordinates with Google Street View coverage",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  # Find Street View locations in Russia
  python find_streetview_locations.py --region "Russia" --output russia_streetview.csv

  # Use custom grid spacing (smaller = more points, slower)
  python find_streetview_locations.py --region "New York" --spacing 0.005 --output nyc.csv

  # Manual bounding box
  python find_streetview_locations.py --min-lat 40.7 --max-lat 40.8 --min-lng -74.0 --max-lng -73.9 --output custom.csv

Notes:
  - Grid spacing: 0.01 degrees ≈ 1.1km, 0.005 ≈ 550m, 0.001 ≈ 110m
  - Smaller spacing = more API calls = higher quota usage
  - Rate limit: 1 request/second by default (adjust with --rate-limit)
        """
    )
    
    # Region input
    region_group = parser.add_mutually_exclusive_group(required=True)
    region_group.add_argument(
        "--region",
        help="Region or country name (e.g., 'Russia', 'New York', 'London')"
    )
    region_group.add_argument(
        "--bounds",
        action="store_true",
        help="Use manual bounding box (requires --min-lat, --max-lat, etc.)"
    )
    
    # Manual bounds
    parser.add_argument(
        "--min-lat",
        type=float,
        help="Minimum latitude (for manual bounds)"
    )
    parser.add_argument(
        "--max-lat",
        type=float,
        help="Maximum latitude (for manual bounds)"
    )
    parser.add_argument(
        "--min-lng",
        type=float,
        help="Minimum longitude (for manual bounds)"
    )
    parser.add_argument(
        "--max-lng",
        type=float,
        help="Maximum longitude (for manual bounds)"
    )
    
    # Grid parameters
    parser.add_argument(
        "--spacing",
        type=float,
        default=0.01,
        help="Grid spacing in degrees (default: 0.01 ≈ 1.1km)"
    )
    
    # Output
    parser.add_argument(
        "--output",
        default="streetview_locations.csv",
        help="Output CSV file (default: streetview_locations.csv)"
    )
    
    parser.add_argument(
        "--download-images",
        action="store_true",
        help="Also download Street View images (saves to --images-dir)"
    )
    
    parser.add_argument(
        "--images-dir",
        default="streetview_images",
        help="Directory to save downloaded images (default: streetview_images)"
    )
    
    # Rate limiting
    parser.add_argument(
        "--rate-limit",
        type=float,
        default=DEFAULT_RATE_LIMIT,
        help=f"Requests per second (default: {DEFAULT_RATE_LIMIT})"
    )
    
    # Progress
    parser.add_argument(
        "--progress-interval",
        type=int,
        default=100,
        help="Print progress every N calls (default: 100)"
    )
    
    args = parser.parse_args()
    
    # Get API key
    api_key = get_api_key()
    
    # Get bounding box
    if args.region:
        print(f"Geocoding region: {args.region}")
        bounds = geocode_region(args.region, api_key)
        if not bounds:
            sys.exit(1)
        
        ne = bounds["northeast"]
        sw = bounds["southwest"]
        print(f"Bounding box:")
        print(f"  Northeast: {ne['lat']:.4f}, {ne['lng']:.4f}")
        print(f"  Southwest: {sw['lat']:.4f}, {sw['lng']:.4f}")
    else:
        # Manual bounds
        if not all([args.min_lat, args.max_lat, args.min_lng, args.max_lng]):
            print("ERROR: Manual bounds require --min-lat, --max-lat, --min-lng, --max-lng")
            sys.exit(1)
        
        bounds = {
            "northeast": {"lat": args.max_lat, "lng": args.max_lng},
            "southwest": {"lat": args.min_lat, "lng": args.min_lng}
        }
        print(f"Using manual bounding box:")
        print(f"  Northeast: {bounds['northeast']['lat']:.4f}, {bounds['northeast']['lng']:.4f}")
        print(f"  Southwest: {bounds['southwest']['lat']:.4f}, {bounds['southwest']['lng']:.4f}")
    
    # Generate coordinates using fast method (roads/addresses)
    print(f"\nUsing fast method: Finding roads and addresses (much faster than grid search)...")
    area = (bounds["northeast"]["lat"] - bounds["southwest"]["lat"]) * \
           (bounds["northeast"]["lng"] - bounds["southwest"]["lng"])
    
    # Calculate target count based on area
    if area < 0.01:  # Very small region (like Monaco)
        target_count = 100  # Small target for small regions
        print("Small region detected, using grid search fallback for better coverage...")
        coords = generate_grid(bounds, args.spacing)
        print(f"Generated {len(coords)} grid points")
    else:
        target_count = int(area * 100)
        target_count = min(target_count, 5000)  # Cap at 5000 for speed
        
        try:
            coords = get_road_coordinates_fast(bounds, api_key, target_count)
            print(f"Found {len(coords)} road/address coordinates to check")
            
            # If fast method found very few points, fall back to grid
            if len(coords) < 10:
                print("Fast method found few points, falling back to grid search for better coverage...")
                coords = generate_grid(bounds, args.spacing)
                print(f"Generated {len(coords)} grid points")
        except Exception as e:
            print(f"Fast method failed ({e}), falling back to grid search...")
            coords = generate_grid(bounds, args.spacing)
            print(f"Generated {len(coords)} grid points")
    
    if len(coords) == 0:
        print("ERROR: No coordinates generated. Region may be invalid or too small.")
        sys.exit(1)
    
    # Estimate API calls and cost
    print(f"\nThis will make approximately {len(coords)} API calls")
    print(f"Rate limit: {args.rate_limit} requests/second")
    estimated_time = len(coords) / args.rate_limit
    print(f"Estimated time: {estimated_time/60:.1f} minutes")
    
    # Check each coordinate with parallel processing for speed
    print(f"\nChecking Street View coverage (parallel processing)...")
    print("="*80)
    
    results = []
    rate_limiter = 1.0 / args.rate_limit if args.rate_limit > 0 else 0
    last_request_time = None
    
    # Parallel processing for faster checking
    from concurrent.futures import ThreadPoolExecutor, as_completed
    
    def check_with_metadata(coord):
        """Check coordinate and return result."""
        lat, lng = coord
        metadata, _ = check_streetview_metadata(lat, lng, api_key, rate_limiter, None)
        if metadata and metadata.get("status") == "OK":
            location = metadata.get("location", {})
            return {
                "lat": location.get("lat", lat),
                "lng": location.get("lng", lng),
                "pano_id": metadata.get("pano_id", ""),
                "date": metadata.get("date", ""),
                "status": "OK",
                "raw_metadata": json.dumps(metadata)
            }
        return None
    
    # Use parallel processing (limited by rate limit)
    max_workers = min(10, int(args.rate_limit * 2)) if args.rate_limit > 0 else 10
    
    with ThreadPoolExecutor(max_workers=max_workers) as executor:
        futures = {executor.submit(check_with_metadata, coord): coord for coord in coords}
        
        checked = 0
        for future in as_completed(futures):
            checked += 1
            result = future.result()
            if result:
                results.append(result)
                print(f"✓ Found {len(results)}: {result['lat']:.4f}, {result['lng']:.4f} (pano: {result['pano_id'][:20]}...)")
            
            # Progress update
            if checked % args.progress_interval == 0:
                print(f"Progress: {checked}/{len(coords)} checked, {len(results)} valid locations found")
    
    # Save results
    print("\n" + "="*80)
    if len(coords) > 0:
        print(f"Search complete: {len(results)} valid Street View locations found out of {len(coords)} checked")
        print(f"Success rate: {len(results)/len(coords)*100:.2f}%")
    else:
        print(f"Search complete: {len(results)} valid Street View locations found")
        print("No coordinates were checked (region may be too small or fast method found no roads)")
    
    save_results(results, args.output)
    
    # Download images if requested
    if args.download_images and results:
        print("\n" + "="*80)
        print("Downloading Street View images...")
        print("="*80)
        
        output_dir = Path(args.images_dir)
        output_dir.mkdir(parents=True, exist_ok=True)
        
        downloaded = 0
        failed = 0
        
        for i, result in enumerate(results, 1):
            pano_id = result.get("pano_id")
            lat = result.get("lat")
            lng = result.get("lng")
            
            if not pano_id:
                print(f"  Skipping {i}/{len(results)}: No pano_id")
                failed += 1
                continue
            
            # Rate limiting
            if rate_limiter and last_request_time:
                elapsed = time.time() - last_request_time
                if elapsed < rate_limiter:
                    time.sleep(rate_limiter - elapsed)
            
            download_result = download_streetview_image(
                pano_id, lat, lng, api_key, output_dir, i
            )
            
            last_request_time = time.time()
            
            if download_result and download_result.get("status") == "success":
                downloaded += 1
                print(f"  ✓ Downloaded {downloaded}/{len(results)}: {download_result['filename']} ({download_result['bytes']} bytes)")
            else:
                failed += 1
                print(f"  ✗ Failed {i}/{len(results)}: {result.get('error', 'Unknown error')}")
            
            # Progress update
            if i % 10 == 0:
                print(f"  Progress: {i}/{len(results)} processed, {downloaded} downloaded, {failed} failed")
        
        print(f"\nDownload complete: {downloaded} images saved to {output_dir}")
        if failed > 0:
            print(f"Failed downloads: {failed}")
    
    print("\nTradeoffs:")
    print(f"- Grid spacing {args.spacing}° ≈ {args.spacing * 111:.1f}km")
    print(f"- Smaller spacing = more thorough search but more API calls")
    print(f"- Larger spacing = faster but may miss locations")
    print(f"- Current search used {len(coords)} API calls")


if __name__ == "__main__":
    main()

