#!/usr/bin/env python3

import json
import os
import datetime
import argparse
from http.server import BaseHTTPRequestHandler, HTTPServer
import curses
import time

DATA_FILE = "timetracker.json"
HOURLY_RATE = 17.0


# ----------------------
# Data Layer
# ----------------------

def get_data_path():
    return os.path.abspath(DATA_FILE)


def load_data():
    if not os.path.exists(DATA_FILE):
        return {"sessions": []}
    with open(DATA_FILE, "r", encoding="utf-8") as f:
        return json.load(f)


def save_data(data):
    with open(DATA_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)


def now():
    return datetime.datetime.now()


# ----------------------
# Core Logic
# ----------------------

def get_active_session(data):
    for session in reversed(data["sessions"]):
        if session.get("end") is None:
            return session
    return None


def start_session():
    data = load_data()
    if get_active_session(data):
        return "Already running"

    data["sessions"].append({"start": now().isoformat(), "end": None})
    save_data(data)
    return "Started"


def stop_session():
    data = load_data()
    session = get_active_session(data)

    if session:
        session["end"] = now().isoformat()
        save_data(data)
        return "Stopped"

    return "No active session"


def add_time(minutes):
    data = load_data()
    end = now()
    start = end - datetime.timedelta(minutes=minutes)

    data["sessions"].append({
        "start": start.isoformat(),
        "end": end.isoformat()
    })

    save_data(data)
    return f"Added {minutes} min"


def calculate_summary(period="day"):
    """Calculate tracked time for the current day, ISO week, or month.

    An active session is included up to the current moment, so the TUI
    and earnings update while the timer is running.
    """
    data = load_data()
    now_dt = now()
    total = datetime.timedelta()

    for session in data["sessions"]:
        start = datetime.datetime.fromisoformat(session["start"])
        end = (
            datetime.datetime.fromisoformat(session["end"])
            if session.get("end")
            else now_dt
        )

        if period == "day" and start.date() != now_dt.date():
            continue

        if period == "week":
            if start.isocalendar()[:2] != now_dt.isocalendar()[:2]:
                continue

        if period == "month":
            if (start.year, start.month) != (now_dt.year, now_dt.month):
                continue

        total += (end - start)

    return total


def calculate_earnings(td):
    hours = td.total_seconds() / 3600
    return hours * HOURLY_RATE


def format_money(amount):
    # German number formatting, e.g. 1.234,56 €
    return f"{amount:,.2f} €".replace(",", "X").replace(".", ",").replace("X", ".")


# ----------------------
# README update
# ----------------------

def generate_readme():
    data = load_data()
    monthly = {}

    for session in data["sessions"]:
        if not session.get("end"):
            continue

        start = datetime.datetime.fromisoformat(session["start"])
        end = datetime.datetime.fromisoformat(session["end"])

        key = start.strftime("%Y-%m")
        monthly.setdefault(key, datetime.timedelta())
        monthly[key] += (end - start)

    sorted_months = sorted(monthly.items())

    lines = []
    lines.append("# ⏱ Work Time Tracker\n")
    lines.append(f"Hourly rate: {format_money(HOURLY_RATE)}\n")
    lines.append("## 📊 Monthly Summary\n")

    for month, td in sorted_months:
        hours = td.total_seconds() / 3600
        earnings = calculate_earnings(td)
        readable = datetime.datetime.strptime(month, "%Y-%m").strftime("%B %Y")
        lines.append(
            f"- {readable}: {hours:.1f} hours — {format_money(earnings)}"
        )

    lines.append("\n## 📈 Chart\n")
    lines.append("```mermaid")
    lines.append("pie")
    lines.append("    title Work Time per Month")

    for month, td in sorted_months:
        hours = td.total_seconds() / 3600
        label = datetime.datetime.strptime(month, "%Y-%m").strftime("%b %Y")
        lines.append(f'    "{label}" : {hours:.1f}')

    lines.append("```")

    with open("README.md", "w", encoding="utf-8") as f:
        f.write("\n".join(lines))

    print("README updated")


# ----------------------
# TUI
# ----------------------

def format_td(td):
    seconds = int(td.total_seconds())
    h = seconds // 3600
    m = (seconds % 3600) // 60
    s = seconds % 60
    return f"{h:02}:{m:02}:{s:02}"


