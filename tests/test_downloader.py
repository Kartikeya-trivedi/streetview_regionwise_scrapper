"""Tests for downloader module."""

import time
from pathlib import Path
from unittest.mock import Mock, patch

import pytest
import requests

from streetview_downloader.downloader import RateLimiter, StreetViewDownloader


def test_rate_limiter():
    """Test rate limiter functionality."""
    limiter = RateLimiter(requests_per_second=10.0)
    assert limiter.min_interval == 0.1
    
    start = time.time()
    limiter.wait()
    limiter.wait()
    elapsed = time.time() - start
    
    # Should take at least 0.1 seconds
    assert elapsed >= 0.09  # Allow small margin


def test_build_url():
    """Test URL building."""
    downloader = StreetViewDownloader(
        api_key="test_key",
        out_dir=Path("/tmp"),
        dry_run=True
    )
    
    url = downloader.build_url(lat=40.7128, lng=-74.0060, heading=90)
    assert "maps.googleapis.com" in url
    assert "location=40.7128%2C-74.0060" in url
    assert "heading=90" in url
    assert "key=test_key" in url


def test_build_url_with_pano():
    """Test URL building with panorama ID."""
    downloader = StreetViewDownloader(
        api_key="test_key",
        out_dir=Path("/tmp"),
        dry_run=True
    )
    
    url = downloader.build_url(lat=40.7128, lng=-74.0060, pano_id="test_pano")
    assert "pano=test_pano" in url
    assert "location" not in url


def test_build_url_validation():
    """Test URL length validation."""
    downloader = StreetViewDownloader(
        api_key="test_key",
        out_dir=Path("/tmp"),
        dry_run=True
    )
    
    # This should work
    url = downloader.build_url(lat=40.7128, lng=-74.0060)
    assert len(url) < 8192
    
    # Very long pano_id might cause issues, but URL encoding should handle it
    long_pano = "a" * 1000
    url = downloader.build_url(lat=40.7128, lng=-74.0060, pano_id=long_pano)
    # Should still be valid (URL encoding increases length but should be fine)


@patch("streetview_downloader.downloader.requests.Session")
def test_download_image_success(mock_session_class, tmp_path):
    """Test successful image download."""
    mock_response = Mock()
    mock_response.status_code = 200
    mock_response.content = b"fake image data"
    mock_response.headers = {}
    
    mock_session = Mock()
    mock_session.get.return_value = mock_response
    mock_session_class.return_value = mock_session
    
    downloader = StreetViewDownloader(
        api_key="test_key",
        out_dir=tmp_path,
        dry_run=False
    )
    
    url = "https://maps.googleapis.com/maps/api/streetview?test=1"
    metadata = downloader.download_image(url, index=0, lat=40.7128, lng=-74.0060, heading=90)
    
    assert metadata["status"] == "success"
    assert metadata["http_status"] == 200
    assert metadata["bytes"] == len(b"fake image data")
    assert "sha256" in metadata
    assert metadata["sha256"] != ""
    
    # Check file was saved
    files = list(tmp_path.glob("*.jpg"))
    assert len(files) == 1


@patch("streetview_downloader.downloader.requests.Session")
def test_download_image_dry_run(mock_session_class, tmp_path):
    """Test dry run mode."""
    downloader = StreetViewDownloader(
        api_key="test_key",
        out_dir=tmp_path,
        dry_run=True
    )
    
    url = "https://maps.googleapis.com/maps/api/streetview?test=1"
    metadata = downloader.download_image(url, index=0, lat=40.7128, lng=-74.0060)
    
    assert metadata["status"] == "dry-run"
    assert metadata["http_status"] is None
    
    # No file should be saved
    files = list(tmp_path.glob("*.jpg"))
    assert len(files) == 0


@patch("streetview_downloader.downloader.requests.Session")
def test_download_image_429_retry(mock_session_class, tmp_path):
    """Test retry on 429 rate limit."""
    mock_response_429 = Mock()
    mock_response_429.status_code = 429
    mock_response_429.headers = {"Retry-After": "1"}
    
    mock_response_200 = Mock()
    mock_response_200.status_code = 200
    mock_response_200.content = b"fake image"
    mock_response_200.headers = {}
    
    mock_session = Mock()
    mock_session.get.side_effect = [mock_response_429, mock_response_200]
    mock_session_class.return_value = mock_session
    
    downloader = StreetViewDownloader(
        api_key="test_key",
        out_dir=tmp_path,
        dry_run=False,
        max_retries=5
    )
    
    url = "https://maps.googleapis.com/maps/api/streetview?test=1"
    metadata = downloader.download_image(url, index=0, lat=40.7128, lng=-74.0060)
    
    assert metadata["status"] == "success"
    assert mock_session.get.call_count == 2


