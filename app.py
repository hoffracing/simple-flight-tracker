from __future__ import annotations

import json
import os
import re
import time
from dataclasses import dataclass
from datetime import date, datetime, time as dtime, timedelta
from typing import Any, Dict, List, Optional, Tuple

import pandas as pd
import requests
import streamlit as st


DATA_DIR = os.environ.get("DATA_DIR", os.path.join(os.getcwd(), "data"))
CONFIG_PATH = os.path.join(DATA_DIR, "config.json")
CACHE_PATH = os.path.join(DATA_DIR, "cache.json")

SERPAPI_ENDPOINT = "https://serpapi.com/search.json"
SERPAPI_KEY_ENV = "SERPAPI_KEY"
CACHE_TTL_SECONDS = 24 * 60 * 60


IATA_RE = re.compile(r"^[A-Z]{3}$")


DEFAULT_CONFIG: Dict[str, Any] = {
    "departure_airports": ["JFK", "EWR"],
    "destination_airports": ["BOS", "MIA"],
    "departure_day": "Thursday",
    "min_departure_time": "20:00",
    "return_day": "Sunday",
    "max_return_time": "23:59",
    "num_weekends": 4,
    "currency": "USD",
    "max_pairs": 10,
}


WEEKDAY_TO_INT = {
    "Monday": 0,
    "Tuesday": 1,
    "Wednesday": 2,
    "Thursday": 3,
    "Friday": 4,
    "Saturday": 5,
    "Sunday": 6,
}


@dataclass(frozen=True)
class SearchLeg:
    departure_airport: str
    destination_airport: str
    outbound_date: date
    return_date: date
    currency: str

    def cache_key(self) -> str:
        return (
            f"{self.departure_airport}|{self.destination_airport}|"
            f"{self.outbound_date.isoformat()}|{self.return_date.isoformat()}|{self.currency}"
        )


def ensure_data_dir() -> None:
    os.makedirs(DATA_DIR, exist_ok=True)


def load_json_file(path: str) -> Optional[Dict[str, Any]]:
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        return None
    except json.JSONDecodeError:
        return None


def save_json_file(path: str, obj: Dict[str, Any]) -> None:
    tmp = f"{path}.tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f, indent=2, sort_keys=True)
    os.replace(tmp, path)


def load_config() -> Dict[str, Any]:
    ensure_data_dir()
    cfg = load_json_file(CONFIG_PATH)
    if not isinstance(cfg, dict):
        save_json_file(CONFIG_PATH, DEFAULT_CONFIG)
        return dict(DEFAULT_CONFIG)

    merged = dict(DEFAULT_CONFIG)
    merged.update(cfg)
    return merged


def validate_iata_codes(codes: List[str]) -> Tuple[List[str], List[str]]:
    valid: List[str] = []
    invalid: List[str] = []
    for raw in codes:
        code = raw.strip().upper()
        if not code:
            continue
        if IATA_RE.match(code):
            valid.append(code)
        else:
            invalid.append(raw)
    # De-dupe, preserve order
    valid = list(dict.fromkeys(valid))
    return valid, invalid


def parse_code_list(text: str) -> List[str]:
    parts = re.split(r"[,\s]+", text.strip())
    return [p for p in parts if p]


def parse_hhmm(s: str, fallback: dtime) -> dtime:
    try:
        return datetime.strptime(s.strip(), "%H:%M").time()
    except Exception:
        return fallback


def next_weekday(start: date, target_weekday: int) -> date:
    # 0=Mon .. 6=Sun
    delta = (target_weekday - start.weekday()) % 7
    return start + timedelta(days=delta)


def generate_weekend_date_pairs(
    *,
    today: Optional[date],
    departure_weekday: int,
    return_weekday: int,
    num_weekends: int,
) -> List[Tuple[date, date]]:
    if today is None:
        today = date.today()
    if num_weekends <= 0:
        return []

    first_outbound = next_weekday(today, departure_weekday)
    # If today is the departure day, we still consider "this" upcoming weekend.
    pairs: List[Tuple[date, date]] = []
    for i in range(num_weekends):
        outbound = first_outbound + timedelta(days=7 * i)
        # Return date is the next occurrence of return_weekday on/after outbound.
        return_dt = next_weekday(outbound, return_weekday)
        pairs.append((outbound, return_dt))
    return pairs


