# Google Street View Location Finder & Downloader

A Python tool that finds GPS coordinates with Google Street View coverage and downloads images. Uses intelligent road-based search instead of random coordinates for faster, more accurate results.

## ⚠️ Legal Notice

**IMPORTANT**: This tool is designed for legitimate, limited use cases only. Google's Terms of Service prohibit:

- Bulk downloading or scraping of Street View imagery
- Rehosting or redistributing Street View images
- Using images without proper attribution

**You must comply with [Google Maps Platform Terms of Service](https://cloud.google.com/maps-platform/terms)** when using this tool.

## Features

- ✅ Finds only coordinates with actual Street View coverage (not random)
- ✅ Fast road-based search (checks roads/addresses, not every grid point)
- ✅ Downloads Street View images automatically
- ✅ Saves locations to CSV for reuse
- ✅ Handles small and large regions
- ✅ Rate limiting and error handling
- ✅ Parallel processing for speed

## Installation

### Step 1: Prerequisites

- **Python 3.8 or higher** - Check with: `python --version`
- **pip** - Python package manager (usually comes with Python)

### Step 2: Install Dependencies

**Option A: Using pip (Standard)**

```bash
pip install -r requirements.txt
```

**Option B: Using uv (Faster, Recommended)**

First install `uv` if you don't have it:
```bash
# Windows (PowerShell)
powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"

# Linux/Mac
curl -LsSf https://astral.sh/uv/install.sh | sh
```

Then install dependencies:
```bash
uv pip install -r requirements.txt
```

Or use uv's sync (if you have pyproject.toml):
```bash
uv sync
```

**Required packages:**
- `requests` - HTTP library for API calls
- `python-dotenv` - Load environment variables from .env file

### Step 3: Get Google Maps API Key

#### Detailed Step-by-Step Guide:

1. **Go to Google Cloud Console**
   - Visit: https://console.cloud.google.com/
   - Sign in with your Google account

2. **Create or Select a Project**
   - Click the project dropdown at the top
   - Click "New Project"
   - Enter project name (e.g., "Street View Downloader")
   - Click "Create"
   - Wait for project creation, then select it

3. **Enable Required APIs**
   - Go to: https://console.cloud.google.com/apis/library
   - Search for "**Street View Static API**" → Click "**Enable**"
   - Search for "**Geocoding API**" → Click "**Enable**"
   - (Optional) Search for "**Places API**" → Click "**Enable**" (for faster location finding)

4. **Create API Key**
   - Go to: https://console.cloud.google.com/apis/credentials
   - Click "**Create Credentials**" → "**API Key**"
   - Copy the API key (starts with `AIza...`)
   - **Important**: Don't close this page yet!

5. **Secure Your API Key (Recommended)**
   - Click on the API key you just created
   - Under "**API restrictions**":
     - Select "**Restrict key**"
     - Check only: "Street View Static API", "Geocoding API", "Places API"
     - Click "**Save**"

6. **Enable Billing** (Required even for free tier)
   - Go to: https://console.cloud.google.com/billing
   - Link a billing account (credit card required)
   - **Free tier**: $200/month credit (covers ~40,000 requests/month)

### Step 4: Configure API Key

**Create `.env` file in the project root:**

```bash
# Windows
echo GOOGLE_API_KEY=your_api_key_here > .env

# Linux/Mac
echo "GOOGLE_API_KEY=your_api_key_here" > .env
```

**Or manually create `.env` file:**
```env
GOOGLE_API_KEY=AIzaSyYourActualApiKeyHere
```

Replace `AIzaSyYourActualApiKeyHere` with your actual API key from Step 3.

## Usage

### Basic Command

Find Street View locations and download images:

```bash
python find_streetview_locations.py --region "monaco" --download-images --images-dir ./monaco_images
```

### Command Options

| Option | Description | Required | Default |
|--------|-------------|----------|---------|
| `--region "NAME"` | Region/country name (e.g., "Monaco", "USA", "Russia") | Yes | - |
| `--download-images` | Also download Street View images | No | No |
| `--images-dir PATH` | Directory to save images | No* | `streetview_images` |
| `--output FILE` | CSV file to save locations | No | `streetview_locations.csv` |
| `--spacing DEGREES` | Grid spacing (smaller = more thorough) | No | `0.01` |
| `--rate-limit RPS` | Requests per second | No | `1.0` |

\* Required if using `--download-images`

### Examples

**Example 1: Find and download images from Monaco**
```bash
python find_streetview_locations.py --region "monaco" --download-images --images-dir ./monaco_images
```

**Example 2: Find locations only (save to CSV, no download)**
```bash
python find_streetview_locations.py --region "USA" --output usa_locations.csv
```

**Example 3: Custom spacing for thorough search**
```bash
python find_streetview_locations.py --region "New York" --spacing 0.005 --download-images --images-dir ./nyc_images
```

**Example 4: Faster rate limit**
```bash
python find_streetview_locations.py --region "Russia" --rate-limit 2.0 --download-images --images-dir ./russia_images
```

## How It Works

1. **Geocodes the region** → Gets bounding box using Geocoding API
2. **Finds roads/addresses** → Uses reverse geocoding and Places API (fast method)
3. **Checks Street View coverage** → Only checks coordinates on roads (where Street View exists)
4. **Downloads images** → If `--download-images` is used, downloads all valid locations
5. **Saves to CSV** → Saves all locations with metadata for reuse

**Why this is fast:**
- Only checks roads/addresses (not random grid points)
- Street View only exists on roads, so this is much more efficient
- Parallel processing speeds up the checking

## Output

### Images

Saved as: `{index}_{lat}_{lng}_{heading}.jpg`

Example: `1_43.7237_7.4089_0.jpg`

### CSV File

Contains columns:
- `lat`, `lng` - Coordinates
- `pano_id` - Panorama ID
- `date` - Image date
- `status` - Always "OK" (only valid locations saved)
- `raw_metadata` - Full JSON metadata

## Supported Regions

Works with any region/country name:
- Countries: `"USA"`, `"Russia"`, `"Monaco"`, `"France"`, `"Japan"`, etc.
- Cities: `"New York"`, `"London"`, `"Tokyo"`, `"Paris"`, etc.
- States/Provinces: `"California"`, `"Ontario"`, etc.

The script automatically geocodes the region to get its bounding box.

## Troubleshooting

### "REQUEST_DENIED" Error

**Cause**: API key not authorized for Street View Static API

**Fix**:
1. Go to https://console.cloud.google.com/apis/library
2. Search "Street View Static API" → Click "Enable"
3. Go to https://console.cloud.google.com/apis/credentials
4. Click your API key → Check API restrictions
5. Ensure "Street View Static API" and "Geocoding API" are allowed
6. Enable billing: https://console.cloud.google.com/billing

### "API key not found" Error

**Fix**:
1. Create `.env` file in project root
2. Add: `GOOGLE_API_KEY=your_key_here`
3. Make sure the file is named exactly `.env` (not `.env.txt`)

### "No coordinates generated" or "0 locations found"

**Possible causes:**
- Region name not recognized (try different spelling)
- Very small region (script handles this automatically)
- API key issues

**Fix**: Try a different region name or check API key configuration

### Browser Works But Python Fails

**Why**: Browsers use different APIs/endpoints than REST API

**Fix**: Ensure API key has Street View Static API enabled (not just embedded maps)

## API Costs

- **Free Tier**: $200/month credit
- **Metadata API**: ~$5 per 1,000 requests
- **Image API**: ~$7 per 1,000 requests
- **Example**: Finding and downloading 100 images ≈ $1.20

Monitor usage: https://console.cloud.google.com/apis/dashboard

## Grid Spacing Guide

| Spacing | Distance | Use Case |
|---------|----------|----------|
| 0.1° | ~11 km | Very fast, country overview |
| 0.01° | ~1.1 km | Default, good balance |
| 0.005° | ~550 m | Cities, thorough search |
| 0.001° | ~110 m | Very detailed, expensive |

**Note**: The script uses a fast method that finds roads first, so actual spacing may vary.

## File Structure

```
scrapper/
├── find_streetview_locations.py  # Main script
├── streetview_downloader/        # Package (used internally)
├── .env                          # Your API key (create this)
├── .env.example                  # Template
├── requirements.txt              # Dependencies
├── README.md                     # This file
└── [region]_images/              # Downloaded images (created automatically)
```

## Quick Start

```bash
# 1. Install dependencies (choose one method)

# Using pip (standard):
pip install -r requirements.txt

# OR using uv (faster, recommended):
# First install uv if needed:
# Windows: powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
# Linux/Mac: curl -LsSf https://astral.sh/uv/install.sh | sh
uv pip install -r requirements.txt

# 2. Create .env file with your API key
echo GOOGLE_API_KEY=your_key_here > .env

# 3. Run the script
python find_streetview_locations.py --region "monaco" --download-images --images-dir ./monaco_images
```

## Attribution

**Google requires attribution** when displaying Street View images. The attribution text "© Google" is included in the CSV metadata.

You must include this attribution when:
- Displaying images on websites
- Using images in applications
- Sharing or publishing images

See: https://developers.google.com/maps/documentation/streetview/policies

## License

This tool is provided as-is for legitimate use cases. Users are responsible for compliance with Google's Terms of Service and applicable laws.

## Support Links

- **Google Maps Platform Terms**: https://cloud.google.com/maps-platform/terms
- **Street View API Docs**: https://developers.google.com/maps/documentation/streetview
- **API Pricing**: https://developers.google.com/maps/billing-and-pricing/pricing
- **Get API Key**: https://console.cloud.google.com/apis/credentials

## API Key Configuration Details

### Method 1: Using .env File (Recommended)

**Step 1: Create .env file**

In the project root directory, create a file named `.env` (not `.env.txt`):

```bash
# Windows (Command Prompt)
echo GOOGLE_API_KEY=your_api_key_here > .env

# Windows (PowerShell)
"GOOGLE_API_KEY=your_api_key_here" | Out-File -FilePath .env -Encoding utf8

# Linux/Mac
echo "GOOGLE_API_KEY=your_api_key_here" > .env
```

**Step 2: Edit .env file**

Open `.env` in a text editor and replace `your_api_key_here` with your actual API key:

```env
GOOGLE_API_KEY=AIzaSyYourActualApiKeyHere
```

**Important:**
- No spaces around the `=` sign
- No quotes around the key value
- The file must be named exactly `.env` (not `.env.txt` or `env.txt`)
- The file should be in the project root (same directory as `find_streetview_locations.py`)

**Step 3: Verify .env file**

```bash
# Windows
type .env

# Linux/Mac
cat .env
```

Should show: `GOOGLE_API_KEY=AIzaSy...` (your actual key)

### Method 2: Environment Variable

**Windows (Command Prompt):**
```cmd
set GOOGLE_API_KEY=AIzaSyYourActualApiKeyHere
python find_streetview_locations.py --region "monaco" --download-images --images-dir ./monaco_images
```

**Windows (PowerShell):**
```powershell
$env:GOOGLE_API_KEY="AIzaSyYourActualApiKeyHere"
python find_streetview_locations.py --region "monaco" --download-images --images-dir ./monaco_images
```

**Linux/Mac:**
```bash
export GOOGLE_API_KEY=AIzaSyYourActualApiKeyHere
python find_streetview_locations.py --region "monaco" --download-images --images-dir ./monaco_images
```

**Note:** Environment variables are session-specific. They disappear when you close the terminal. Use `.env` file for persistence.

### Method 3: Command Line Flag (Not Recommended)

You can pass the API key directly, but this is less secure:

```bash
python find_streetview_locations.py --region "monaco" --download-images --images-dir ./monaco_images --api-key AIzaSyYourActualApiKeyHere
```

**Security Warning:** Command line arguments may be visible in process lists. Use `.env` file instead.

### Verifying API Key Configuration

**Test if API key is loaded correctly:**

```bash
# Python test
python -c "from dotenv import load_dotenv; import os; load_dotenv(override=True); key = os.getenv('GOOGLE_API_KEY'); print('Key loaded:', 'Yes' if key and key.startswith('AIza') else 'No')"
```

Should output: `Key loaded: Yes`

**Test API key works:**

```bash
python -c "from dotenv import load_dotenv; import os; import requests; load_dotenv(override=True); key = os.getenv('GOOGLE_API_KEY'); r = requests.get('https://maps.googleapis.com/maps/api/streetview/metadata?location=40.7128,-74.0060&key=' + key); print('Status:', r.json().get('status'))"
```

Should output: `Status: OK` (if key is valid and APIs are enabled)

### Common API Key Issues

**Issue: "API key not found"**
- Check `.env` file exists in project root
- Check file is named exactly `.env` (not `.env.txt`)
- Check file contains: `GOOGLE_API_KEY=your_key` (no spaces, no quotes)
- Try: `load_dotenv(override=True)` in code (already implemented)

**Issue: "REQUEST_DENIED"**
- API key exists but Street View Static API not enabled
- Go to: https://console.cloud.google.com/apis/library
- Enable "Street View Static API" and "Geocoding API"
- Wait 1-2 minutes for changes to propagate

**Issue: "Invalid API key"**
- Key may be expired or revoked
- Create a new API key in Google Cloud Console
- Update `.env` file with new key

**Issue: "This API key is not authorized"**
- Check API restrictions on the key
- Go to: https://console.cloud.google.com/apis/credentials
- Click your API key → Ensure "Street View Static API" is in allowed list
- Or temporarily set to "Don't restrict key" for testing

**Issue: "Billing not enabled"**
- Even free tier requires billing account
- Go to: https://console.cloud.google.com/billing
- Link a billing account (credit card required)
- Free tier gives $200/month credit

### API Key Security Best Practices

1. **Never commit .env to git** (already in `.gitignore`)
2. **Use API restrictions** - Only allow needed APIs
3. **Use application restrictions** - Restrict by IP or referrer for production
4. **Rotate keys regularly** - Create new keys and revoke old ones
5. **Monitor usage** - Check https://console.cloud.google.com/apis/dashboard regularly
6. **Set up billing alerts** - Get notified before exceeding free tier

### Getting Your API Key

**Full step-by-step:**

1. Visit: https://console.cloud.google.com/
2. Sign in with Google account
3. Create new project (or select existing)
4. Go to: https://console.cloud.google.com/apis/library
5. Enable "Street View Static API"
6. Enable "Geocoding API"
7. Go to: https://console.cloud.google.com/apis/credentials
8. Click "Create Credentials" → "API Key"
9. Copy the key (starts with `AIza...`)
10. (Optional) Click key to restrict it
11. Paste into `.env` file: `GOOGLE_API_KEY=pasted_key_here`
12. Enable billing: https://console.cloud.google.com/billing

### API Key Format

Valid API keys:
- ✅ `AIzaSyAbCdEfGhIjKlMnOpQrStUvWxYz1234567`
- ✅ `AIzaSyXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXX`

Invalid formats:
- ❌ `GOOGLE_API_KEY=AIzaSy...` (don't include variable name in .env)
- ❌ `"AIzaSy..."` (no quotes needed)
- ❌ `AIzaSy... ` (no trailing spaces)
- ❌ ` AIzaSy...` (no leading spaces)

### Testing API Key Without Running Script

**Quick test:**

```bash
# Test metadata API
python -c "from dotenv import load_dotenv; import os; import requests; load_dotenv(override=True); key = os.getenv('GOOGLE_API_KEY'); print('Testing API key...'); r = requests.get('https://maps.googleapis.com/maps/api/streetview/metadata?location=40.7128,-74.0060&key=' + key); data = r.json(); print('Status:', data.get('status')); print('OK!' if data.get('status') == 'OK' else 'Error: ' + data.get('error_message', 'Unknown'))"
```

If successful, you'll see: `Status: OK` and `OK!`
