"""``unrenewed-web``: run the website with uvicorn."""

from __future__ import annotations

import argparse
import os

import uvicorn

from unrenewed.buildinfo import build_info


def main() -> None:
    parser = argparse.ArgumentParser(prog="unrenewed-web", description="Run the Unrenewed site")
    parser.add_argument("--host", default=os.environ.get("HOST", "127.0.0.1"))
    parser.add_argument("--port", type=int, default=int(os.environ.get("PORT", "8000")))
    parser.add_argument("--workers", type=int, default=int(os.environ.get("WEB_CONCURRENCY", "1")))
    parser.add_argument("--reload", action="store_true", help="reload on code changes (dev)")
    parser.add_argument(
        "--version", action="version", version=f"unrenewed-web {build_info().describe()}"
    )
    args = parser.parse_args()
    uvicorn.run(
        "unrenewed_web.app:create_app",
        factory=True,
        host=args.host,
        port=args.port,
        workers=args.workers,
        reload=args.reload,
        proxy_headers=True,
        forwarded_allow_ips=os.environ.get("FORWARDED_ALLOW_IPS", "127.0.0.1"),
    )


if __name__ == "__main__":  # pragma: no cover
    main()
