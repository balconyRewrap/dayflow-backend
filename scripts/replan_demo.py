#!/usr/bin/env python3
"""Prepare a fresh fictional account for the Android replan demo."""

import argparse
import secrets
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from api_demo import Client, DemoError, minute_mark


def prepare(client):
    zone = ZoneInfo("Europe/Berlin")
    now = datetime.now(zone)
    begin = max(
        minute_mark(now + timedelta(minutes=15)),
        now.replace(
            hour=5,
            minute=0,
            second=0,
            microsecond=0,
        ),
    )
    day = begin.date().isoformat()
    end_of_day = now.replace(hour=23, minute=0, second=0, microsecond=0)
    if begin + timedelta(minutes=185) >= end_of_day:
        raise DemoError("Start the same-day demo earlier in the day.")

    email = f"dayflow-replan-{secrets.token_hex(6)}@example.invalid"
    password = f"Demo-{secrets.token_urlsafe(18)}-9aA!"
    client.request(
        "POST",
        "/api/v1/auth/register",
        {
            "email": email,
            "password": password,
            "timezone": zone.key,
        },
    )
    _, tokens = client.request(
        "POST",
        "/api/v1/auth/login",
        {
            "email": email,
            "password": password,
        },
    )
    client.token = tokens["access"]
    client.request(
        "PUT",
        f"/api/v1/availability/{day}",
        {
            "free": [{"start": begin.isoformat(), "end": end_of_day.isoformat()}],
            "busy": [],
        },
    )
    client.request(
        "PUT",
        f"/api/v1/check-ins/{day}",
        {
            "energy": "low",
            "high_focus_minutes": 60,
        },
    )

    def offset(minutes):
        return begin + timedelta(minutes=minutes)

    blocks = []
    for title, start, duration, load, locked, deadline_days in (
        ("Семинар", 0, 30, "low", True, None),
        ("Подготовка к коллоквиуму", 30, 60, "high", False, 1),
        ("Повторить слова", 90, 15, "low", False, None),
        ("Прочитать главу", 105, 30, "medium", False, 3),
    ):
        fields = {}
        if deadline_days is not None:
            deadline = (begin + timedelta(days=deadline_days)).replace(
                hour=12, minute=0
            )
            fields["deadline"] = deadline.isoformat()
        _, task = client.request(
            "POST",
            "/api/v1/tasks",
            {
                "title": title,
                "estimate_minutes": duration,
                "load": load,
                "allow_split": False,
                **fields,
            },
        )
        blocks.append(
            {
                "task_id": task["id"],
                "start": offset(start).isoformat(),
                "end": offset(start + duration).isoformat(),
                "locked": locked,
            }
        )

    _, plan = client.request("GET", f"/api/v1/plans/{day}")
    _, proposal = client.request(
        "POST",
        f"/api/v1/plans/{day}/drafts",
        {"base_revision": plan["base_revision"], "blocks": blocks},
        {"Idempotency-Key": secrets.token_hex(16)},
    )
    client.request(
        "POST",
        f"/api/v1/proposals/{proposal['id']}/confirm",
        {
            "candidate_id": proposal["candidates"][0]["id"],
        },
        {"Idempotency-Key": secrets.token_hex(16)},
    )
    message = (
        f"Лабораторная затянулась. Я занят с {offset(30):%H:%M} до "
        f"{offset(105):%H:%M} и с {offset(185):%H:%M} до 23:00. "
        "Обнови доступность и перестрой остаток дня. "
        "Главное подготовиться к завтрашнему коллоквиуму целиком. "
        "Семинар оставь на месте."
    )
    return email, password, day, message


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default="http://127.0.0.1:8000")
    parser.add_argument("--ca-file")
    args = parser.parse_args()
    try:
        email, password, day, message = prepare(Client(args.base_url, args.ca_file))
    except DemoError as error:
        parser.exit(1, f"{error}\n")
    print(
        f"Demo login: {email}\nDemo password: {password}\nDate: {day}\nSay: {message}"
    )


if __name__ == "__main__":
    main()
