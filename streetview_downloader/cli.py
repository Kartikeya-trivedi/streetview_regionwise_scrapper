"""Command-line interface for Street View downloader."""

import argparse
import logging
import os
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any, Dict, List

from dotenv import load_dotenv

from streetview_downloader.downloader import StreetViewDownloader
from streetview_downloader.utils import ensure_output_dir, parse_input_file, write_metadata_csv
from streetview_downloader.geocoding import get_region_bounds, generate_random_coordinates

# Load environment variables from .env file (override system env vars)
load_dotenv(override=True)

# Legal notice
LEGAL_NOTICE = """
╔══════════════════════════════════════════════════════════════════════════════╗
║                    GOOGLE STREET VIEW API - LEGAL NOTICE                     ║
╠══════════════════════════════════════════════════════════════════════════════╣
║                                                                              ║
║  IMPORTANT: Google's Terms of Service prohibit:                             ║
║  • Bulk downloading or scraping of Street View imagery                      ║
║  • Rehosting or redistributing Street View images                           ║
║  • Using images without proper attribution                                  ║
║                                                                              ║
║  This tool is provided for legitimate, limited use cases only.              ║
║  You must comply with Google Maps Platform Terms of Service:                ║
║  https://cloud.google.com/maps-platform/terms                               ║
║                                                                              ║
║  By using this tool with --confirm-terms, you acknowledge that:             ║
║  1. You have read and understand Google's Terms of Service                  ║
║  2. You will use downloaded images only in compliance with those terms      ║
║  3. You will include required attribution when displaying images            ║
║  4. You are responsible for any API usage charges                           ║
║                                                                              ║
╚══════════════════════════════════════════════════════════════════════════════╝
"""

# Google TOS citation
GOOGLE_TOS_URL = "https://cloud.google.com/maps-platform/terms"
STREET_VIEW_API_DOCS = "https://developers.google.com/maps/documentation/streetview"


def print_legal_notice() -> None:
    """Print legal notice."""
    print(LEGAL_NOTICE)


def setup_logging(verbose: bool = False) -> None:
    """Configure logging."""
    level = logging.DEBUG if verbose else logging.INFO
    logging.basicConfig(
        level=level,
        format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S"
    )


def parse_args() -> argparse.Namespace:
    """Parse command-line arguments."""
    parser = argparse.ArgumentParser(
        description="Download Google Street View images with legal safeguards",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=f"""
Examples:
  # Dry run (no images saved)
  python -m streetview_downloader.cli --input locations.csv --out-dir ./images --dry-run

  # Download with terms confirmation
  python -m streetview_downloader.cli --input locations.csv --out-dir ./images --confirm-terms

  # With custom rate limit and concurrency
  python -m streetview_downloader.cli --input locations.csv --out-dir ./images \\
    --confirm-terms --rate-limit 2 --concurrency 8

Legal Information:
  Google Maps Platform Terms: {GOOGLE_TOS_URL}
  Street View API Documentation: {STREET_VIEW_API_DOCS}
        """
    )
    
    parser.add_argument(
        "--input",
        required=False,
        help="Input CSV or JSON file with location data (must contain 'lat' and 'lng' columns). Not required if --interactive is used."
    )
    
    parser.add_argument(
        "--out-dir",
        required=True,
        help="Output directory for images and metadata"
    )
    
    parser.add_argument(
        "--api-key",
        help="Google Maps API key (or set GOOGLE_API_KEY environment variable)"
    )
    
    parser.add_argument(
        "--concurrency",
        type=int,
        default=4,
        help="Number of parallel workers (default: 4)"
    )
    
    parser.add_argument(
        "--rate-limit",
        type=float,
        default=1.0,
        help="Requests per second (default: 1.0)"
    )
    
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Don't save images; only print URLs and metadata"
    )
    
    parser.add_argument(
        "--confirm-terms",
        action="store_true",
        help="Confirm that you understand and accept Google's Terms of Service (required to save images)"
    )
    
    parser.add_argument(
        "--bulk-ok",
        action="store_true",
        help="Acknowledge bulk operation (>500 points) and billing implications"
    )
    
    parser.add_argument(
        "--switch-to-open",
        action="store_true",
        help="Generate code for open alternatives (Mapillary/KartaView) instead of downloading"
    )
    
    parser.add_argument(
        "--verbose",
        action="store_true",
        help="Enable verbose logging"
    )
    
    parser.add_argument(
        "--debug",
        action="store_true",
        help="Enable debug mode (logs URLs, metadata responses, and parameter validation)"
    )
    
    parser.add_argument(
        "--interactive",
        action="store_true",
        help="Interactive mode: ask for number of images and region/country"
    )
    
    return parser.parse_args()


