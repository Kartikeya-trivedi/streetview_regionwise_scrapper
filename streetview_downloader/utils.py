"""Utility functions for Street View downloader."""

import csv
import hashlib
import json
import logging
from pathlib import Path
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)


def parse_input_file(file_path: str) -> List[Dict[str, Any]]:
    """
    Parse CSV or JSON input file.
    
    Args:
        file_path: Path to input file
        
    Returns:
        List of dictionaries with location data
        
    Raises:
        ValueError: If file format is unsupported or invalid
    """
    path = Path(file_path)
    if not path.exists():
        raise FileNotFoundError(f"Input file not found: {file_path}")
    
    if path.suffix.lower() == ".csv":
        return _parse_csv(file_path)
    elif path.suffix.lower() == ".json":
        return _parse_json(file_path)
    else:
        raise ValueError(f"Unsupported file format: {path.suffix}. Use .csv or .json")


def _parse_csv(file_path: str) -> List[Dict[str, Any]]:
    """Parse CSV file."""
    records = []
    with open(file_path, "r", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        for row in reader:
            # Normalize column names (case-insensitive)
            normalized = {k.lower().strip(): v for k, v in row.items()}
            records.append(normalized)
    
    if not records:
        raise ValueError("CSV file is empty or has no data rows")
    
    # Validate required fields
    for i, record in enumerate(records):
        if "lat" not in record or "lng" not in record:
            raise ValueError(f"Row {i+2}: Missing required 'lat' or 'lng' field")
    
    logger.info(f"Parsed {len(records)} records from CSV")
    return records


def _parse_json(file_path: str) -> List[Dict[str, Any]]:
    """Parse JSON file."""
    with open(file_path, "r", encoding="utf-8") as f:
        data = json.load(f)
    
    if isinstance(data, list):
        records = data
    elif isinstance(data, dict) and "locations" in data:
        records = data["locations"]
    else:
        raise ValueError("JSON must be an array or object with 'locations' key")
    
    if not records:
        raise ValueError("JSON file contains no records")
    
    # Validate required fields
    for i, record in enumerate(records):
        if not isinstance(record, dict):
            raise ValueError(f"Record {i+1}: Must be an object")
        if "lat" not in record or "lng" not in record:
            raise ValueError(f"Record {i+1}: Missing required 'lat' or 'lng' field")
    
    logger.info(f"Parsed {len(records)} records from JSON")
    return records


def calculate_sha256(data: bytes) -> str:
    """Calculate SHA256 hash of data."""
    return hashlib.sha256(data).hexdigest()


def ensure_output_dir(out_dir: str) -> Path:
    """Ensure output directory exists."""
    path = Path(out_dir)
    path.mkdir(parents=True, exist_ok=True)
    return path


def write_metadata_csv(
    out_dir: Path,
    metadata: List[Dict[str, Any]],
    filename: str = "images_metadata.csv"
) -> None:
    """Write metadata to CSV file."""
    if not metadata:
        logger.warning("No metadata to write")
        return
    
    csv_path = out_dir / filename
    fieldnames = [
        "index", "lat", "lng", "heading", "pitch", "fov", "radius",
        "pano_id", "url", "status", "http_status", "bytes", "sha256",
        "downloaded_at", "google_attribution", "metadata_status", "error"
    ]
    
    with open(csv_path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(metadata)
    
    logger.info(f"Wrote metadata to {csv_path}")

