from __future__ import annotations

import sys
from http.server import BaseHTTPRequestHandler
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from api._shared import (  # noqa: E402
    compute_series,
    handle_options,
    parse_household_payload,
    parse_series_options,
    read_json_body,
    send_calculation_error,
    send_json,
)


class handler(BaseHTTPRequestHandler):  # noqa: N801
    def do_OPTIONS(self) -> None:  # noqa: N802
        handle_options(self)

    def do_POST(self) -> None:  # noqa: N802
        try:
            payload = read_json_body(self)
            result = compute_series(
                parse_household_payload(payload),
                **parse_series_options(payload),
            )
        except Exception as exc:  # noqa: BLE001
            send_calculation_error(self, exc)
            return
        send_json(self, result, cache_control="no-store")