def validate_args(args: argparse.Namespace) -> None:
    """Validate command-line arguments."""
    if not args.dry_run and not args.confirm_terms:
        print("ERROR: --confirm-terms flag is required to save images.")
        print("This ensures you understand Google's Terms of Service.")
        sys.exit(1)
    
    if not args.api_key:
        args.api_key = os.getenv("GOOGLE_API_KEY")
        if not args.api_key:
            print("ERROR: API key required. Provide --api-key or set GOOGLE_API_KEY environment variable.")
            sys.exit(1)
    
    # Fix: Strip any accidental "GOOGLE_API_KEY=" prefix if present
    # This can happen if the .env file has wrong format or env var is set incorrectly
    if args.api_key:
        original_key = args.api_key
        # Remove "GOOGLE_API_KEY=" prefix if present
        if args.api_key.startswith("GOOGLE_API_KEY="):
            args.api_key = args.api_key.replace("GOOGLE_API_KEY=", "", 1)
            logger.warning("Stripped 'GOOGLE_API_KEY=' prefix from API key")
        # Strip whitespace
        args.api_key = args.api_key.strip()
        # Validate: API keys should start with "AIza" and not contain "="
        if "=" in args.api_key and not args.api_key.startswith("AIza"):
            # Likely malformed - try to extract the key part after "="
            if "=" in args.api_key:
                parts = args.api_key.split("=", 1)
                if len(parts) == 2 and parts[1].startswith("AIza"):
                    args.api_key = parts[1].strip()
                    logger.warning(f"Extracted API key from malformed value: {original_key[:20]}...")


def check_bulk_operation(num_records: int, args: argparse.Namespace) -> None:
    """Check if bulk operation requires extra confirmation."""
    if num_records > 500 and args.confirm_terms and not args.dry_run:
        if not args.bulk_ok:
            print("\n" + "="*80)
            print("WARNING: Bulk Operation Detected")
            print("="*80)
            print(f"You are about to download {num_records} images.")
            print("\nThis is a bulk operation that may:")
            print("  • Incur significant API costs")
            print("  • Violate Google's Terms of Service if used for bulk scraping")
            print("  • Require special licensing for commercial use")
            print("\nIf you understand the risks and have proper authorization,")
            print("run with --bulk-ok flag to proceed.")
            print("="*80 + "\n")
            sys.exit(1)
        else:
            print("\n" + "="*80)
            print("BULK OPERATION CONFIRMED")
            print("="*80)
            print(f"Proceeding with {num_records} downloads.")
            print("You are responsible for:")
            print("  • API billing charges")
            print("  • Compliance with Google's Terms of Service")
            print("  • Proper attribution of all images")
            print("="*80 + "\n")


def generate_open_alternatives_code() -> None:
    """Generate code for open alternatives."""
    code = """
# Mapillary/KartaView Downloader Example
# These services provide open-licensed street view imagery

# Mapillary API Example
import requests

def download_mapillary_image(lat: float, lng: float, image_id: str = None):
    '''
    Download from Mapillary API (requires API key from https://www.mapillary.com/developers)
    Documentation: https://www.mapillary.com/developers/api-documentation
    License: CC BY-SA 4.0 (https://creativecommons.org/licenses/by-sa/4.0/)
    '''
    if image_id:
        url = f"https://graph.mapillary.com/{image_id}?access_token=YOUR_TOKEN"
    else:
        # Search for images near location
        url = f"https://graph.mapillary.com/images?fields=id,thumb_256_url&closeto={lng},{lat}&access_token=YOUR_TOKEN"
    
    response = requests.get(url)
    return response.json()

# KartaView API Example
def download_kartaview_image(lat: float, lng: float):
    '''
    Download from KartaView API (open data, no API key required for public endpoints)
    Documentation: https://www.kartaview.org/api-docs/
    License: ODbL (Open Database License)
    '''
    # KartaView uses Overpass API or direct database access
    # Example: Query via Overpass API for nearby images
    overpass_url = "https://overpass-api.de/api/interpreter"
    query = f'''
    [out:json][timeout:25];
    (
      node["source"="kartaview"]["kartaview:sequence_id"](around:50,{lat},{lng});
    );
    out body;
    '''
    response = requests.post(overpass_url, data=query)
    return response.json()

# Note: Both services have different data coverage and licensing terms.
# Review their documentation and terms before bulk downloading.
"""
    print("\n" + "="*80)
    print("OPEN ALTERNATIVES CODE GENERATOR")
    print("="*80)
    print(code)
    print("="*80)
    print("\nFor more information:")
    print("  Mapillary: https://www.mapillary.com/developers")
    print("  KartaView: https://www.kartaview.org/api-docs/")
    print("\nThese services provide open-licensed data suitable for bulk operations.")
    print("="*80 + "\n")


