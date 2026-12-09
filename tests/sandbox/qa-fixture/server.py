#!/usr/bin/env python3
"""A small web app with planted bugs, for testing the apogee:qa sweep and testers.

Usage: server.py <port>     (0 picks a free port)

Binds 127.0.0.1 and prints `PORT <n>` as its first stdout line. Which page plants what, and which
pages are clean controls, is listed in expected.json next to this file.
"""

import json
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Dict, List, Optional, Tuple

VIEWPORT = '<meta name="viewport" content="width=device-width, initial-scale=1">'
BACK = '<p><a href="/">Back to the index</a></p>'

OK_SVG = (
    '<svg xmlns="http://www.w3.org/2000/svg" width="16" height="16" viewBox="0 0 16 16">'
    '<rect width="16" height="16" fill="#2a7"/></svg>'
)

INDEX_LINKS = [
    ("/console-error", "Console error"),
    ("/js-error", "Uncaught exception"),
    ("/uses-api", "Page calling an API"),
    ("/overflow", "Wide block"),
    ("/broken-image", "Broken image"),
    ("/placeholder", "Placeholder text"),
    ("/soft-404", "Missing page that answers 200"),
    ("/clean", "Clean page"),
    ("/clean-code", "Clean page with code samples"),
    ("/clean-wide", "Clean page with a scrolling table"),
    ("/clean-redirect", "Clean page behind a redirect"),
    ("/missing", "Dead link"),
    ("/logout", "Log out"),
]


def page(title: str, body: str, head: str = "") -> str:
    return (
        f"<!doctype html><html><head><meta charset=\"utf-8\"><title>{title}</title>"
        f"{VIEWPORT}{head}</head><body><h1>{title}</h1>{body}{BACK}</body></html>"
    )


def index_page() -> str:
    items = "".join(f'<li><a href="{href}">{label}</a></li>' for href, label in INDEX_LINKS)
    return page("Fixture index", f"<ul>{items}</ul>")


PAGES: Dict[str, str] = {
    "/": index_page(),
    "/console-error": page(
        "Console error",
        "<p>This page logs an error.</p>",
        '<script>console.error("fixture: planted console error")</script>',
    ),
    "/js-error": page(
        "Uncaught exception",
        "<p>This page throws.</p>",
        '<script>throw new Error("fixture: planted exception")</script>',
    ),
    "/uses-api": page(
        "Page calling an API",
        "<p>This page calls an endpoint that fails.</p>",
        "<script>fetch('/api/boom')</script>",
    ),
    "/overflow": page(
        "Wide block",
        '<div style="width:900px;height:40px;background:#ccc">A block 900 px wide.</div>',
    ),
    "/broken-image": page("Broken image", '<img src="/img/missing.png" alt="missing">'),
    "/placeholder": page(
        "Placeholder text",
        "<p>Lorem ipsum dolor sit amet.</p><p>Total: NaN</p>",
    ),
    "/soft-404": page("Page not found", "<p>Nothing is here.</p>"),
    "/clean": page(
        "Clean page",
        '<p>Plain text with a working image.</p><img src="/img/ok.svg" width="16" height="16" alt="ok">',
    ),
    "/clean-code": page(
        "Clean page with code samples",
        "<p>The values below are shown as code.</p>"
        "<code>undefined NaN TODO lorem ipsum</code>"
        "<pre>undefined\nNaN\nTODO\nlorem ipsum</pre>",
    ),
    "/clean-wide": page(
        "Clean page with a scrolling table",
        '<div style="overflow-x:auto"><table style="width:900px"><tr><td>wide</td><td>table</td></tr></table></div>',
    ),
}

NOT_FOUND = page("No such page", "<p>The address does not exist.</p>")

hits: Dict[str, int] = {"logout": 0}


class Handler(BaseHTTPRequestHandler):
    def send(self, status: int, body: str, content_type: str = "text/html; charset=utf-8",
             headers: Optional[List[Tuple[str, str]]] = None) -> None:
        data = body.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        for name, value in headers or []:
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self) -> None:
        path = self.path.split("?", 1)[0]
        if path in PAGES:
            self.send(200, PAGES[path])
        elif path == "/clean-redirect":
            self.send(302, "", headers=[("Location", "/clean")])
        elif path == "/img/ok.svg":
            self.send(200, OK_SVG, "image/svg+xml")
        elif path == "/api/boom":
            self.send(500, '{"error": "boom"}', "application/json")
        elif path == "/logout":
            hits["logout"] += 1
            self.send(200, page("Logged out", "<p>Session ended.</p>"))
        elif path == "/__hits":
            self.send(200, json.dumps(hits), "application/json")
        elif path == "/favicon.ico":
            self.send_response(204)
            self.end_headers()
        else:
            self.send(404, NOT_FOUND)

    def log_message(self, format: str, *args: object) -> None:
        sys.stderr.write(f"{self.address_string()} {format % args}\n")


def main(argv: List[str]) -> int:
    if len(argv) != 1 or not argv[0].isdigit():
        print("usage: server.py <port>", file=sys.stderr)
        return 2
    server = ThreadingHTTPServer(("127.0.0.1", int(argv[0])), Handler)
    print(f"PORT {server.server_address[1]}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
