#!/usr/bin/env python3
"""Diagnostic script for ATHENA web search configuration.

Never prints API keys or raw environment values. Run from the repository root:
    .venv/bin/python scripts/check_search.py [--probe] [--query "..."]
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from pydantic import ValidationError

from backend.app.config import Settings, format_settings_error
from backend.app.db import Database
from backend.app.search import SearchError, SearchNotConfiguredError, build_search_provider
from backend.app.search_repository import SearchRepository


def _base_report(settings: Settings, repository: SearchRepository) -> dict:
    chain = build_search_provider(settings, repository=repository)
    usage = chain.usage_payload()
    return {
        "order": usage["order"],
        "configured": usage["configured"],
        "providers": [
            {
                "name": item["name"],
                "configured": item["configured"],
                "budget_monthly": item["budget_monthly"],
                "used_day": item["used_day"],
                "used_month": item["used_month"],
                "remaining_month": item["remaining_month"],
                "soft_limit_reached": item["soft_limit_reached"],
                "circuit_open": item["circuit"]["open"],
                "last_error_code": item["circuit"]["last_error_code"],
            }
            for item in usage["providers"]
        ],
        "cache": usage["cache"],
        "last_error": usage["last_error"],
        "searxng_url_set": bool(settings.searxng_base_url),
        "searxng_url_valid": True,
        "keys_present": {
            "tavily": bool(settings.tavily_search_api_key),
            "exa": bool(settings.exa_search_api_key),
            "brave": bool(settings.brave_search_api_key_value),
        },
        "groq_key_present": bool(settings.provider_api_key),
        "notice": (
            None
            if usage["configured"]
            else SearchNotConfiguredError.public_message
        ),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Check ATHENA search setup.")
    parser.add_argument(
        "--probe",
        action="store_true",
        help="Run one live search query through the provider chain.",
    )
    parser.add_argument(
        "--query",
        default="latest AI safety news",
        help="Query used for --probe (not printed or stored).",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Print machine-readable JSON.",
    )
    args = parser.parse_args(argv)

    try:
        settings = Settings()
    except ValidationError as exc:
        print(format_settings_error(exc), file=sys.stderr)
        return 2

    database = Database(settings.database_path)
    database.initialize()
    repository = SearchRepository(database)
    report = _base_report(settings, repository)

    if not report["configured"]:
        if args.json:
            print(json.dumps(report, indent=2))
        else:
            print("Search providers configured: none")
            print(f"  {report['notice']}")
            print(
                "  Add ATHENA_TAVILY_API_KEY, ATHENA_EXA_API_KEY, or a private "
                "ATHENA_SEARXNG_URL to .env, then retry."
            )
        return 1

    probe_result = None
    probe_error = None
    if args.probe:
        chain = build_search_provider(settings, repository=repository)
        try:
            payload = asyncio.run(
                chain.search_detailed(args.query, max_results=3, bypass_cache=True)
            )
            probe_result = {
                "provider": payload["provider"],
                "result_count": len(payload["results"]),
                "titles": [
                    item.title[:120] for item in payload["results"][:3]
                ],
            }
        except SearchError as exc:
            probe_error = {"code": exc.code, "message": exc.public_message}
        except Exception:
            probe_error = {
                "code": "search_probe_failed",
                "message": "The search probe failed.",
            }

    if args.json:
        output = dict(report)
        if args.probe:
            output["probe"] = probe_result
            output["probe_error"] = probe_error
        print(json.dumps(output, indent=2))
    else:
        print("Search provider order:", ", ".join(report["order"]))
        for provider in report["providers"]:
            state = "configured" if provider["configured"] else "not configured"
            print(
                f"- {provider['name']}: {state}; used today={provider['used_day']}, "
                f"month={provider['used_month']}, budget={provider['budget_monthly']}, "
                f"remaining={provider['remaining_month']}, "
                f"circuit_open={provider['circuit_open']}"
            )
        cache = report["cache"]
        print(
            f"Cache: entries={cache['entries']}, hits={cache['hits']}, "
            f"size_chars={cache['size_chars']}"
        )
        if report["last_error"]:
            print(
                "Last provider error:",
                report["last_error"]["provider"],
                report["last_error"]["code"],
            )
        if args.probe:
            if probe_result:
                print(
                    f"Probe succeeded via {probe_result['provider']} with "
                    f"{probe_result['result_count']} result(s)."
                )
                for title in probe_result["titles"]:
                    print(f"  - {title}")
            else:
                print(
                    "Probe failed:",
                    (probe_error or {}).get("code"),
                    (probe_error or {}).get("message"),
                )
    if args.probe and probe_error:
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