def interactive_mode() -> List[Dict[str, Any]]:
    """
    Interactive mode: ask user for number of images and region.
    
    Returns:
        List of location records
    """
    print("\n" + "="*80)
    print("INTERACTIVE MODE")
    print("="*80)
    
    # Ask for number of images
    while True:
        try:
            num_images = input("\nHow many images do you want to download? ")
            num_images = int(num_images.strip())
            if num_images <= 0:
                print("Please enter a positive number.")
                continue
            if num_images > 1000:
                print("Warning: Large number of images may take a long time and incur API costs.")
                confirm = input("Continue? (yes/no): ")
                if confirm.lower() not in ['yes', 'y']:
                    continue
            break
        except ValueError:
            print("Please enter a valid number.")
    
    # Ask for region/country
    print("\nEnter region or country (e.g., 'USA', 'New York', 'London', 'Japan'):")
    print("Supported: USA, UK, France, Germany, Spain, Italy, Japan, China, India, Australia, Canada, Brazil, Mexico, Russia")
    print("Or enter any city/country name (will attempt geocoding)")
    
    while True:
        region = input("\nRegion/Country: ").strip()
        if not region:
            print("Please enter a region or country name.")
            continue
        
        bounds = get_region_bounds(region)
        if bounds:
            print(f"\nFound bounds for '{region}':")
            print(f"  Latitude: {bounds['min_lat']:.4f} to {bounds['max_lat']:.4f}")
            print(f"  Longitude: {bounds['min_lng']:.4f} to {bounds['max_lng']:.4f}")
            break
        else:
            print(f"Could not find bounds for '{region}'. Please try again.")
            retry = input("Try another region? (yes/no): ")
            if retry.lower() not in ['yes', 'y']:
                sys.exit(1)
    
    # Search for Street View locations systematically (not random)
    print(f"\nSearching for {num_images} Street View locations within {region}...")
    print("Using systematic search (no random coordinates)...")
    
    # Load API key for validation
    from dotenv import load_dotenv
    load_dotenv(override=True)
    api_key = os.getenv("GOOGLE_API_KEY")
    if not api_key:
        print("ERROR: GOOGLE_API_KEY not found in .env file")
        sys.exit(1)
    
    # Create a temporary downloader for metadata checking
    from streetview_downloader.downloader import StreetViewDownloader
    temp_downloader = StreetViewDownloader(api_key, Path("."), debug=False, rate_limit=2.0)
    
    records = []
    
    # Strategy 1: Try major cities first (more likely to have Street View)
    from streetview_downloader.geocoding import get_major_cities_in_region
    city_coords = get_major_cities_in_region(region)
    
    if city_coords:
        print(f"Checking {len(city_coords)} major cities in {region}...")
        for lat, lng in city_coords:
            if len(records) >= num_images:
                break
            
            metadata_check = temp_downloader.check_metadata(lat, lng)
            if metadata_check.get("status") == "OK":
                records.append({
                    "lat": lat,
                    "lng": lng,
                    "heading": 0,
                    "pitch": 0,
                    "fov": 90,
                    "radius": 50
                })
                print(f"  ✓ Found {len(records)}/{num_images}: {lat:.4f}, {lng:.4f}")
    
    # Strategy 2: If we need more, use systematic grid search
    if len(records) < num_images:
        from streetview_downloader.geocoding import generate_grid_coordinates
        print(f"\nUsing grid search to find more Street View locations...")
        
        # Calculate grid size needed (aim for 2-3x the needed count for better coverage)
        grid_size = max(10, int((num_images * 2) ** 0.5))
        grid_coords = generate_grid_coordinates(bounds, grid_size)
        
        print(f"Checking {len(grid_coords)} grid points...")
        checked = 0
        
        for lat, lng in grid_coords:
            if len(records) >= num_images:
                break
            
            checked += 1
            metadata_check = temp_downloader.check_metadata(lat, lng)
            
            if metadata_check.get("status") == "OK":
                records.append({
                    "lat": lat,
                    "lng": lng,
                    "heading": 0,
                    "pitch": 0,
                    "fov": 90,
                    "radius": 50
                })
                print(f"  ✓ Found {len(records)}/{num_images}: {lat:.4f}, {lng:.4f}")
            elif checked % 20 == 0:
                print(f"  Searching... ({len(records)}/{num_images} found, checked {checked}/{len(grid_coords)})")
    
    if len(records) < num_images:
        print(f"\nWARNING: Only found {len(records)} locations with Street View coverage out of {num_images} requested.")
        print("The region may have limited Street View coverage.")
        if len(records) == 0:
            print("ERROR: No Street View locations found in this region.")
            sys.exit(1)
        proceed = input("Continue with available locations? (yes/no): ")
        if proceed.lower() not in ['yes', 'y']:
            sys.exit(1)
    
    print(f"\n✓ Found {len(records)} Street View locations (all verified to have coverage).")
    print("="*80 + "\n")
    
    return records


