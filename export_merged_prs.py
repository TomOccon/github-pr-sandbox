#!/usr/bin/env python3
"""Export a GitHub repository's merged pull requests to CSV."""

import argparse
import csv
from datetime import datetime
import json
import os
from pathlib import Path
import re
from urllib.error import HTTPError
from urllib.request import Request, urlopen


CSV_FIELDS = (
    "pr_number",
    "pr_url",
    "author_login",
    "author_id",
    "author_profile_url",
    "merger_login",
    "merger_id",
    "merger_profile_url",
    "additions",
    "deletions",
    "created_at",
    "merged_at",
    "time_to_merge_seconds",
)


def get_json(url, headers):
    request = Request(url, headers=headers)
    with urlopen(request, timeout=30) as response:
        return json.load(response), response.headers.get("Link", "")


def merged_pull_requests(repository, headers):
    pulls_url = f"https://api.github.com/repos/{repository}/pulls"
    page_url = f"{pulls_url}?state=closed&per_page=100"

    while page_url:
        pulls, link_header = get_json(page_url, headers)
        for pull in pulls:
            if pull["merged_at"] is not None:
                # The individual PR response includes line counts and merged_by.
                details, _ = get_json(f"{pulls_url}/{pull['number']}", headers)
                yield details

        next_link = re.search(r'<([^>]+)>;\s*rel="next"', link_header)
        page_url = next_link.group(1) if next_link else None


def csv_row(pull):
    author = pull["user"] or {}
    merger = pull["merged_by"] or {}
    created_at = pull["created_at"]
    merged_at = pull["merged_at"]
    created = datetime.fromisoformat(created_at.replace("Z", "+00:00"))
    merged = datetime.fromisoformat(merged_at.replace("Z", "+00:00"))

    return {
        "pr_number": pull["number"],
        "pr_url": pull["html_url"],
        "author_login": author.get("login"),
        "author_id": author.get("id"),
        "author_profile_url": author.get("html_url"),
        "merger_login": merger.get("login"),
        "merger_id": merger.get("id"),
        "merger_profile_url": merger.get("html_url"),
        "additions": pull["additions"],
        "deletions": pull["deletions"],
        "created_at": created_at,
        "merged_at": merged_at,
        "time_to_merge_seconds": int((merged - created).total_seconds()),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("repository", help="GitHub repository in OWNER/REPO format")
    parser.add_argument("-o", "--output", type=Path, default=Path("merged_pull_requests.csv"))
    args = parser.parse_args()

    if not re.fullmatch(r"[A-Za-z0-9-]+/[A-Za-z0-9_.-]+", args.repository):
        parser.error("repository must be in OWNER/REPO format")

    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": "merged-pull-request-export",
        "X-GitHub-Api-Version": "2026-03-10",
    }
    token = os.environ.get("GITHUB_TOKEN")
    if token:
        headers["Authorization"] = f"Bearer {token}"

    try:
        # Fetch all rows before opening the file so API failures preserve any prior export.
        rows = [csv_row(pull) for pull in merged_pull_requests(args.repository, headers)]
        with args.output.open("w", encoding="utf-8", newline="") as csv_file:
            writer = csv.DictWriter(csv_file, fieldnames=CSV_FIELDS)
            writer.writeheader()
            writer.writerows(rows)
    except HTTPError as error:
        parser.exit(1, f"GitHub API returned HTTP {error.code} ({error.reason}). "
                    "Check the repository name, token access, and API rate limit.\n")
    except (OSError, KeyError, ValueError) as error:
        parser.exit(1, f"Could not export pull requests ({error}).\n")

    print(f"Exported {len(rows)} merged pull request(s) to {args.output}.")


if __name__ == "__main__":
    main()