@patch("streetview_downloader.downloader.requests.Session")
def test_download_image_500_retry(mock_session_class, tmp_path):
    """Test retry on 500 server error."""
    mock_response_500 = Mock()
    mock_response_500.status_code = 500
    mock_response_500.headers = {}
    
    mock_response_200 = Mock()
    mock_response_200.status_code = 200
    mock_response_200.content = b"fake image"
    mock_response_200.headers = {}
    
    mock_session = Mock()
    mock_session.get.side_effect = [mock_response_500, mock_response_200]
    mock_session_class.return_value = mock_session
    
    downloader = StreetViewDownloader(
        api_key="test_key",
        out_dir=tmp_path,
        dry_run=False,
        max_retries=5
    )
    
    url = "https://maps.googleapis.com/maps/api/streetview?test=1"
    metadata = downloader.download_image(url, index=0, lat=40.7128, lng=-74.0060)
    
    assert metadata["status"] == "success"
    assert mock_session.get.call_count == 2


@patch("streetview_downloader.downloader.requests.Session")
def test_download_image_400_error(mock_session_class, tmp_path):
    """Test handling of 400 client error (no retry)."""
    mock_response = Mock()
    mock_response.status_code = 400
    mock_response.text = "Bad Request"
    mock_response.headers = {}
    
    mock_session = Mock()
    mock_session.get.return_value = mock_response
    mock_session_class.return_value = mock_session
    
    downloader = StreetViewDownloader(
        api_key="test_key",
        out_dir=tmp_path,
        dry_run=False
    )
    
    url = "https://maps.googleapis.com/maps/api/streetview?test=1"
    metadata = downloader.download_image(url, index=0, lat=40.7128, lng=-74.0060)
    
    assert metadata["status"] == "error"
    assert metadata["http_status"] == 400
    assert "error" in metadata
    assert mock_session.get.call_count == 1  # No retry for 4xx


@patch("streetview_downloader.downloader.requests.Session")
def test_download_image_timeout_retry(mock_session_class, tmp_path):
    """Test retry on timeout."""
    mock_response = Mock()
    mock_response.status_code = 200
    mock_response.content = b"fake image"
    mock_response.headers = {}
    
    mock_session = Mock()
    mock_session.get.side_effect = [
        requests.exceptions.Timeout("Connection timeout"),
        mock_response
    ]
    mock_session_class.return_value = mock_session
    
    downloader = StreetViewDownloader(
        api_key="test_key",
        out_dir=tmp_path,
        dry_run=False,
        max_retries=5
    )
    
    url = "https://maps.googleapis.com/maps/api/streetview?test=1"
    metadata = downloader.download_image(url, index=0, lat=40.7128, lng=-74.0060)
    
    assert metadata["status"] == "success"
    assert mock_session.get.call_count == 2


def test_process_record(tmp_path):
    """Test processing a record."""
    with patch("streetview_downloader.downloader.StreetViewDownloader.download_image") as mock_download:
        mock_download.return_value = {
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
        }
        
        downloader = StreetViewDownloader(
            api_key="test_key",
            out_dir=tmp_path,
            dry_run=False
        )
        
        record = {
            "lat": 40.7128,
            "lng": -74.0060,
            "heading": 90,
            "pitch": 0,
            "fov": 90,
            "radius": 50
        }
        
        metadata = downloader.process_record(record, index=0)
        
        assert metadata["status"] == "success"
        assert metadata["pitch"] == 0
        assert metadata["fov"] == 90
        assert mock_download.called


def test_process_record_with_pano(tmp_path):
    """Test processing record with panorama ID."""
    with patch("streetview_downloader.downloader.StreetViewDownloader.download_image") as mock_download:
        mock_download.return_value = {
            "index": 0,
            "status": "success",
            "http_status": 200,
            "bytes": 12345,
            "sha256": "abc123",
            "url": "https://maps.googleapis.com/maps/api/streetview?pano=test_pano_123&key=test_key"
        }
        
        downloader = StreetViewDownloader(
            api_key="test_key",
            out_dir=tmp_path,
            dry_run=False
        )
        
        record = {
            "lat": 40.7128,
            "lng": -74.0060,
            "pano_id": "test_pano_123"
        }
        
        metadata = downloader.process_record(record, index=0)
        
        # Verify pano_id is preserved in metadata
        assert metadata["pano_id"] == "test_pano_123"
        # Verify download_image was called (process_record calls it)
        assert mock_download.called

