Product Requirements Document (PRD): Lightweight Flight Price Tracker App
1. Product Overview
1.1 Description
The Flight Price Tracker is a simple, self-contained web application designed to monitor and display the cheapest available flights for user-defined weekend getaways. It focuses on optimizing for the lowest prices within a specific availability window: departures every Thursday after 8:00 PM, with returns by Sunday (flexible end time, but assuming before midnight for simplicity). The app allows users to customize departure airports, destination lists, and timing parameters via a user-friendly web UI. It runs entirely within a Docker container, emphasizing minimal resource usage, no external dependencies beyond a flight API key, and straightforward deployment.
As an expert in lightweight applications, the design prioritizes simplicity: Python-based backend and UI, minimal libraries, and on-demand queries to avoid unnecessary polling or storage. No user authentication, databases, or complex scheduling—everything is config-driven and ephemeral except for saved user preferences in a local JSON file.
1.2 Scope

In Scope: Customizable search parameters (departures, destinations, timing), real-time cheapest flight display for upcoming weekends, Dockerized deployment, web UI for configuration and results viewing.
Out of Scope: Automated alerts (e.g., email/SMS), historical price tracking, multi-user support, booking integration, advanced filters (e.g., airlines, layovers), or mobile responsiveness (desktop-first UI).

1.3 Key Assumptions

Users have access to a free or low-cost flight API key (e.g., SerpApi for Google Flights, with 250 free searches/month).
The app is for personal use; API rate limits are respected to avoid bans.
Flight data is fetched on-demand via UI interactions to keep it lightweight—no background jobs.
Users run the Docker container locally or on a simple server (e.g., VPS).
Time zones are handled based on departure airport (default to UTC if unspecified).

1.4 Constraints

Keep footprint small: Docker image < 500MB, runtime memory < 256MB.
No paid services required beyond optional API subscription if free tier is exceeded.
Support for one-way or round-trip searches, but optimized for round-trips (Thursday out, Sunday back).
Handle API errors gracefully (e.g., display "No data available" instead of crashing).

2. Target Audience and Use Cases
2.1 Target Users

Individuals who travel frequently for short weekend trips and want to snag cheap deals.
Tech-savvy users comfortable with Docker and basic config (e.g., setting API keys via environment variables).
Budget-conscious travelers prioritizing price over other factors like comfort or direct flights.

2.2 User Personas

Persona 1: Weekend Wanderer - A 30-year-old professional who wants quick getaways from their home city (e.g., NYC) to beaches or cities (e.g., Miami, Boston). They check the app weekly for deals.
Persona 2: Custom Planner - A user who tweaks destinations seasonally (e.g., add ski spots in winter) and adjusts timing (e.g., Friday departures if work allows).

2.3 Use Cases

Configure Preferences: User launches the app, navigates to config page, adds departure airports (e.g., JFK, EWR), destinations (e.g., MIA, BOS), and tweaks timing (e.g., departure after 8:00 PM Thursday, return before 11:59 PM Sunday).
Search for Deals: User selects "Search Now" to fetch cheapest flights for the next 4 weekends, displayed in a sorted table by price.
View Results: App shows flight details (price, dates, times, airline) for each departure-destination pair, highlighting the absolute cheapest.
Update Config: User edits lists or timing, saves, and re-searches without restarting the container.

3. Goals and Success Metrics
3.1 Business/Product Goals

Provide a zero-cost (beyond API) tool for finding cheap weekend flights.
Ensure ease of setup: Docker pull and run in <5 minutes.
Optimize for price: Always sort and highlight lowest fares.

3.2 Technical Goals

Lightweight: Use minimal libraries (e.g., Streamlit for UI, requests for API calls).
Customizable: All params editable via UI, stored in a local JSON file inside the container.
Reliable: Graceful handling of API failures, no data persistence beyond config.

3.3 Success Metrics

User can complete a full config-search-view cycle in <2 minutes.
App responds to searches in <10 seconds (API-dependent).
Docker image builds successfully with <10 dependencies.

4. Functional Requirements
4.1 Core Features

Configuration Management:
UI form to input/edit:
Departure airports: List of IATA codes (e.g., ["JFK", "EWR"]).
Destination airports: List of IATA codes (e.g., ["MIA", "BOS", "LAX"]).
Timing: Departure day (default: Thursday), min departure time (default: 20:00), return day (default: Sunday), max return time (default: 23:59).
Number of upcoming weekends to search (default: 4).
Currency (default: USD).

