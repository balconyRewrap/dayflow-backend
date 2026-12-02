#!/usr/bin/env python3
"""Run a fictional-account API walkthrough against a DayFlow backend."""

from __future__ import annotations

import argparse
import json
import secrets
import ssl
import sys
import urllib.error
import urllib.request
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo


class DemoError(RuntimeError):
    pass


class Client:
    def __init__(self, base_url: str, ca_file: str | None):
        self.base_url = base_url.rstrip("/")
        self.context = ssl.create_default_context(cafile=ca_file)
        self.token: str | None = None

    def request(self, method: str, path: str, payload=None, headers=None):
        body = None if payload is None else json.dumps(payload).encode("utf-8")
        request_headers = {"Accept": "application/json"}
        if body is not None:
            request_headers["Content-Type"] = "application/json"
        if self.token:
            request_headers["Authorization"] = f"Bearer {self.token}"
        request_headers.update(headers or {})
        request = urllib.request.Request(
            f"{self.base_url}{path}", data=body, headers=request_headers, method=method
        )
        try:
            with urllib.request.urlopen(
                request, context=self.context, timeout=20
            ) as response:
                raw = response.read()
                return response.status, json.loads(raw) if raw else None
        except urllib.error.HTTPError as error:
            raw = error.read()
            code = "unknown"
            try:
                detail = json.loads(raw)
                if isinstance(detail, dict):
                    code = str(detail.get("code", "unknown"))
            except (UnicodeDecodeError, json.JSONDecodeError):
                pass
            raise DemoError(f"{method} {path}: HTTP {error.code} ({code})") from None
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as error:
            reason = getattr(error, "reason", error)
            raise DemoError(
                f"{method} {path}: request failed ({type(reason).__name__})"
            ) from None


def step(name: str, operation):
    result = operation()
    print(f"[ok] {name}")
    return result