def main() -> None:
    """Main CLI entry point."""
    # Print legal notice first
    print_legal_notice()
    
    # Parse arguments
    args = parse_args()
    
    # Handle open alternatives flag
    if args.switch_to_open:
        generate_open_alternatives_code()
        return
    
    # Handle interactive mode
    if args.interactive:
        if args.input:
            print("WARNING: --interactive mode ignores --input file. Using interactive mode.")
        records = interactive_mode()
    else:
        # Validate input file is provided
        if not args.input:
            print("ERROR: --input file is required unless --interactive is used.")
            sys.exit(1)
    
    # Validate arguments
    validate_args(args)
    
    # Setup logging
    setup_logging(args.verbose)
    logger = logging.getLogger(__name__)
    
    try:
        # Get records (either from interactive mode or input file)
        if not args.interactive:
            # Parse input file
            logger.info(f"Parsing input file: {args.input}")
            records = parse_input_file(args.input)
            logger.info(f"Found {len(records)} records")
        
        # Check bulk operation
        check_bulk_operation(len(records), args)
        
        # Ensure output directory
        out_dir = ensure_output_dir(args.out_dir)
        logger.info(f"Output directory: {out_dir}")
        
        # Initialize downloader
        downloader = StreetViewDownloader(
            api_key=args.api_key,
            out_dir=out_dir,
            rate_limit=args.rate_limit,
            dry_run=args.dry_run,
            debug=args.debug
        )
        
        # Process records with thread pool
        metadata_list: List[dict] = []
        with ThreadPoolExecutor(max_workers=args.concurrency) as executor:
            futures = {
                executor.submit(downloader.process_record, record, i): i
                for i, record in enumerate(records)
            }
            
            for future in as_completed(futures):
                try:
                    metadata = future.result()
                    metadata_list.append(metadata)
                except Exception as e:
                    index = futures[future]
                    logger.error(f"Failed to process record {index}: {e}")
                    metadata_list.append({
                        "index": index,
                        "status": "error",
                        "error": str(e)
                    })
        
        # Sort by index
        metadata_list.sort(key=lambda x: x.get("index", 0))
        
        # Write metadata
        write_metadata_csv(out_dir, metadata_list)
        
        # Summary
        total = len(metadata_list)
        success = sum(1 for m in metadata_list if m.get("status") == "success")
        errors = total - success
        
        print("\n" + "="*80)
        print("DOWNLOAD SUMMARY")
        print("="*80)
        print(f"Total records: {total}")
        print(f"Successful: {success}")
        print(f"Errors: {errors}")
        print(f"Output directory: {out_dir}")
        print("="*80)
        
        if errors > 0:
            logger.warning(f"{errors} records failed. Check metadata CSV for details.")
            sys.exit(1)
        
    except KeyboardInterrupt:
        logger.info("Interrupted by user")
        sys.exit(130)
    except Exception as e:
        logger.error(f"Fatal error: {e}", exc_info=args.verbose)
        sys.exit(1)


if __name__ == "__main__":
    main()

