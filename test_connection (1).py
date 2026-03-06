#!/usr/bin/env python3
"""
Test script for Databricks Genie Deep Research API.

Usage:
    python test_connection.py
"""

import asyncio
import json
import sys
from genie_deep_research import GenieDeepResearchClient


def separator(title: str):
    print(f"\n{'─' * 60}")
    print(f"  {title}")
    print(f"{'─' * 60}\n")


async def main():
    client = GenieDeepResearchClient()

    # ── Test 1: Connection ───────────────────────────────────────────
    separator("TEST 1: Connection Test")
    ok = await client.test_connection()
    if ok:
        print("✓ Connection successful — workspace is reachable, token is valid.")
    else:
        print("✗ Connection FAILED — check DATABRICKS_HOST and DATABRICKS_TOKEN.")
        print("  Continuing to discover available endpoints...\n")

    # ── Test 2: List Genie Spaces ────────────────────────────────────
    separator("TEST 2: List Genie Spaces")
    spaces = await client.list_genie_spaces()
    if spaces:
        print(f"Found {len(spaces)} space(s):\n")
        for i, sp in enumerate(spaces):
            if isinstance(sp, dict):
                sid = sp.get("space_id") or sp.get("id") or "?"
                name = sp.get("title") or sp.get("name") or "Untitled"
                desc = sp.get("description", "")
                print(f"  [{i+1}] {name}")
                print(f"      ID: {sid}")
                if desc:
                    print(f"      Desc: {desc[:120]}")
                print()
            else:
                print(f"  [{i+1}] {sp}")
    else:
        print("No Genie spaces found or endpoint unavailable.")
        print("The Deep Research test requires a valid GENIE_SPACE_ID.")
        print("You can set it in the .env file.\n")

    # ── Test 3: Deep Research (only if space_id is set) ──────────────
    separator("TEST 3: Deep Research Query")
    import os
    space_id = os.getenv("GENIE_SPACE_ID", "")

    if not space_id:
        # Try to pick the first space from the list
        if spaces and isinstance(spaces[0], dict):
            space_id = spaces[0].get("space_id") or spaces[0].get("id") or ""
            if space_id:
                print(f"Auto-selected space ID: {space_id}\n")

    if not space_id:
        print("⚠ No GENIE_SPACE_ID set. Skipping Deep Research test.")
        print("  Set GENIE_SPACE_ID in .env to run this test.")
        return

    query = (
        "What are the top data sources available? "
        "Give me a summary of the data catalog."
    )
    print(f"Query: {query}\n")
    print("Starting Deep Research (this may take 30-120 seconds)...\n")

    result = await client.deep_research(query, space_id=space_id)

    if result.success:
        print("✓ Deep Research completed successfully!\n")

        if result.report_summary:
            print("── Report Summary ──")
            print(result.report_summary[:1000])
            print()

        if result.sql:
            print("── Generated SQL ──")
            print(result.sql[:500])
            print()

        if result.reasoning_steps:
            print(f"── Reasoning Steps ({len(result.reasoning_steps)}) ──")
            for i, step in enumerate(result.reasoning_steps):
                status_icon = "✓" if step.status == "completed" else "…"
                print(f"  {status_icon} [{step.type}] {step.title}")
                if step.content:
                    print(f"    {step.content[:150]}")
            print()
    else:
        print(f"✗ Deep Research FAILED: {result.error}\n")
        if result.reasoning_steps:
            print(f"  Partial reasoning steps ({len(result.reasoning_steps)}):")
            for step in result.reasoning_steps:
                print(f"    [{step.type}] {step.title}")


if __name__ == "__main__":
    asyncio.run(main())