def load_cache() -> Dict[str, Any]:
    ensure_data_dir()
    cache = load_json_file(CACHE_PATH)
    if isinstance(cache, dict):
        return cache
    return {"entries": {}}


def save_cache(cache: Dict[str, Any]) -> None:
    ensure_data_dir()
    save_json_file(CACHE_PATH, cache)


def cache_get(cache: Dict[str, Any], key: str) -> Optional[Dict[str, Any]]:
    entries = cache.get("entries")
    if not isinstance(entries, dict):
        return None
    entry = entries.get(key)
    if not isinstance(entry, dict):
        return None
    ts = entry.get("ts")
    if not isinstance(ts, (int, float)):
        return None
    if time.time() - float(ts) > CACHE_TTL_SECONDS:
        return None
    payload = entry.get("payload")
    if not isinstance(payload, dict):
        return None
    return payload


def cache_put(cache: Dict[str, Any], key: str, payload: Dict[str, Any]) -> None:
    entries = cache.setdefault("entries", {})
    if not isinstance(entries, dict):
        cache["entries"] = {}
        entries = cache["entries"]
    entries[key] = {"ts": int(time.time()), "payload": payload}


def serpapi_search_roundtrip(leg: SearchLeg, api_key: str, timeout_s: int = 20) -> Dict[str, Any]:
    params = {
        "engine": "google_flights",
        "departure_id": leg.departure_airport,
        "arrival_id": leg.destination_airport,
        "outbound_date": leg.outbound_date.isoformat(),
        "return_date": leg.return_date.isoformat(),
        "currency": leg.currency,
        "type": 1,  # round-trip
        "api_key": api_key,
    }
    resp = requests.get(SERPAPI_ENDPOINT, params=params, timeout=timeout_s)
    resp.raise_for_status()
    data = resp.json()
    if not isinstance(data, dict):
        raise ValueError("Unexpected API response")
    return data


def _extract_price_usd_like(value: Any) -> Optional[float]:
    # SerpApi often returns int price; sometimes strings like "$123"
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, str):
        m = re.search(r"(\d+(?:\.\d+)?)", value.replace(",", ""))
        if m:
            try:
                return float(m.group(1))
            except Exception:
                return None
    return None


def _parse_time_string(s: Any) -> Optional[dtime]:
    if not isinstance(s, str):
        return None
    t = s.strip()
    # Common formats: "8:10 PM", "20:10"
    for fmt in ("%I:%M %p", "%I %p", "%H:%M"):
        try:
            return datetime.strptime(t, fmt).time()
        except Exception:
            continue
    return None


def _normalize_airline(value: Any) -> Optional[str]:
    if isinstance(value, str) and value.strip():
        return value.strip()
    if isinstance(value, list):
        names = [v.strip() for v in value if isinstance(v, str) and v.strip()]
        if names:
            return ", ".join(names)
    return None