def minute_mark(value: datetime) -> datetime:
    return value.replace(second=0, microsecond=0) + timedelta(
        minutes=(5 - value.minute % 5) % 5
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--base-url",
        default="http://127.0.0.1:8000",
        help="Backend origin (default: %(default)s)",
    )
    parser.add_argument("--ca-file", help="Optional PEM CA bundle for local HTTPS")
    parser.add_argument(
        "--expect-provider-disabled",
        action="store_true",
        help="Opt in to external processing and assert generation fails with HTTP 503; run only when server provider keys are unset.",
    )
    args = parser.parse_args()
    client = Client(args.base_url, args.ca_file)
    timezone = ZoneInfo("Europe/Berlin")
    now = datetime.now(timezone)
    day = now.date().isoformat()
    suffix = secrets.token_hex(8)
    email = f"dayflow-demo-{suffix}@example.invalid"
    password = f"Demo-{secrets.token_urlsafe(24)}-9aA!"

    step(
        "register isolated fictional account",
        lambda: client.request(
            "POST",
            "/api/v1/auth/register",
            {"email": email, "password": password, "timezone": "Europe/Berlin"},
        ),
    )
    _, tokens = step(
        "sign in and keep access token in memory",
        lambda: client.request(
            "POST", "/api/v1/auth/login", {"email": email, "password": password}
        ),
    )
    client.token = tokens["access"]

    task_ids = []
    for title in ("Demo: read a chapter", "Demo: solve practice problems"):
        _, task = step(
            f"capture task: {title}",
            lambda title=title: client.request(
                "POST",
                "/api/v1/tasks",
                {
                    "title": title,
                    "description": "Fictional API walkthrough data.",
                    "subject": "Demo course",
                    "activity_type": "reading" if "chapter" in title else "practice",
                    "priority": "normal",
                    "load": "medium",
                    "estimate_minutes": 25,
                    "remaining_minutes": 25,
                    "allow_split": False,
                },
            ),
        )
        task_ids.append(task["id"])

    first = minute_mark(now + timedelta(minutes=15))
    second = first + timedelta(minutes=45)
    free_start = first - timedelta(minutes=5)
    free_end = second + timedelta(minutes=35)
    window = {"start": free_start.isoformat(), "end": free_end.isoformat()}
    step(
        "confirm availability and energy check-in",
        lambda: (
            client.request(
                "PUT", f"/api/v1/availability/{day}", {"free": [window], "busy": []}
            ),
            client.request(
                "PUT",
                f"/api/v1/check-ins/{day}",
                {
                    "energy": "normal",
                    "high_focus_minutes": 60,
                    "note": "Fictional demo input.",
                },
            ),
        ),
    )

    _, account = step(
        "read current planning revision", lambda: client.request("GET", "/api/v1/me")
    )
    blocks = [
        {
            "task_id": task_ids[0],
            "start": first.isoformat(),
            "end": (first + timedelta(minutes=25)).isoformat(),
        },
        {
            "task_id": task_ids[1],
            "start": second.isoformat(),
            "end": (second + timedelta(minutes=25)).isoformat(),
        },
    ]
    _, proposal = step(
        "create manual schedule proposal",
        lambda: client.request(
            "POST",
            f"/api/v1/plans/{day}/drafts",
            {"base_revision": account["planning_revision"], "blocks": blocks},
            {"Idempotency-Key": secrets.token_urlsafe(18)},
        ),
    )
    candidate_id = proposal["candidates"][0]["id"]
    _, plan = step(
        "confirm the selected plan",
        lambda: client.request(
            "POST",
            f"/api/v1/proposals/{proposal['id']}/confirm",
            {
                "candidate_id": candidate_id,
                "accept_changes": False,
                "late_task_ids": [],
            },
            {"Idempotency-Key": secrets.token_urlsafe(18)},
        ),
    )
    first_block = next(
        block for block in plan["blocks"] if block["task_id"] == task_ids[0]
    )
    second_block = next(
        block for block in plan["blocks"] if block["task_id"] == task_ids[1]
    )

    step(
        "record explicitly self-reported completed study actuals",
        lambda: client.request(
            "POST",
            "/api/v1/sessions/self-reports",
            {
                "task_id": task_ids[0],
                "plan_id": plan["id"],
                "block_id": first_block["id"],
                "active_minutes": 22,
                "outcome": "task_completed",
                "remaining_minutes": 0,
                "work_date": day,
            },
            {"Idempotency-Key": secrets.token_urlsafe(18)},
        ),
    )
    step(
        "read current plan and briefing data",
        lambda: client.request("GET", f"/api/v1/plans/{day}"),
    )
    step(
        "read morning briefing DTO",
        lambda: client.request("GET", f"/api/v1/briefing/{day}"),
    )

    _, current_account = step(
        "read revision before manual replan",
        lambda: client.request("GET", "/api/v1/me"),
    )
    moved_start = datetime.fromisoformat(second_block["start"]) + timedelta(minutes=10)
    moved_end = datetime.fromisoformat(second_block["end"]) + timedelta(minutes=10)
    _, revised_proposal = step(
        "propose manual replan after actuals",
        lambda: client.request(
            "POST",
            f"/api/v1/plans/{day}/drafts",
            {
                "base_revision": current_account["planning_revision"],
                "blocks": [
                    {
                        "id": second_block["id"],
                        "task_id": task_ids[1],
                        "start": moved_start.isoformat(),
                        "end": moved_end.isoformat(),
                    }
                ],
            },
            {"Idempotency-Key": secrets.token_urlsafe(18)},
        ),
    )
    step(
        "confirm revised plan",
        lambda: client.request(
            "POST",
            f"/api/v1/proposals/{revised_proposal['id']}/confirm",
            {
                "candidate_id": revised_proposal["candidates"][0]["id"],
                "accept_changes": False,
                "late_task_ids": [],
            },
            {"Idempotency-Key": secrets.token_urlsafe(18)},
        ),
    )

    if args.expect_provider_disabled:
        step(
            "explicitly acknowledge external processing for the opt-in provider-off check",
            lambda: client.request(
                "PATCH", "/api/v1/me", {"provider_processing_acknowledged": True}
            ),
        )
        _, current_account = step(
            "read final planning revision", lambda: client.request("GET", "/api/v1/me")
        )
        try:
            client.request(
                "POST",
                "/api/v1/plans/generate",
                {"date": day, "base_revision": current_account["planning_revision"]},
            )
        except DemoError as error:
            if "HTTP 503" not in str(error):
                raise
            print(
                "[ok] provider-disabled generation returned HTTP 503; manual plan remains usable"
            )
        else:
            raise DemoError(
                "Provider-off assertion failed: generation returned successfully"
            )

    print(
        f"Demo complete for an isolated fictional account ({email}); no password or token was printed."
    )
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (DemoError, KeyError, StopIteration) as error:
        print(f"Demo failed: {error}", file=sys.stderr)
        raise SystemExit(1) from None
