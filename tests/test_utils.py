"""Tests for utility functions."""

import csv
import json
import tempfile
from pathlib import Path

import pytest

from streetview_downloader.utils import (
    calculate_sha256,
    ensure_output_dir,
    parse_input_file,
    write_metadata_csv
)


def test_calculate_sha256():
    """Test SHA256 calculation."""
    data = b"test data"
    hash_value = calculate_sha256(data)
    assert len(hash_value) == 64
    assert hash_value == "916f0027a575074ce72a331777c3478d6513f786a591bd892da1a577bf2335f9"


def test_ensure_output_dir(tmp_path):
    """Test output directory creation."""
    out_dir = tmp_path / "test_output"
    result = ensure_output_dir(str(out_dir))
    assert result.exists()
    assert result.is_dir()


def test_parse_csv_valid(tmp_path):
    """Test parsing valid CSV file."""
    csv_file = tmp_path / "test.csv"
    with open(csv_file, "w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["lat", "lng", "heading"])
        writer.writerow(["40.7128", "-74.0060", "90"])
        writer.writerow(["34.0522", "-118.2437", "180"])
    
    records = parse_input_file(str(csv_file))
    assert len(records) == 2
    assert records[0]["lat"] == "40.7128"
    assert records[0]["lng"] == "-74.0060"
    assert records[1]["heading"] == "180"


def test_parse_csv_missing_fields(tmp_path):
    """Test parsing CSV with missing required fields."""
    csv_file = tmp_path / "test.csv"
    with open(csv_file, "w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["lat", "heading"])
        writer.writerow(["40.7128", "90"])
    
    with pytest.raises(ValueError, match="Missing required"):
        parse_input_file(str(csv_file))


def test_parse_json_array(tmp_path):
    """Test parsing JSON array."""
    json_file = tmp_path / "test.json"
    data = [
        {"lat": 40.7128, "lng": -74.0060, "heading": 90},
        {"lat": 34.0522, "lng": -118.2437, "heading": 180}
    ]
    with open(json_file, "w") as f:
        json.dump(data, f)
    
    records = parse_input_file(str(json_file))
    assert len(records) == 2
    assert records[0]["lat"] == 40.7128


def test_parse_json_object(tmp_path):
    """Test parsing JSON object with locations key."""
    json_file = tmp_path / "test.json"
    data = {
        "locations": [
            {"lat": 40.7128, "lng": -74.0060},
            {"lat": 34.0522, "lng": -118.2437}
        ]
    }
    with open(json_file, "w") as f:
        json.dump(data, f)
    
    records = parse_input_file(str(json_file))
    assert len(records) == 2


def test_parse_json_invalid(tmp_path):
    """Test parsing invalid JSON."""
    json_file = tmp_path / "test.json"
    with open(json_file, "w") as f:
        f.write("not json")
    
    with pytest.raises((ValueError, json.JSONDecodeError)):
        parse_input_file(str(json_file))


def test_write_metadata_csv(tmp_path):
    """Test writing metadata CSV."""
    metadata = [
        {
            "index": 0,
            "lat": 40.7128,
            "lng": -74.0060,
            "heading": 90,
            "status": "success",
            "http_status": 200,
            "bytes": 12345,
            "sha256": "abc123",
            "downloaded_at": "2024-01-01T00:00:00Z",
            "google_attribution": "© Google"
        },
        {
            "index": 1,
            "lat": 34.0522,
            "lng": -118.2437,
            "heading": 180,
            "status": "error",
            "http_status": 404,
            "bytes": 0,
            "sha256": "",
            "downloaded_at": "2024-01-01T00:00:01Z",
            "google_attribution": "© Google"
        }
    ]
    
    write_metadata_csv(tmp_path, metadata)
    
    csv_file = tmp_path / "images_metadata.csv"
    assert csv_file.exists()
    
    with open(csv_file, "r") as f:
        reader = csv.DictReader(f)
        rows = list(reader)
        assert len(rows) == 2
        assert rows[0]["index"] == "0"
        assert rows[0]["status"] == "success"
        assert rows[1]["status"] == "error"