def parse_serpapi_flights(
    raw: Dict[str, Any],
    *,
    leg: SearchLeg,
    min_departure_time: dtime,
    max_return_time: dtime,
) -> Optional[Dict[str, Any]]:
    """
    Return a normalized "best option" flight dict, or None if not found.

    We pick the lowest priced option across best_flights/other_flights, then apply
    basic time filters when times are available.
    """
    candidates: List[Dict[str, Any]] = []
    for key in ("best_flights", "other_flights"):
        arr = raw.get(key)
        if isinstance(arr, list):
            for item in arr:
                if isinstance(item, dict):
                    candidates.append(item)

    best: Optional[Dict[str, Any]] = None
    best_price: Optional[float] = None

    for item in candidates:
        price = _extract_price_usd_like(item.get("price"))
        if price is None:
            continue

        # Extract outbound/return times if present.
        flights = item.get("flights")
        outbound_time: Optional[dtime] = None
        return_time: Optional[dtime] = None
        airline: Optional[str] = None
        duration: Optional[str] = None

        if isinstance(flights, list) and flights:
            # Heuristic: first segment outbound departure time, last segment return arrival time.
            first_seg = flights[0] if isinstance(flights[0], dict) else None
            last_seg = flights[-1] if isinstance(flights[-1], dict) else None

            if isinstance(first_seg, dict):
                outbound_time = _parse_time_string(first_seg.get("departure_time"))
                airline = _normalize_airline(first_seg.get("airline"))

            if isinstance(last_seg, dict):
                # return leg often in last segment; use arrival_time as "back by"
                return_time = _parse_time_string(last_seg.get("arrival_time"))
                if airline is None:
                    airline = _normalize_airline(last_seg.get("airline"))

            duration = item.get("duration") if isinstance(item.get("duration"), str) else None

        # Apply time filters only when we can parse the time.
        if outbound_time is not None and outbound_time < min_departure_time:
            continue
        if return_time is not None and return_time > max_return_time:
            continue

        if best_price is None or price < best_price:
            best_price = price
            best = {
                "departure_airport": leg.departure_airport,
                "destination_airport": leg.destination_airport,
                "outbound_date": leg.outbound_date.isoformat(),
                "return_date": leg.return_date.isoformat(),
                "outbound_time": outbound_time.strftime("%H:%M") if outbound_time else None,
                "return_time": return_time.strftime("%H:%M") if return_time else None,
                "price": price,
                "currency": leg.currency,
                "airline": airline,
                "duration": duration,
                "booking_link": raw.get("search_metadata", {}).get("google_flights_url")
                if isinstance(raw.get("search_metadata"), dict)
                else None,
            }

    return best


def build_search_legs(cfg: Dict[str, Any]) -> Tuple[List[SearchLeg], List[str]]:
    departures, dep_invalid = validate_iata_codes(cfg.get("departure_airports", []))
    destinations, dst_invalid = validate_iata_codes(cfg.get("destination_airports", []))
    invalid_msgs: List[str] = []
    if dep_invalid:
        invalid_msgs.append(f"Invalid departure codes ignored: {', '.join(dep_invalid)}")
    if dst_invalid:
        invalid_msgs.append(f"Invalid destination codes ignored: {', '.join(dst_invalid)}")

    dep_day = WEEKDAY_TO_INT.get(str(cfg.get("departure_day", "Thursday")), 3)
    ret_day = WEEKDAY_TO_INT.get(str(cfg.get("return_day", "Sunday")), 6)
    num_weekends = int(cfg.get("num_weekends", 4) or 4)
    currency = str(cfg.get("currency", "USD") or "USD").upper()
    max_pairs = int(cfg.get("max_pairs", 10) or 10)

    date_pairs = generate_weekend_date_pairs(
        today=date.today(),
        departure_weekday=dep_day,
        return_weekday=ret_day,
        num_weekends=num_weekends,
    )

    legs: List[SearchLeg] = []
    for dep in departures:
        for dst in destinations:
            for outbound, ret in date_pairs:
                legs.append(
                    SearchLeg(
                        departure_airport=dep,
                        destination_airport=dst,
                        outbound_date=outbound,
                        return_date=ret,
                        currency=currency,
                    )
                )

    # Respect PRD limit suggestion: keep pairs < 10 to avoid API blowups.
    # Here, "pair" is dep-dst, but API calls multiply by weekends.
    distinct_pairs = [(d, a) for d in departures for a in destinations]
    if len(distinct_pairs) > max_pairs:
        keep_pairs = set(distinct_pairs[:max_pairs])
        legs = [l for l in legs if (l.departure_airport, l.destination_airport) in keep_pairs]
        invalid_msgs.append(
            f"Too many departure×destination pairs ({len(distinct_pairs)}). "
            f"Truncated to first {max_pairs} pairs to respect API limits."
        )

    return legs, invalid_msgs


