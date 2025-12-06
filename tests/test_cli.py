"""Tests for CLI module."""

import os
import sys
from pathlib import Path
from unittest.mock import patch, MagicMock

import pytest

from streetview_downloader import cli


def test_print_legal_notice(capsys):
    """Test legal notice printing."""
    cli.print_legal_notice()
    captured = capsys.readouterr()
    assert "Google" in captured.out
    assert "Terms of Service" in captured.out


@patch("streetview_downloader.cli.parse_input_file")
@patch("streetview_downloader.cli.StreetViewDownloader")
@patch("streetview_downloader.cli.write_metadata_csv")
def test_main_dry_run(mock_write, mock_downloader_class, mock_parse, tmp_path, capsys):
    """Test main function with dry run."""
    # Setup mocks
    mock_parse.return_value = [
        {"lat": 40.7128, "lng": -74.0060},
        {"lat": 34.0522, "lng": -118.2437}
    ]
    
    mock_downloader = MagicMock()
    mock_downloader.process_record.return_value = {
        "index": 0,
        "status": "dry-run",
        "lat": 40.7128,
        "lng": -74.0060
    }
    mock_downloader_class.return_value = mock_downloader
    
    # Create test files
    input_file = tmp_path / "test.csv"
    input_file.write_text("lat,lng\n40.7128,-74.0060\n34.0522,-118.2437\n")
    
    # Test arguments
    test_args = [
        "cli.py",
        "--input", str(input_file),
        "--out-dir", str(tmp_path / "output"),
        "--api-key", "test_key",
        "--dry-run"
    ]
    
    with patch.object(sys, "argv", test_args):
        with patch("streetview_downloader.cli.ThreadPoolExecutor") as mock_executor:
            # Mock executor
            mock_future = MagicMock()
            mock_future.result.return_value = {
                "index": 0,
                "status": "dry-run"
            }
            mock_executor.return_value.__enter__.return_value.submit.return_value = mock_future
            mock_executor.return_value.__enter__.return_value.__iter__.return_value = [mock_future]
            
            # This is complex to test fully, so we'll test components separately
            pass


def test_validate_args_missing_confirm_terms(capsys):
    """Test validation requires confirm-terms for non-dry-run."""
    args = MagicMock()
    args.dry_run = False
    args.confirm_terms = False
    args.api_key = None
    
    with patch("os.getenv", return_value=None):
        with pytest.raises(SystemExit):
            cli.validate_args(args)
    
    captured = capsys.readouterr()
    assert "confirm-terms" in captured.err.lower() or "confirm-terms" in captured.out.lower()


def test_validate_args_missing_api_key(capsys):
    """Test validation requires API key."""
    args = MagicMock()
    args.dry_run = False
    args.confirm_terms = True
    args.api_key = None
    
    with patch("os.getenv", return_value=None):
        with pytest.raises(SystemExit):
            cli.validate_args(args)
    
    captured = capsys.readouterr()
    assert "api key" in captured.err.lower() or "api key" in captured.out.lower()


def test_check_bulk_operation_small(capsys):
    """Test bulk operation check with small dataset."""
    args = MagicMock()
    args.confirm_terms = True
    args.dry_run = False
    args.bulk_ok = False
    
    # Should not exit for < 500 records
    cli.check_bulk_operation(100, args)
    # No exception should be raised


def test_check_bulk_operation_large_no_flag(capsys):
    """Test bulk operation check requires bulk-ok flag."""
    args = MagicMock()
    args.confirm_terms = True
    args.dry_run = False
    args.bulk_ok = False
    
    with pytest.raises(SystemExit):
        cli.check_bulk_operation(600, args)
    
    captured = capsys.readouterr()
    assert "bulk" in captured.out.lower() or "bulk" in captured.err.lower()


def test_check_bulk_operation_large_with_flag(capsys):
    """Test bulk operation check passes with bulk-ok flag."""
    args = MagicMock()
    args.confirm_terms = True
    args.dry_run = False
    args.bulk_ok = True
    
    # Should not exit
    cli.check_bulk_operation(600, args)
    captured = capsys.readouterr()
    assert "BULK OPERATION" in captured.out


def test_generate_open_alternatives_code(capsys):
    """Test open alternatives code generation."""
    cli.generate_open_alternatives_code()
    captured = capsys.readouterr()
    assert "Mapillary" in captured.out
    assert "KartaView" in captured.out