def tui(stdscr):
    curses.curs_set(0)
    stdscr.nodelay(True)

    input_mode = False
    input_buffer = ""

    while True:
        stdscr.erase()
        data = load_data()
        active = get_active_session(data)

        day = calculate_summary("day")
        week = calculate_summary("week")
        month = calculate_summary("month")

        # Header
        stdscr.addstr(1, 2, "⏱ Minimal Time Tracker", curses.A_BOLD)

        # Status
        if active:
            start = datetime.datetime.fromisoformat(active["start"])
            running_for = now() - start
            stdscr.addstr(3, 2, "Status: RUNNING", curses.A_BOLD)
            stdscr.addstr(4, 4, f"Running: {format_td(running_for)}")
        else:
            stdscr.addstr(3, 2, "Status: STOPPED")

        # Time and estimated earnings
        stdscr.addstr(
            6, 2,
            f"Today : {format_td(day)}    |    {format_money(calculate_earnings(day))}"
        )
        stdscr.addstr(
            7, 2,
            f"Week  : {format_td(week)}    |    {format_money(calculate_earnings(week))}"
        )
        stdscr.addstr(
            8, 2,
            f"Month : {format_td(month)}    |    {format_money(calculate_earnings(month))}"
        )

        # Controls
        stdscr.addstr(10, 2, "Controls:")
        stdscr.addstr(11, 4, "s = start   e = stop   a = add time")
        stdscr.addstr(12, 4, "q = quit")

        # Input mode
        if input_mode:
            stdscr.addstr(14, 2, f"Add minutes: {input_buffer}_")
        else:
            stdscr.addstr(14, 2, "Press 'a' to add custom minutes")

        # File path and hourly rate
        stdscr.addstr(16, 2, f"Hourly rate: {format_money(HOURLY_RATE)}")
        stdscr.addstr(17, 2, f"Data: {get_data_path()}")

        stdscr.refresh()

        try:
            key = stdscr.getch()
        except curses.error:
            key = -1

        if key == -1:
            time.sleep(0.2)
            continue

        if input_mode:
            if key in (10, 13):  # Enter
                if input_buffer.isdigit():
                    add_time(int(input_buffer))
                input_buffer = ""
                input_mode = False
            elif key == 27:  # ESC
                input_mode = False
                input_buffer = ""
            elif key in (8, 127, curses.KEY_BACKSPACE):
                input_buffer = input_buffer[:-1]
            elif 0 <= key <= 255 and chr(key).isdigit():
                input_buffer += chr(key)
            continue

        if key == ord("q"):
            break
        elif key == ord("s"):
            start_session()
        elif key == ord("e"):
            stop_session()
        elif key == ord("a"):
            input_mode = True


# ----------------------
# API
# ----------------------

class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path.startswith("/sessions"):
            self._send_json(load_data())
        else:
            self.send_response(404)
            self.end_headers()

    def do_POST(self):
        if self.path == "/start":
            self._send_json({"status": start_session().lower()})
        elif self.path == "/stop":
            self._send_json({"status": stop_session().lower()})
        else:
            self.send_response(404)
            self.end_headers()

    def _send_json(self, data):
        self.send_response(200)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.end_headers()
        self.wfile.write(json.dumps(data).encode("utf-8"))


def run_server(port=8000):
    server = HTTPServer(("0.0.0.0", port), Handler)
    print(f"API running on http://localhost:{port}")
    server.serve_forever()


# ----------------------
# CLI
# ----------------------

def main():
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="cmd")

    sub.add_parser("start")
    sub.add_parser("stop")
    sub.add_parser("readme")

    add_cmd = sub.add_parser("add")
    add_cmd.add_argument("minutes", type=int)

    sub.add_parser("day")
    sub.add_parser("week")
    sub.add_parser("month")

    sub.add_parser("serve")
    sub.add_parser("tui")

    args = parser.parse_args()

    if args.cmd == "start":
        print(start_session())
    elif args.cmd == "stop":
        print(stop_session())
    elif args.cmd == "add":
        print(add_time(args.minutes))
    elif args.cmd == "day":
        print(format_td(calculate_summary("day")))
    elif args.cmd == "week":
        print(format_td(calculate_summary("week")))
    elif args.cmd == "month":
        print(format_td(calculate_summary("month")))
    elif args.cmd == "serve":
        run_server()
    elif args.cmd == "tui":
        curses.wrapper(tui)
    elif args.cmd == "readme":
        generate_readme()
    else:
        parser.print_help()


if __name__ == "__main__":
    main()