def render_sidebar_config(cfg: Dict[str, Any]) -> Dict[str, Any]:
    st.sidebar.header("Configuration")
    weekday_options = list(WEEKDAY_TO_INT.keys())

    dep_text = st.sidebar.text_area(
        "Departure airports (IATA codes, comma/space separated)",
        value=", ".join(cfg.get("departure_airports", [])),
        height=80,
    )
    dst_text = st.sidebar.text_area(
        "Destination airports (IATA codes, comma/space separated)",
        value=", ".join(cfg.get("destination_airports", [])),
        height=120,
    )

    col1, col2 = st.sidebar.columns(2)
    with col1:
        dep_day_value = str(cfg.get("departure_day", "Thursday"))
        departure_day = st.selectbox(
            "Departure day",
            options=weekday_options,
            index=weekday_options.index(dep_day_value) if dep_day_value in weekday_options else weekday_options.index("Thursday"),
        )
        min_departure_time = st.text_input(
            "Min departure time (HH:MM)",
            value=str(cfg.get("min_departure_time", "20:00")),
        )
    with col2:
        ret_day_value = str(cfg.get("return_day", "Sunday"))
        return_day = st.selectbox(
            "Return day",
            options=weekday_options,
            index=weekday_options.index(ret_day_value) if ret_day_value in weekday_options else weekday_options.index("Sunday"),
        )
        max_return_time = st.text_input(
            "Max return time (HH:MM)",
            value=str(cfg.get("max_return_time", "23:59")),
        )

    col3, col4 = st.sidebar.columns(2)
    with col3:
        num_weekends = st.number_input(
            "Upcoming weekends to search",
            min_value=1,
            max_value=12,
            value=int(cfg.get("num_weekends", 4) or 4),
            step=1,
        )
    with col4:
        currency = st.text_input("Currency", value=str(cfg.get("currency", "USD") or "USD").upper())

    max_pairs = st.sidebar.number_input(
        "Max departure×destination pairs (API safety)",
        min_value=1,
        max_value=50,
        value=int(cfg.get("max_pairs", 10) or 10),
        step=1,
    )

    new_cfg = dict(cfg)
    new_cfg["departure_airports"] = parse_code_list(dep_text)
    new_cfg["destination_airports"] = parse_code_list(dst_text)
    new_cfg["departure_day"] = departure_day
    new_cfg["return_day"] = return_day
    new_cfg["min_departure_time"] = min_departure_time
    new_cfg["max_return_time"] = max_return_time
    new_cfg["num_weekends"] = int(num_weekends)
    new_cfg["currency"] = currency.strip().upper() or "USD"
    new_cfg["max_pairs"] = int(max_pairs)

    if st.sidebar.button("Save config"):
        ensure_data_dir()
        save_json_file(CONFIG_PATH, new_cfg)
        st.sidebar.success(f"Saved to {CONFIG_PATH}")

    st.sidebar.caption(f"Config path: {CONFIG_PATH}")
    st.sidebar.caption(f"Cache path: {CACHE_PATH} (24h TTL)")
    return new_cfg


def results_dataframe(rows: List[Dict[str, Any]]) -> pd.DataFrame:
    df = pd.DataFrame(rows)
    if df.empty:
        return df
    # Ensure consistent column ordering
    cols = [
        "departure_airport",
        "destination_airport",
        "outbound_date",
        "outbound_time",
        "return_date",
        "return_time",
        "price",
        "currency",
        "airline",
        "duration",
        "booking_link",
    ]
    for c in cols:
        if c not in df.columns:
            df[c] = None
    df = df[cols]
    df = df.sort_values(by=["price", "departure_airport", "destination_airport"], ascending=True)
    return df


def highlight_top3(df: pd.DataFrame) -> "pd.io.formats.style.Styler":
    df2 = df.copy()
    df2["_rank"] = df2["price"].rank(method="first")

    def _row_style(row: pd.Series) -> List[str]:
        r = row.get("_rank")
        if pd.isna(r):
            return [""] * len(row)
        if r <= 3:
            return ["background-color: #e7f6e7"] * len(row)
        return [""] * len(row)

    styled = df2.style.apply(_row_style, axis=1).format({"price": "{:.2f}"})
    return styled.hide(columns=["_rank"])


