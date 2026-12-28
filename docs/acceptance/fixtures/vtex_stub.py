"""Acceptance-only stub for the two VTEX catalog search endpoints.

Serves the recorded Muffato and Festval search payloads under `/<slug>/api/catalog_system/pub/products/search`
with `_from`/`_to` paging and the `resources` header the adapter reads. Stdlib only; prints no logs.
"""

from __future__ import annotations

import http.server
import json
import pathlib
import sys
import urllib.parse

_ROOT = pathlib.Path(__file__).resolve().parents[3]
_PAYLOADS = _ROOT / "backend" / "tests" / "payloads" / "vtex"
_STORES = {"muffato": "muffato_search.json", "festval": "festval_search.json"}
_SEARCH_PATH = "/api/catalog_system/pub/products/search"
_DEFAULT_PAGE_SIZE = 50


class _Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        parsed = urllib.parse.urlsplit(self.path)
        if parsed.path == "/health":
            self._json(200, {"ok": True}, {})
            return
        parts = parsed.path.strip("/").split("/")
        if (
            len(parts) >= 2
            and parts[0] in _STORES
            and "/" + "/".join(parts[1:]) == _SEARCH_PATH
        ):
            self._search(parts[0], parsed.query)
            return
        self._json(404, {"error": "not found"}, {})

    def _search(self, slug: str, query: str) -> None:
        base_url = f"http://127.0.0.1:{self.server.server_port}/{slug}"
        text = (_PAYLOADS / _STORES[slug]).read_text(encoding="utf-8").replace("__BASE_URL__", base_url)
        products = json.loads(text)
        params = urllib.parse.parse_qs(query)
        start = int(params.get("_from", ["0"])[0])
        end = int(params.get("_to", [str(start + _DEFAULT_PAGE_SIZE - 1)])[0])
        page = products[start : end + 1]
        if page:
            resources = f"{start}-{start + len(page) - 1}/{len(products)}"
        else:
            resources = f"*/{len(products)}"
        self._json(206, page, {"resources": resources})

    def _json(self, status: int, body: object, headers: dict[str, str]) -> None:
        data = json.dumps(body).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        for name, value in headers.items():
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, format: str, *args: object) -> None:
        return


def main() -> None:
    port = int(sys.argv[1])
    server = http.server.ThreadingHTTPServer(("127.0.0.1", port), _Handler)
    server.serve_forever()


if __name__ == "__main__":
    main()
