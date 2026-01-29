"""
Check court availability at Heming Tennis & Padel via matchi.se.

Usage examples:
    python availability.py --sport tennis --indoor
    python availability.py --sport padel --days mon,wed,fri --time 17:00-20:00 --weeks 2
    python availability.py --sport tennis --outdoor --days sat,sun
"""

import argparse
import re
import sys
from datetime import date, timedelta

from bs4 import BeautifulSoup

from login import BASE_URL, create_session

FACILITY_ID = "2144"
SCHEDULE_URL = f"{BASE_URL}/book/schedule"

SPORT_IDS = {
    "tennis": "1",
    "padel": "5",
}

DAY_ABBREVS = {
    "mon": 0, "tue": 1, "wed": 2, "thu": 3,
    "fri": 4, "sat": 5, "sun": 6,
}

DAY_SHORT_NAMES = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]


def parse_args(argv=None):
    parser = argparse.ArgumentParser(
        description="Check court availability at Heming Tennis & Padel"
    )
    parser.add_argument(
        "--sport", required=True, choices=["tennis", "padel"],
        help="Sport type: tennis or padel",
    )
    indoor_group = parser.add_mutually_exclusive_group()
    indoor_group.add_argument(
        "--indoor", action="store_true", default=False,
        help="Only show indoor courts",
    )
    indoor_group.add_argument(
        "--outdoor", action="store_true", default=False,
        help="Only show outdoor courts",
    )
    parser.add_argument(
        "--days", type=str, default=None,
        help="Comma-separated day names, e.g. mon,wed,fri (default: all days)",
    )
    parser.add_argument(
        "--time", type=str, default=None, dest="time_range",
        help="Time range, e.g. 17:00-20:00 (default: all hours)",
    )
    parser.add_argument(
        "--weeks", type=int, default=1,
        help="Number of weeks ahead to scan (default: 1)",
    )
    return parser.parse_args(argv)


def build_date_list(weeks, day_filter=None):
    """Return a list of dates from tomorrow through `weeks` weeks ahead,
    optionally filtered to specific weekdays."""
    today = date.today()
    start = today + timedelta(days=1)
    end = today + timedelta(weeks=weeks)
    dates = []
    current = start
    while current <= end:
        if day_filter is None or current.weekday() in day_filter:
            dates.append(current)
        current += timedelta(days=1)
    return dates


def parse_time_range(time_str):
    """Parse a time range string like '17:00-20:00' into (start_hour, end_hour)."""
    parts = time_str.split("-")
    if len(parts) != 2:
        raise ValueError(f"Invalid time range: {time_str}")
    start_h = int(parts[0].split(":")[0])
    end_h = int(parts[1].split(":")[0])
    return start_h, end_h


def fetch_schedule(session, query_date, sport, indoor=None):
    """Fetch the schedule HTML for a given date and sport.

    Returns a list of dicts: {court, hour, slotid}
    for each free slot found.  Court name and hour are extracted from the
    title attribute of each free slot cell, which has the format:
        Ledig<br>COURT_NAME<br> HH:MM - HH:MM
    """
    params = {
        "facilityId": FACILITY_ID,
        "date": query_date.strftime("%Y-%m-%d"),
        "sport": SPORT_IDS[sport],
        "week": "",
        "year": "",
    }
    if indoor is True:
        params["indoor"] = "true"
    elif indoor is False:
        params["indoor"] = "false"

    resp = session.get(SCHEDULE_URL, params=params)
    resp.raise_for_status()

    soup = BeautifulSoup(resp.text, "html.parser")

    # Find all free slot cells and extract info from their title attribute
    free_slots = []
    for td in soup.find_all("td", class_="free"):
        title = td.get("title", "")
        if not title:
            continue

        # Title format: "Ledig<br>COURT_NAME<br> HH:MM - HH:MM"
        match = re.search(r"<br>\s*(.+?)\s*<br>\s*(\d{2}):(\d{2})\s*-\s*(\d{2}):(\d{2})", title)
        if not match:
            continue

        court_name = match.group(1).strip()
        start_hour = int(match.group(2))

        free_slots.append({
            "court": court_name,
            "hour": start_hour,
            "slotid": td.get("slotid", ""),
        })

    return free_slots


def format_indoor_label(indoor_flag):
    if indoor_flag is True:
        return "Indoor"
    elif indoor_flag is False:
        return "Outdoor"
    return "Indoor & Outdoor"


def check_availability(argv=None):
    args = parse_args(argv)

    # Parse day filter
    day_filter = None
    if args.days:
        day_filter = set()
        for d in args.days.lower().split(","):
            d = d.strip()
            if d not in DAY_ABBREVS:
                print(f"Unknown day: {d}", file=sys.stderr)
                sys.exit(1)
            day_filter.add(DAY_ABBREVS[d])

    # Parse time filter
    time_start, time_end = None, None
    if args.time_range:
        time_start, time_end = parse_time_range(args.time_range)

    # Determine indoor flag
    indoor = None
    if args.indoor:
        indoor = True
    elif args.outdoor:
        indoor = False

    # Build date list
    dates = build_date_list(args.weeks, day_filter)
    if not dates:
        print("No dates match the given filters.")
        return

    # Log in
    session = create_session()

    # Print header
    sport_label = args.sport.capitalize()
    indoor_label = format_indoor_label(indoor)
    print(f"\nHeming Tennis & Padel — {sport_label} {indoor_label}")

    # Build filter description
    filter_parts = []
    if day_filter is not None:
        day_names = [DAY_SHORT_NAMES[d] for d in sorted(day_filter)]
        filter_parts.append("/".join(day_names))
    if time_start is not None:
        filter_parts.append(f"{time_start:02d}:00\u2013{time_end:02d}:00")
    if filter_parts:
        print(f"Schedule filter: {' '.join(filter_parts)}")

    print()

    # Fetch and display availability for each date
    for query_date in dates:
        day_label = query_date.strftime("%a %b %d")
        free_slots = fetch_schedule(session, query_date, args.sport, indoor)

        # Filter by time range
        if time_start is not None:
            free_slots = [
                s for s in free_slots
                if s["hour"] is not None and time_start <= s["hour"] < time_end
            ]

        if not free_slots:
            print(f"{day_label}         (no availability)")
            continue

        # Group by hour
        slots_by_hour = {}
        for s in free_slots:
            h = s["hour"]
            if h not in slots_by_hour:
                slots_by_hour[h] = []
            slots_by_hour[h].append(s["court"])

        # Determine which hours to show
        if time_start is not None:
            display_hours = range(time_start, time_end)
        else:
            display_hours = sorted(slots_by_hour.keys())

        for hour in display_hours:
            courts = slots_by_hour.get(hour)
            if courts:
                courts_str = ", ".join(courts)
                print(f"{day_label}  {hour:02d}:00  {courts_str}")
            else:
                print(f"{day_label}  {hour:02d}:00  (no availability)")


if __name__ == "__main__":
    try:
        check_availability()
    except KeyboardInterrupt:
        print("\nAborted.")
        sys.exit(130)
    except Exception as e:
        print(f"Error: {e}", file=sys.stderr)
        sys.exit(1)