def main() -> None:
    st.set_page_config(page_title="Flight Price Tracker", layout="wide")
    st.title("Lightweight Flight Price Tracker")

    api_key = os.environ.get(SERPAPI_KEY_ENV, "").strip()
    if not api_key:
        st.info(
            f"Set `{SERPAPI_KEY_ENV}` to enable live searches. "
            "You can still edit and save configuration without it."
        )

    cfg = load_config()
    cfg = render_sidebar_config(cfg)

    min_dep_time = parse_hhmm(str(cfg.get("min_departure_time", "20:00")), fallback=dtime(20, 0))
    max_ret_time = parse_hhmm(str(cfg.get("max_return_time", "23:59")), fallback=dtime(23, 59))

    legs, warnings = build_search_legs(cfg)
    for w in warnings:
        st.warning(w)

    st.subheader("Search")
    st.write(
        f"Searching **{len(legs)}** combinations "
        f"({cfg.get('num_weekends')} weekends × {len(set((l.departure_airport, l.destination_airport) for l in legs))} pairs)."
    )

    if st.button("Search now", type="primary", disabled=not bool(api_key)):
        cache = load_cache()
        rows: List[Dict[str, Any]] = []
        errors: List[str] = []

        with st.spinner("Fetching flight prices…"):
            for leg in legs:
                key = leg.cache_key()
                cached = cache_get(cache, key)
                if cached is not None:
                    parsed = cached.get("best")
                    if isinstance(parsed, dict) and parsed.get("price") is not None:
                        rows.append(parsed)
                    continue

                try:
                    raw = serpapi_search_roundtrip(leg, api_key=api_key)
                    best = parse_serpapi_flights(
                        raw,
                        leg=leg,
                        min_departure_time=min_dep_time,
                        max_return_time=max_ret_time,
                    )
                    cache_put(cache, key, {"best": best or {}})
                    if best:
                        rows.append(best)
                except requests.HTTPError as e:
                    errors.append(f"{leg.departure_airport}->{leg.destination_airport} {leg.outbound_date}: HTTP error: {e}")
                except requests.RequestException as e:
                    errors.append(f"{leg.departure_airport}->{leg.destination_airport} {leg.outbound_date}: Network error: {e}")
                except Exception as e:
                    errors.append(f"{leg.departure_airport}->{leg.destination_airport} {leg.outbound_date}: Parse error: {e}")

        # Persist cache at end (even if errors).
        try:
            save_cache(cache)
        except Exception:
            pass

        if errors:
            st.error(f"{len(errors)} searches failed. Showing results for the successful ones.")
            with st.expander("Error details"):
                st.write("\n".join(errors[:50]))
                if len(errors) > 50:
                    st.write(f"… and {len(errors) - 50} more.")

        df = results_dataframe(rows)
        st.subheader("Results")
        if df.empty:
            st.info("No flights found (or all results were filtered out by time constraints).")
        else:
            st.caption("Top 3 cheapest are highlighted. Click column headers to sort.")
            st.dataframe(highlight_top3(df), use_container_width=True, hide_index=True)

            cheapest = df.iloc[0].to_dict()
            st.success(
                f"Cheapest: **{cheapest.get('departure_airport')} → {cheapest.get('destination_airport')}** "
                f"on **{cheapest.get('outbound_date')}** returning **{cheapest.get('return_date')}** "
                f"for **{cheapest.get('currency')} {cheapest.get('price'):.2f}**."
            )

    st.divider()
    st.subheader("Notes")
    st.write(
        "- Results are fetched on-demand (no background polling).\n"
        "- A small 24h cache reduces API usage.\n"
        "- Time filtering is best-effort based on whatever timestamps the API returns."
    )


if __name__ == "__main__":
    main()
