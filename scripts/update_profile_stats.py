#!/usr/bin/env python3
"""Generate a self-hosted SVG with live public GitHub account/repository metrics.

No third-party stats service is used. The scheduled GitHub Actions workflow
provides GITHUB_TOKEN and refreshes profile-stats.svg daily.
"""
from __future__ import annotations

import json
import os
import sys
from datetime import datetime, timezone
from html import escape
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

USERNAME = os.environ.get("PROFILE_GITHUB_USERNAME", "SHUBHAMBANSAL58")
TOKEN = os.environ.get("GITHUB_TOKEN", "")


def github_get(url: str):
    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": "shubham-bansal-profile-metrics",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    if TOKEN:
        headers["Authorization"] = f"Bearer {TOKEN}"
    request = Request(url, headers=headers)
    try:
        with urlopen(request, timeout=20) as response:
            return json.loads(response.read().decode("utf-8"))
    except (HTTPError, URLError, TimeoutError) as exc:
        raise RuntimeError(f"GitHub API request failed for {url}: {exc}") from exc


def compact(value: int) -> str:
    if value >= 1_000_000:
        return f"{value / 1_000_000:.1f}M"
    if value >= 1_000:
        return f"{value / 1_000:.1f}K"
    return str(value)


def build_svg(projects: int, stars: int, forks: int, followers: int, updated: str) -> str:
    metrics = [
        ("PUBLIC PROJECTS", compact(projects), "#22D3EE"),
        ("COMMUNITY STARS", compact(stars), "#60A5FA"),
        ("FORKS", compact(forks), "#818CF8"),
        ("FOLLOWERS", compact(followers), "#C084FC"),
    ]
    cards = []
    positions = [180, 540, 900, 1260]
    for (label, value, color), x in zip(metrics, positions):
        cards.append(
            f'<g transform="translate({x} 126)">'
            f'<rect x="-145" y="-55" width="290" height="108" rx="16" fill="#FFFFFF" fill-opacity=".035" stroke="{color}" stroke-opacity=".48"/>'
            f'<text x="0" y="-8" text-anchor="middle" fill="#F8FAFC" font-family="Inter,Segoe UI,Arial,sans-serif" font-size="39" font-weight="850">{escape(value)}</text>'
            f'<text x="0" y="23" text-anchor="middle" fill="#AFC3E7" font-family="Inter,Segoe UI,Arial,sans-serif" font-size="11" font-weight="800" letter-spacing="1.4">{escape(label)}</text>'
            f'</g>'
        )
    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="1440" height="220" viewBox="0 0 1440 220" role="img" aria-labelledby="title desc">
<title id="title">Live GitHub profile statistics for {escape(USERNAME)}</title>
<desc id="desc">GitHub API data: {projects} public projects, {stars} stars, {forks} forks and {followers} followers. Last updated {escape(updated)}.</desc>
<defs>
 <linearGradient id="bg" x1="0" y1="0" x2="1" y2="1"><stop stop-color="#07101E"/><stop offset="1" stop-color="#17112F"/></linearGradient>
 <linearGradient id="accent" x1="0" y1="0" x2="1" y2="0"><stop stop-color="#22D3EE"/><stop offset=".5" stop-color="#818CF8"/><stop offset="1" stop-color="#C084FC"/></linearGradient>
</defs>
<rect width="1440" height="220" rx="22" fill="url(#bg)"/>
<text x="48" y="39" fill="#67E8F9" font-family="Inter,Segoe UI,Arial,sans-serif" font-size="11" font-weight="800" letter-spacing="3">LIVE PROFILE TELEMETRY / GITHUB API</text>
{''.join(cards)}
<text x="1390" y="202" text-anchor="end" fill="#7F91B7" font-family="Inter,Segoe UI,Arial,sans-serif" font-size="9">UPDATED {escape(updated)} • AUTO-REFRESH DAILY</text>
<rect x="1" y="1" width="1438" height="218" rx="21" fill="none" stroke="url(#accent)" stroke-opacity=".22"/>
</svg>
'''


def main() -> int:
    profile = github_get(f"https://api.github.com/users/{USERNAME}")
    if profile.get("login", "").lower() != USERNAME.lower():
        raise RuntimeError("GitHub API returned a different account than requested.")

    page = 1
    repositories = []
    while True:
        batch = github_get(
            f"https://api.github.com/users/{USERNAME}/repos"
            f"?type=owner&per_page=100&page={page}&sort=updated"
        )
        if not isinstance(batch, list):
            raise RuntimeError("Unexpected GitHub repositories API response.")
        repositories.extend(batch)
        if len(batch) < 100:
            break
        page += 1
        if page > 20:
            raise RuntimeError("Repository pagination exceeded the safety limit.")

    public_owned = [repo for repo in repositories if not repo.get("fork", False)]
    stars = sum(int(repo.get("stargazers_count", 0)) for repo in public_owned)
    forks = sum(int(repo.get("forks_count", 0)) for repo in public_owned)
    followers = int(profile.get("followers", 0))
    updated = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")

    output = build_svg(len(public_owned), stars, forks, followers, updated)
    with open("profile-stats.svg", "w", encoding="utf-8", newline="\n") as file:
        file.write(output)
    print(
        f"Updated profile stats: projects={len(public_owned)}, "
        f"stars={stars}, forks={forks}, followers={followers}, updated={updated}"
    )
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        raise SystemExit(1)
