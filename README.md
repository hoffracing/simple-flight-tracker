## Lightweight Flight Price Tracker (Streamlit + SerpApi)

This is a small, self-contained web app that searches for the **cheapest weekend round-trip flights** for your configured departure airports and destinations.

### Requirements

- **SerpApi key** for Google Flights (`SERPAPI_KEY`)
- Docker (recommended) or Python 3.10+

### Run with Docker

Build:

```bash
docker build -t flight-tracker .
```

Run (persists config/cache in `./data`):

```bash
mkdir -p data
docker run --rm -p 8501:8501 \
  -v "$(pwd)/data:/app/data" \
  -e SERPAPI_KEY="your_key_here" \
  flight-tracker
```

Open `http://localhost:8501`.

### Run locally (without Docker)

```bash
python -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
export SERPAPI_KEY="your_key_here"
streamlit run app.py
```

### Configuration and persistence

- **Config file**: `data/config.json`
- **Cache file** (24h TTL): `data/cache.json`

You can edit the config in the sidebar and click **Save config**.

### Notes

- Searches are **on-demand** (no background polling).
- If you configure too many departure×destination pairs, the app will **truncate** to the configured maximum to respect API limits.
