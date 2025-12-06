"""Core downloader logic for Street View images."""

import logging
import time
from datetime import datetime
from pathlib import Path
from threading import Lock
from typing import Any, Dict, List, Optional
from urllib.parse import urlencode, urlparse, parse_qs

import requests

from streetview_downloader.utils import calculate_sha256

logger = logging.getLogger(__name__)

# Google's required attribution text
GOOGLE_ATTRIBUTION = "© Google"

# API endpoint
API_BASE_URL = "https://maps.googleapis.com/maps/api/streetview"

# Max URL length (conservative limit)
MAX_URL_LENGTH = 8192


class RateLimiter:
    """Thread-safe rate limiter."""
    
    def __init__(self, requests_per_second: float):
        """
        Initialize rate limiter.
        
        Args:
            requests_per_second: Maximum requests per second
        """
        self.min_interval = 1.0 / requests_per_second if requests_per_second > 0 else 0
        self.last_request_time = 0.0
        self.lock = Lock()
    
    def wait(self) -> None:
        """Wait if necessary to respect rate limit."""
        with self.lock:
            current_time = time.time()
            elapsed = current_time - self.last_request_time
            if elapsed < self.min_interval:
                sleep_time = self.min_interval - elapsed
                time.sleep(sleep_time)
            self.last_request_time = time.time()