Save config to config.json in the container's working directory.
Load config on app start.

Flight Search:
On button click, generate search dates: For each upcoming weekend (e.g., next Thursday to Sunday, then the one after).
For each departure-destination pair and date pair:
Call flight API to get round-trip prices.
Filter for departures after min time and returns before max time.

Collect results, sort by price ascending.
Handle multi-departures/destinations by iterating (but limit to <10 pairs to respect API limits).

Results Display:
Table view: Columns for Departure Airport, Destination, Outbound Date/Time, Return Date/Time, Price, Airline, Duration, Booking Link (if API provides).
Highlight top 3 cheapest overall.
Error messages if no flights found or API limit reached.

API Integration:
Use SerpApi Google Flights API (or similar; configurable via env var).
Endpoint: GET /search?engine=google_flights with params like departure_id, arrival_id, outbound_date, return_date, currency=USD, type=1 (round-trip).
Parse JSON response for best_flights or other_flights, extract lowest price and details.
Require API key via Docker env var (e.g., SERPAPI_KEY).


4.2 Non-Functional Requirements

Performance: Searches should complete in <30 seconds for 5 destinations x 4 weekends.
Security: No sensitive data stored; API key via env only.
Accessibility: Basic WCAG compliance (e.g., alt text for icons, keyboard nav).
Logging: Minimal console logs for errors.

5. User Interface and Experience
5.1 UI Framework

Use Streamlit: Python library for quick web apps, no HTML/JS needed. Install via pip.

5.2 Screens/Pages

Home/Dashboard:
Sidebar: Config editor (forms for lists, timings).
Main: "Search Now" button, results table (pandas DataFrame rendered via Streamlit).
Example: Multi-select for airports, time pickers for min/max times.

Results View:
Interactive table: Sortable by price, filterable by destination.
Visuals: Simple price badges (e.g., green for < $200).


5.3 UX Principles

Intuitive: Default configs pre-filled for quick start.
Feedback: Spinner during API calls, success/error toasts.
Customizable: All fields editable; save button persists changes.

6. Technical Architecture
6.1 Tech Stack

Language: Python 3.10+ (lightweight, versatile).
Libraries:
Streamlit: For UI and app server.
Requests: For API calls.
Pandas: For data manipulation and table display.
JSON: Built-in for config storage.

Data Storage: Simple JSON file (config.json) mounted as volume in Docker for persistence.
API: SerpApi Google Flights (free tier sufficient for personal use; fallback to others like Skyscanner if approved).

6.2 System Components

App Entry: app.py - Loads config, renders UI, handles searches.
Search Logic: Function to generate date pairs (use datetime lib), loop over pairs, call API, aggregate results into DataFrame.
Error Handling: Try-except for API failures, fallback to cached/mock data if needed (but keep minimal).

6.3 Development Guidelines

Code Structure: Single file (app.py) for simplicity; modular functions for search/config.
Testing: Manual unit tests for date generation and API parsing.
Dependencies: Defined in requirements.txt: streamlit, requests, pandas.

7. Deployment and Operations
7.1 Dockerization

Dockerfile:textFROM python:3.10-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app.py .
VOLUME /app/data  # For config.json persistence
CMD ["streamlit", "run", "app.py", "--server.port=8501"]
Build/Run: docker build -t flight-tracker . then docker run -p 8501:8501 -v $(pwd)/data:/app/data -e SERPAPI_KEY=yourkey flight-tracker.
Expose port 8501 for UI access via browser (localhost:8501).

7.2 Maintenance

Updates: Rebuild Docker on code changes.
Monitoring: None; rely on console logs.
Scaling: Not needed; single-user.

8. Risks and Mitigations

API Availability: Free tiers have limits—mitigate by caching results for 24h in JSON.
Data Accuracy: Flights change—note in UI that prices are real-time but subject to change.
Legal: Ensure API terms allow personal use; no commercial distribution.
Edge Cases: No flights found—display friendly message; invalid airports—validate IATA codes via simple list or API check.

9. Timeline and Milestones (High-Level)

Week 1: Research APIs, prototype search logic.
Week 2: Build UI and config handling.
Week 3: Dockerize, test end-to-end.
Week 4: Refine, document.
