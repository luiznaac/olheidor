"""Acceptance-only stub for the two VTEX catalog search endpoints.

Serves the recorded Muffato and Festval search payloads under `/<slug>/api/catalog_system/pub/products/search`
with `_from`/`_to` paging, the `resources` header the adapter reads, `fq=C:/<ids>/` category filtering and the
category tree at `/<slug>/api/catalog_system/pub/category/tree/10`. Stdlib only; prints no logs.
"""

from __future__ import annotations

import http.server
import json
import pathlib
import re
import sys
import urllib.parse
from typing import Any

_ROOT = pathlib.Path(__file__).resolve().parents[3]
_PAYLOADS = _ROOT / "backend" / "tests" / "payloads" / "vtex"
_STORES = {"muffato": "muffato_search.json", "festval": "festval_search.json"}
_SEARCH_PATH = "/api/catalog_system/pub/products/search"
_CATEGORY_TREE_PATH = "/api/catalog_system/pub/category/tree/10"
_CATEGORY_FILTER = re.compile(r"^C:/(\d+(?:/\d+)*)/$")
_DEFAULT_PAGE_SIZE = 50


class _Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        parsed = urllib.parse.urlsplit(self.path)
        if parsed.path == "/health":
            self._json(200, {"ok": True}, {})
            return
        parts = parsed.path.strip("/").split("/")
        if len(parts) >= 2 and parts[0] in _STORES:
            route = "/" + "/".join(parts[1:])
            if route == _SEARCH_PATH:
                self._search(parts[0], parsed.query)
                return
            if route == _CATEGORY_TREE_PATH:
                self._tree(parts[0])
                return
        self._json(404, {"error": "not found"}, {})

    def _tree(self, slug: str) -> None:
        nodes, _ = _category_tree(self._products(slug))
        self._json(200, nodes, {})

    def _search(self, slug: str, query: str) -> None:
        products = self._products(slug)
        params = urllib.parse.parse_qs(query)
        fq = params.get("fq", [None])[0]
        if fq is not None:
            products = _filter_products(products, fq)
        start = int(params.get("_from", ["0"])[0])
        end = int(params.get("_to", [str(start + _DEFAULT_PAGE_SIZE - 1)])[0])
        page = products[start : end + 1]
        if page:
            resources = f"{start}-{start + len(page) - 1}/{len(products)}"
        else:
            resources = f"*/{len(products)}"
        self._json(206, page, {"resources": resources})

    def _products(self, slug: str) -> list[dict[str, Any]]:
        base_url = f"http://127.0.0.1:{self.server.server_port}/{slug}"
        text = (_PAYLOADS / _STORES[slug]).read_text(encoding="utf-8").replace("__BASE_URL__", base_url)
        return json.loads(text)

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


def _category_tree(products: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], dict[tuple[int, ...], tuple[str, ...]]]:
    root: dict[str, dict[str, Any]] = {}
    for product in products:
        for raw in product.get("categories") or []:
            if not isinstance(raw, str):
                continue
            node = root
            for name in (part.strip() for part in raw.strip("/").split("/")):
                if name:
                    node = node.setdefault(name, {})
    paths: dict[tuple[int, ...], tuple[str, ...]] = {}
    nodes = _render_tree(root, (), (), paths, [0])
    return nodes, paths


def _render_tree(
    children: dict[str, dict[str, Any]],
    parent_ids: tuple[int, ...],
    parent_names: tuple[str, ...],
    paths: dict[tuple[int, ...], tuple[str, ...]],
    counter: list[int],
) -> list[dict[str, Any]]:
    nodes: list[dict[str, Any]] = []
    for name, grandchildren in children.items():
        counter[0] += 1
        node_id = counter[0]
        ids = (*parent_ids, node_id)
        names = (*parent_names, name)
        paths[ids] = names
        nodes.append(
            {
                "id": node_id,
                "name": name,
                "children": _render_tree(grandchildren, ids, names, paths, counter),
            }
        )
    return nodes


def _filter_products(products: list[dict[str, Any]], fq: str) -> list[dict[str, Any]]:
    match = _CATEGORY_FILTER.fullmatch(fq)
    if match is None:
        return []
    _, paths = _category_tree(products)
    wanted = paths.get(tuple(int(part) for part in match.group(1).split("/")))
    if wanted is None:
        return []
    filtered: list[dict[str, Any]] = []
    for product in products:
        for raw in product.get("categories") or []:
            if not isinstance(raw, str):
                continue
            names = tuple(part.strip() for part in raw.strip("/").split("/") if part.strip())
            if names[: len(wanted)] == wanted:
                filtered.append(product)
                break
    return filtered


def main() -> None:
    port = int(sys.argv[1])
    server = http.server.ThreadingHTTPServer(("127.0.0.1", port), _Handler)
    server.serve_forever()


if __name__ == "__main__":
    main()