class StreetViewDownloader:
    """Downloader for Google Street View Static API images."""
    
    def __init__(
        self,
        api_key: str,
        out_dir: Path,
        rate_limit: float = 1.0,
        timeout: int = 30,
        max_retries: int = 5,
        dry_run: bool = False,
        debug: bool = False
    ):
        """
        Initialize downloader.
        
        Args:
            api_key: Google Maps API key
            out_dir: Output directory for images
            rate_limit: Requests per second
            timeout: Request timeout in seconds
            max_retries: Maximum retry attempts
            dry_run: If True, don't save images
            debug: If True, enable debug logging
        """
        # Fix: Strip any accidental "GOOGLE_API_KEY=" prefix if present
        # This can happen if the API key is passed incorrectly
        if api_key:
            original_key = api_key
            # Remove "GOOGLE_API_KEY=" prefix if present
            if api_key.startswith("GOOGLE_API_KEY="):
                api_key = api_key.replace("GOOGLE_API_KEY=", "", 1)
                logger.warning("Stripped 'GOOGLE_API_KEY=' prefix from API key")
            # Strip whitespace
            api_key = api_key.strip()
            # Validate: API keys should start with "AIza" and not contain "=" in the middle
            if "=" in api_key and not api_key.startswith("AIza"):
                # Likely malformed - try to extract the key part after "="
                if "=" in api_key:
                    parts = api_key.split("=", 1)
                    if len(parts) == 2 and parts[1].startswith("AIza"):
                        api_key = parts[1].strip()
                        logger.warning(f"Extracted API key from malformed value")
        
        self.api_key = api_key
        self.out_dir = out_dir
        self.rate_limiter = RateLimiter(rate_limit)
        self.timeout = timeout
        self.max_retries = max_retries
        self.dry_run = dry_run
        self.debug = debug
        self.session = requests.Session()
    
    def validate_parameters(
        self,
        lat: float,
        lng: float,
        heading: float = 0.0,
        pitch: float = 0.0,
        fov: float = 90.0
    ) -> None:
        """
        Validate Street View API parameters.
        
        Args:
            lat: Latitude
            lng: Longitude
            heading: Camera heading in degrees
            pitch: Camera pitch in degrees
            fov: Field of view in degrees
            
        Raises:
            ValueError: If any parameter is out of valid range
        """
        if not (-90 <= lat <= 90):
            raise ValueError(f"Latitude must be between -90 and 90, got {lat}")
        if not (-180 <= lng <= 180):
            raise ValueError(f"Longitude must be between -180 and 180, got {lng}")
        if not (0 <= heading <= 360):
            raise ValueError(f"Heading must be between 0 and 360, got {heading}")
        if not (-90 <= pitch <= 90):
            raise ValueError(f"Pitch must be between -90 and 90, got {pitch}")
        if not (10 <= fov <= 120):
            raise ValueError(f"FOV must be between 10 and 120, got {fov}")
    
    def build_metadata_url(self, lat: float, lng: float) -> str:
        """
        Build Street View Metadata API URL (for display/debugging).
        
        Args:
            lat: Latitude
            lng: Longitude
            
        Returns:
            Metadata API URL string
        """
        params = {
            "location": f"{lat},{lng}",
            "key": self.api_key
        }
        return f"{API_BASE_URL}/metadata?{urlencode(params)}"
    
    def get_metadata_params(self, lat: float, lng: float) -> Dict[str, str]:
        """
        Get metadata API parameters as dict (for requests library).
        
        Args:
            lat: Latitude
            lng: Longitude
            
        Returns:
            Parameters dictionary
        """
        return {
            "location": f"{lat},{lng}",
            "key": self.api_key
        }
    
    def check_metadata(
        self,
        lat: float,
        lng: float
    ) -> Dict[str, Any]:
        """
        Check Street View metadata for a location.
        
        Args:
            lat: Latitude
            lng: Longitude
            
        Returns:
            Dictionary with status and metadata
        """
        metadata_url = self.build_metadata_url(lat, lng)
        
        if self.debug:
            logger.debug(f"[DEBUG] Metadata URL: {metadata_url}")
            logger.debug(f"[DEBUG] Raw coordinates: lat={lat}, lng={lng}")
        
        try:
            self.rate_limiter.wait()
            # Use params dict - requests library handles encoding properly
            params = self.get_metadata_params(lat, lng)
            response = self.session.get(f"{API_BASE_URL}/metadata", params=params, timeout=self.timeout)
            
            if self.debug:
                logger.debug(f"[DEBUG] Metadata response status: {response.status_code}")
                logger.debug(f"[DEBUG] Metadata response: {response.text[:500]}")
            
            if response.status_code != 200:
                return {
                    "status": "error",
                    "error": f"Metadata request failed with status {response.status_code}",
                    "http_status": response.status_code
                }
            
            data = response.json()
            status = data.get("status", "UNKNOWN_ERROR")
            
            if self.debug:
                logger.debug(f"[DEBUG] Metadata status: {status}")
            
            return {
                "status": status,
                "data": data,
                "http_status": response.status_code
            }
            
        except requests.exceptions.RequestException as e:
            logger.error(f"Error checking metadata: {e}")
            return {
                "status": "error",
                "error": f"Metadata request exception: {str(e)}",
                "http_status": None
            }
    
    def build_url(
        self,
        lat: float,
        lng: float,
        heading: float = 0.0,
        pitch: float = 0.0,
        fov: float = 90.0,
        radius: float = 50.0,
        pano_id: Optional[str] = None,
        size: str = "640x640"
    ) -> str:
        """
        Build Street View Static API URL.
        
        Args:
            lat: Latitude
            lng: Longitude
            heading: Camera heading in degrees (0-360)
            pitch: Camera pitch in degrees (-90 to 90)
            fov: Field of view in degrees (10-120)
            radius: Search radius in meters
            pano_id: Panorama ID (if provided, overrides location)
            size: Image size (width x height)
            
        Returns:
            Complete API URL
            
        Raises:
            ValueError: If URL would exceed maximum length or parameters invalid
        """
        # Validate parameters (except when using pano_id)
        if not pano_id:
            self.validate_parameters(lat, lng, heading, pitch, fov)
        
        params = {
            "size": size,
            "key": self.api_key
        }
        
        if pano_id:
            params["pano"] = pano_id
        else:
            # Ensure location format is exactly "LAT,LNG" with no spaces
            params["location"] = f"{lat},{lng}"
            params["heading"] = str(int(heading))
            params["pitch"] = str(int(pitch))
            params["fov"] = str(int(fov))
            params["radius"] = str(int(radius))
        
        url = f"{API_BASE_URL}?{urlencode(params)}"
        
        if self.debug:
            logger.debug(f"[DEBUG] Final image URL: {url}")
        
        if len(url) > MAX_URL_LENGTH:
            raise ValueError(f"Generated URL exceeds maximum length ({len(url)} > {MAX_URL_LENGTH})")
        
        return url
    
    def download_image(
        self,
        url: str,
        index: int,
        lat: float,
        lng: float,
        heading: float = 0.0
    ) -> Dict[str, Any]:
        """
        Download a single image with retries.
        
        Args:
            url: Image URL
            index: Record index
            lat: Latitude
            lng: Longitude
            heading: Heading
            
        Returns:
            Metadata dictionary
        """
        metadata = {
            "index": index,
            "lat": lat,
            "lng": lng,
            "heading": heading,
            "url": url,
            "status": "success",
            "http_status": None,
            "bytes": 0,
            "sha256": "",
            "downloaded_at": datetime.utcnow().isoformat() + "Z",
            "google_attribution": GOOGLE_ATTRIBUTION
        }
        
        if self.dry_run:
            metadata["status"] = "dry-run"
            logger.info(f"[DRY-RUN] Would download: {url}")
            return metadata
        
        # Rate limiting
        self.rate_limiter.wait()
        
        # Retry logic with exponential backoff
        for attempt in range(self.max_retries + 1):
            try:
                response = self.session.get(url, timeout=self.timeout, stream=True)
                metadata["http_status"] = response.status_code
                
                # Handle rate limiting
                if response.status_code == 429:
                    retry_after = self._get_retry_after(response)
                    if attempt < self.max_retries:
                        wait_time = retry_after or (2 ** attempt)
                        logger.warning(
                            f"Rate limited (429). Waiting {wait_time}s before retry {attempt + 1}/{self.max_retries}"
                        )
                        time.sleep(wait_time)
                        continue
                    else:
                        metadata["status"] = "error"
                        metadata["error"] = "Rate limited (429) - max retries exceeded"
                        logger.error(f"Rate limited after {self.max_retries} retries")
                        return metadata
                
                # Handle server errors
                if 500 <= response.status_code < 600:
                    if attempt < self.max_retries:
                        wait_time = 2 ** attempt
                        logger.warning(
                            f"Server error ({response.status_code}). Retrying in {wait_time}s ({attempt + 1}/{self.max_retries})"
                        )
                        time.sleep(wait_time)
                        continue
                    else:
                        metadata["status"] = "error"
                        metadata["error"] = f"Server error ({response.status_code}) - max retries exceeded"
                        logger.error(f"Server error after {self.max_retries} retries")
                        return metadata
                
                # Handle client errors
                if 400 <= response.status_code < 500:
                    metadata["status"] = "error"
                    error_text = response.text[:200] if response.text else "Unknown error"
                    metadata["error"] = f"Client error ({response.status_code}): {error_text}"
                    logger.error(f"Client error {response.status_code}: {error_text}")
                    return metadata
                
                # Success
                if response.status_code == 200:
                    image_data = response.content
                    metadata["bytes"] = len(image_data)
                    metadata["sha256"] = calculate_sha256(image_data)
                    
                    # Save image
                    filename = f"{index}_{lat}_{lng}_{int(heading)}.jpg"
                    filepath = self.out_dir / filename
                    filepath.write_bytes(image_data)
                    
                    logger.info(f"Downloaded: {filename} ({metadata['bytes']} bytes)")
                    return metadata
                
                # Unexpected status
                metadata["status"] = "error"
                metadata["error"] = f"Unexpected status code: {response.status_code}"
                logger.error(f"Unexpected status {response.status_code}")
                return metadata
                
            except requests.exceptions.Timeout:
                if attempt < self.max_retries:
                    wait_time = 2 ** attempt
                    logger.warning(f"Timeout. Retrying in {wait_time}s ({attempt + 1}/{self.max_retries})")
                    time.sleep(wait_time)
                    continue
                else:
                    metadata["status"] = "error"
                    metadata["error"] = "Request timeout - max retries exceeded"
                    logger.error("Timeout after max retries")
                    return metadata
            
            except requests.exceptions.RequestException as e:
                if attempt < self.max_retries:
                    wait_time = 2 ** attempt
                    logger.warning(f"Request error: {e}. Retrying in {wait_time}s ({attempt + 1}/{self.max_retries})")
                    time.sleep(wait_time)
                    continue
                else:
                    metadata["status"] = "error"
                    metadata["error"] = f"Request error: {str(e)}"
                    logger.error(f"Request error after max retries: {e}")
                    return metadata
        
        metadata["status"] = "error"
        metadata["error"] = "Max retries exceeded"
        return metadata
    
    def _get_retry_after(self, response: requests.Response) -> Optional[float]:
        """Extract Retry-After header value."""
        retry_after = response.headers.get("Retry-After")
        if retry_after:
            try:
                return float(retry_after)
            except ValueError:
                pass
        return None
    
    def process_record(
        self,
        record: Dict[str, Any],
        index: int
    ) -> Dict[str, Any]:
        """
        Process a single record with metadata check.
        
        Args:
            record: Location record dictionary
            index: Record index
            
        Returns:
            Metadata dictionary
        """
        try:
            # Extract and validate parameters
            lat = float(record.get("lat", 0))
            lng = float(record.get("lng", 0))
            heading = float(record.get("heading", 0))
            pitch = float(record.get("pitch", 0))
            fov = float(record.get("fov", 90))
            radius = float(record.get("radius", 50))
            pano_id = record.get("pano_id") or record.get("pano")
            
            if self.debug:
                logger.debug(f"[DEBUG] Processing record {index}: lat={lat}, lng={lng}, heading={heading}, pitch={pitch}, fov={fov}")
            
            # If pano_id is provided, skip metadata check
            if pano_id:
                if self.debug:
                    logger.debug(f"[DEBUG] Using pano_id: {pano_id}, skipping metadata check")
            else:
                # Check metadata first to verify Street View coverage
                if self.debug:
                    logger.debug(f"[DEBUG] Checking metadata for location {lat},{lng}")
                
                metadata_check = self.check_metadata(lat, lng)
                
                if metadata_check["status"] == "error":
                    error_msg = metadata_check.get("error", "Unknown metadata error")
                    logger.warning(f"Record {index}: Metadata check failed - {error_msg}")
                    return {
                        "index": index,
                        "lat": lat,
                        "lng": lng,
                        "heading": heading,
                        "pitch": pitch,
                        "fov": fov,
                        "radius": radius,
                        "pano_id": "",
                        "url": "",
                        "status": "error",
                        "http_status": metadata_check.get("http_status"),
                        "bytes": 0,
                        "sha256": "",
                        "downloaded_at": datetime.utcnow().isoformat() + "Z",
                        "google_attribution": GOOGLE_ATTRIBUTION,
                        "error": f"Metadata check failed: {error_msg}",
                        "metadata_status": "error"
                    }
                
                metadata_status = metadata_check["status"]
                
                if metadata_status == "ZERO_RESULTS":
                    logger.info(f"Record {index}: No Street View coverage at {lat},{lng} (ZERO_RESULTS)")
                    return {
                        "index": index,
                        "lat": lat,
                        "lng": lng,
                        "heading": heading,
                        "pitch": pitch,
                        "fov": fov,
                        "radius": radius,
                        "pano_id": "",
                        "url": "",
                        "status": "no_coverage",
                        "http_status": 200,
                        "bytes": 0,
                        "sha256": "",
                        "downloaded_at": datetime.utcnow().isoformat() + "Z",
                        "google_attribution": GOOGLE_ATTRIBUTION,
                        "error": "ZERO_RESULTS - No Street View imagery available at this location",
                        "metadata_status": "ZERO_RESULTS"
                    }
                
                if metadata_status != "OK":
                    error_msg = f"Metadata status: {metadata_status}"
                    logger.warning(f"Record {index}: {error_msg}")
                    return {
                        "index": index,
                        "lat": lat,
                        "lng": lng,
                        "heading": heading,
                        "pitch": pitch,
                        "fov": fov,
                        "radius": radius,
                        "pano_id": "",
                        "url": "",
                        "status": "error",
                        "http_status": metadata_check.get("http_status"),
                        "bytes": 0,
                        "sha256": "",
                        "downloaded_at": datetime.utcnow().isoformat() + "Z",
                        "google_attribution": GOOGLE_ATTRIBUTION,
                        "error": error_msg,
                        "metadata_status": metadata_status
                    }
                
                if self.debug:
                    logger.debug(f"[DEBUG] Metadata check passed: {metadata_status}")
                
                # Extract pano_id from metadata (like abc.py does)
                metadata_data = metadata_check.get("data", {})
                pano_id = metadata_data.get("pano_id")
                if pano_id:
                    if self.debug:
                        logger.debug(f"[DEBUG] Extracted pano_id from metadata: {pano_id}")
                else:
                    logger.warning(f"Record {index}: Metadata OK but no pano_id found, using location")
            
            # Build URL - use pano_id if available (more reliable than location)
            url = self.build_url(
                lat=lat,
                lng=lng,
                heading=heading,
                pitch=pitch,
                fov=fov,
                radius=radius,
                pano_id=pano_id
            )
            
            if self.debug:
                logger.debug(f"[DEBUG] Final image URL for record {index}: {url}")
            
            # Download
            metadata = self.download_image(url, index, lat, lng, heading)
            
            # Add additional fields
            metadata["pitch"] = pitch
            metadata["fov"] = fov
            metadata["radius"] = radius
            metadata["pano_id"] = pano_id or ""
            
            return metadata
            
        except ValueError as e:
            # Parameter validation error
            error_msg = str(e)
            logger.error(f"Record {index}: Parameter validation error - {error_msg}")
            return {
                "index": index,
                "lat": record.get("lat", ""),
                "lng": record.get("lng", ""),
                "heading": record.get("heading", 0),
                "pitch": record.get("pitch", 0),
                "fov": record.get("fov", 90),
                "radius": record.get("radius", 50),
                "pano_id": record.get("pano_id") or record.get("pano", ""),
                "url": "",
                "status": "error",
                "http_status": None,
                "bytes": 0,
                "sha256": "",
                "downloaded_at": datetime.utcnow().isoformat() + "Z",
                "google_attribution": GOOGLE_ATTRIBUTION,
                "error": f"Parameter validation error: {error_msg}"
            }
        except Exception as e:
            logger.error(f"Error processing record {index}: {e}")
            return {
                "index": index,
                "lat": record.get("lat", ""),
                "lng": record.get("lng", ""),
                "heading": record.get("heading", 0),
                "pitch": record.get("pitch", 0),
                "fov": record.get("fov", 90),
                "radius": record.get("radius", 50),
                "pano_id": record.get("pano_id") or record.get("pano", ""),
                "url": "",
                "status": "error",
                "http_status": None,
                "bytes": 0,
                "sha256": "",
                "downloaded_at": datetime.utcnow().isoformat() + "Z",
                "google_attribution": GOOGLE_ATTRIBUTION,
                "error": str(e)
            }

