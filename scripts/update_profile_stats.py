#!/usr/bin/env python3
"""Generate self-hosted GitHub profile analytics from public GitHub API data.

ORBITAL_THEME_REVISION = "2026-12-18"

Outputs:
  profile-stats.svg       Public repository, star, fork and follower metrics.
  language-landscape.svg Aggregated language bytes across owned public repos.
  activity-heatmap.svg   A 90-day snapshot of GitHub's public events feed.

The activity panel is explicitly a public-events snapshot, not a claim about
the account's full GitHub contribution history.
"""
from __future__ import annotations

import json
import os
import sys
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from html import escape
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

USERNAME = os.environ.get("PROFILE_GITHUB_USERNAME", "SHUBHAMBANSAL58")
TOKEN = os.environ.get("GITHUB_TOKEN", "")
PALETTE = ["#C7F464", "#73E3FF", "#A78BFA", "#FF835C", "#E9C46A", "#9EABBE", "#F4F5F7", "#8DBB9A"]


def github_get(url: str):
    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": "shubham-bansal-profile-analytics",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    if TOKEN:
        headers["Authorization"] = f"Bearer {TOKEN}"
    request = Request(url, headers=headers)
    try:
        with urlopen(request, timeout=25) as response:
            return json.loads(response.read().decode("utf-8"))
    except (HTTPError, URLError, TimeoutError) as exc:
        raise RuntimeError(f"GitHub API request failed for {url}: {exc}") from exc


def github_get_optional(url: str):
    try:
        return github_get(url)
    except RuntimeError as exc:
        print(f"WARNING: Optional endpoint unavailable: {exc}", file=sys.stderr)
        return None


def compact(value: int) -> str:
    if value >= 1_000_000:
        return f"{value / 1_000_000:.1f}M"
    if value >= 1_000:
        return f"{value / 1_000:.1f}K"
    return str(value)


def svg_shell(title: str, description: str, width: int, height: int, body: str) -> str:
    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}" role="img" aria-labelledby="title desc">
<title id="title">{escape(title)}</title>
<desc id="desc">{escape(description)}</desc>
<defs>
 <linearGradient id="bg" x1="0" y1="0" x2="1" y2="1"><stop stop-color="#090C12"/><stop offset=".52" stop-color="#111722"/><stop offset="1" stop-color="#171D28"/></linearGradient>
 <linearGradient id="accent" x1="0" y1="0" x2="1" y2="0"><stop stop-color="#FF835C"/><stop offset=".5" stop-color="#73E3FF"/><stop offset="1" stop-color="#FF835C"/></linearGradient>
 <pattern id="grid" width="32" height="32" patternUnits="userSpaceOnUse"><path d="M32 0H0V32" fill="none" stroke="#A5B0C0" stroke-opacity=".055"/></pattern>
</defs>
<rect width="{width}" height="{height}" rx="24" fill="url(#bg)"/>
<rect width="{width}" height="{height}" rx="24" fill="url(#grid)"/>
{body}
<rect x="1" y="1" width="{width - 2}" height="{height - 2}" rx="23" fill="none" stroke="url(#accent)" stroke-opacity=".22"/>
</svg>
'''


def build_stats_svg(projects: int, stars: int, forks: int, followers: int, updated: str) -> str:
    metrics = [
        ("PUBLIC REPOSITORIES", compact(projects), "#C7F464"),
        ("TOTAL STARS", compact(stars), "#73E3FF"),
        ("FORKS", compact(forks), "#A78BFA"),
        ("FOLLOWERS", compact(followers), "#FF835C"),
    ]
    cards = []
    positions = [180, 540, 900, 1260]
    for (label, value, color), x in zip(metrics, positions):
        cards.append(
            f'<g transform="translate({x} 128)">'
            f'<rect x="-145" y="-55" width="290" height="108" rx="16" fill="#FFFFFF" fill-opacity=".035" stroke="{color}" stroke-opacity=".52"/>'
            f'<text x="0" y="-8" text-anchor="middle" fill="#F4F5F7" font-family="Inter,Segoe UI,Arial,sans-serif" font-size="39" font-weight="850">{escape(value)}</text>'
            f'<text x="0" y="23" text-anchor="middle" fill="#A5B0C0" font-family="Inter,Segoe UI,Arial,sans-serif" font-size="10.5" font-weight="800" letter-spacing="1.1">{escape(label)}</text>'
            f'</g>'
        )
    body = (
        '<text x="48" y="40" fill="#A78BFA" font-family="Inter,Segoe UI,Arial,sans-serif" font-size="11" font-weight="800" letter-spacing="3">LIVE PROFILE TELEMETRY / GITHUB API</text>'
        + "".join(cards)
        + f'<text x="1390" y="204" text-anchor="end" fill="#7F8B9B" font-family="Inter,Segoe UI,Arial,sans-serif" font-size="9">UPDATED {escape(updated)} • AUTO-REFRESH DAILY</text>'
    )
    return svg_shell(
        f"Live GitHub statistics for {USERNAME}",
        f"{projects} public repositories, {stars} stars, {forks} forks and {followers} followers. Updated {updated}.",
        1440, 220, body
    )


def build_languages_svg(language_bytes: Counter[str], repo_count: int, updated: str) -> str:
    total = sum(language_bytes.values())
    body = [
        '<text x="54" y="48" fill="#A78BFA" font-family="Inter,Segoe UI,Arial,sans-serif" font-size="11" font-weight="800" letter-spacing="3">LANGUAGE LANDSCAPE / PUBLIC REPOSITORIES</text>',
        '<text x="54" y="78" fill="#F4F5F7" font-family="Inter,Segoe UI,Arial,sans-serif" font-size="20" font-weight="800">What the repositories are built with</text>',
        f'<text x="1380" y="78" text-anchor="end" fill="#93A9CA" font-family="Inter,Segoe UI,Arial,sans-serif" font-size="11">{repo_count} PUBLIC REPOSITORIES SCANNED</text>',
    ]
    top = language_bytes.most_common(8)
    if not top or total == 0:
        body.append('<text x="70" y="180" fill="#A5B0C0" font-family="Inter,Segoe UI,Arial,sans-serif" font-size="15">Language data is not available from the GitHub API yet.</text>')
    else:
        max_bytes = max(value for _, value in top)
        for index, (language, value) in enumerate(top):
            y = 132 + index * 43
            pct = value / total * 100
            bar_width = 750 * value / max_bytes
            color = PALETTE[index % len(PALETTE)]
            body.append(
                f'<text x="70" y="{y + 5}" fill="#E6EEFF" font-family="Inter,Segoe UI,Arial,sans-serif" font-size="13" font-weight="700">{escape(language)}</text>'
                f'<rect x="265" y="{y - 10}" width="750" height="16" rx="8" fill="#FFFFFF" fill-opacity=".07"/>'
                f'<rect x="265" y="{y - 10}" width="{bar_width:.1f}" height="16" rx="8" fill="{color}"/>'
                f'<text x="1040" y="{y + 5}" fill="#C7D2FE" font-family="Inter,Segoe UI,Arial,sans-serif" font-size="12" font-weight="700">{pct:.1f}%</text>'
            )
        body.append(
            f'<rect x="1150" y="130" width="220" height="220" rx="18" fill="#FFFFFF" fill-opacity=".035" stroke="#A5B0C0" stroke-opacity=".25"/>'
            f'<text x="1175" y="177" fill="#8FA8D0" font-family="Inter,Segoe UI,Arial,sans-serif" font-size="10" font-weight="800" letter-spacing="1.5">TOTAL CODE BYTES</text>'
            f'<text x="1175" y="222" fill="#F4F5F7" font-family="Inter,Segoe UI,Arial,sans-serif" font-size="34" font-weight="850">{compact(total)}</text>'
            f'<text x="1175" y="256" fill="#8FA8D0" font-family="Inter,Segoe UI,Arial,sans-serif" font-size="10">TOP {len(top)} LANGUAGES</text>'
            f'<text x="1175" y="277" fill="#8FA8D0" font-family="Inter,Segoe UI,Arial,sans-serif" font-size="10">ACROSS PUBLIC REPOS</text>'
        )
    body.append(
        f'<text x="1380" y="505" text-anchor="end" fill="#7F8B9B" font-family="Inter,Segoe UI,Arial,sans-serif" font-size="9">SOURCE: GITHUB LANGUAGES API • UPDATED {escape(updated)}</text>'
    )
    return svg_shell(
        "Programming language distribution",
        f"Programming language byte totals aggregated across {repo_count} owned public repositories. Updated {updated}.",
        1440, 530, "".join(body)
    )


def build_activity_svg(events, updated: str) -> str:
    today = datetime.now(timezone.utc).date()
    start = today - timedelta(days=89)
    counts: Counter[date] = Counter()
    event_types: Counter[str] = Counter()
    available = events is not None

    if available:
        for event in events:
            stamp = event.get("created_at")
            if not stamp:
                continue
            try:
                event_date = datetime.fromisoformat(stamp.replace("Z", "+00:00")).date()
            except ValueError:
                continue
            if start <= event_date <= today:
                counts[event_date] += 1
                event_types[event.get("type", "Other")] += 1

    events_total = sum(counts.values())
    active_days = sum(1 for amount in counts.values() if amount > 0)
    busiest = max(counts.values(), default=0)
    cell = 23
    gap = 7
    grid_x = 76
    grid_y = 105
    cells = []
    for index in range(91):
        day = start + timedelta(days=index)
        week = index // 7
        weekday = index % 7
        amount = counts.get(day, 0)
        if day > today:
            fill = "#0A1428"
        elif amount == 0:
            fill = "#1D2632"
        elif amount == 1:
            fill = "#3B5940"
        elif amount <= 3:
            fill = "#729A42"
        elif amount <= 6:
            fill = "#C7F464"
        else:
            fill = "#FF835C"
        x = grid_x + week * (cell + gap)
        y = grid_y + weekday * (cell + gap)
        title = f"{day.isoformat()}: {amount} public event(s)"
        cells.append(
            f'<rect x="{x}" y="{y}" width="{cell}" height="{cell}" rx="5" fill="{fill}" stroke="#A5B0C0" stroke-opacity=".12"><title>{escape(title)}</title></rect>'
        )

    body = [
        '<text x="54" y="45" fill="#A78BFA" font-family="Inter,Segoe UI,Arial,sans-serif" font-size="11" font-weight="800" letter-spacing="3">ACTIVITY SIGNAL / PUBLIC EVENTS FEED</text>',
        '<text x="54" y="76" fill="#F4F5F7" font-family="Inter,Segoe UI,Arial,sans-serif" font-size="20" font-weight="800">Recent public activity</text>',
        '<text x="54" y="96" fill="#93A9CA" font-family="Inter,Segoe UI,Arial,sans-serif" font-size="10">90-DAY WINDOW • DAILY EVENT SNAPSHOT</text>',
        "".join(cells),
        '<text x="76" y="344" fill="#8FA8D0" font-family="Inter,Segoe UI,Arial,sans-serif" font-size="9">OLDER</text>',
        '<text x="530" y="344" text-anchor="end" fill="#8FA8D0" font-family="Inter,Segoe UI,Arial,sans-serif" font-size="9">RECENT</text>',
        '<rect x="650" y="110" width="700" height="225" rx="18" fill="#FFFFFF" fill-opacity=".025" stroke="#A5B0C0" stroke-opacity=".22"/>',
        '<text x="685" y="150" fill="#8FA8D0" font-family="Inter,Segoe UI,Arial,sans-serif" font-size="10" font-weight="800" letter-spacing="1.5">VISIBLE PUBLIC EVENTS</text>',
        f'<text x="685" y="198" fill="#F4F5F7" font-family="Inter,Segoe UI,Arial,sans-serif" font-size="37" font-weight="850">{events_total if available else "N/A"}</text>',
        '<text x="920" y="150" fill="#8FA8D0" font-family="Inter,Segoe UI,Arial,sans-serif" font-size="10" font-weight="800" letter-spacing="1.5">ACTIVE DAYS</text>',
        f'<text x="920" y="198" fill="#F4F5F7" font-family="Inter,Segoe UI,Arial,sans-serif" font-size="37" font-weight="850">{active_days if available else "N/A"}</text>',
        '<text x="1150" y="150" fill="#8FA8D0" font-family="Inter,Segoe UI,Arial,sans-serif" font-size="10" font-weight="800" letter-spacing="1.5">BUSIEST DAY</text>',
        f'<text x="1150" y="198" fill="#F4F5F7" font-family="Inter,Segoe UI,Arial,sans-serif" font-size="37" font-weight="850">{busiest if available else "N/A"}</text>',
    ]
    if not available:
        body.append('<text x="685" y="250" fill="#FCA5A5" font-family="Inter,Segoe UI,Arial,sans-serif" font-size="12">GitHub public events endpoint unavailable during this refresh.</text>')
    else:
        top_type = event_types.most_common(1)
        most_common = top_type[0][0].replace("Event", "") if top_type else "No events"
        body.append(
            f'<text x="685" y="250" fill="#A5B0C0" font-family="Inter,Segoe UI,Arial,sans-serif" font-size="12">Most common visible event: {escape(most_common)}</text>'
        )
    body.extend([
        '<text x="685" y="285" fill="#7F8B9B" font-family="Inter,Segoe UI,Arial,sans-serif" font-size="10">GitHub public events API returns a limited recent feed.</text>',
        '<text x="685" y="303" fill="#7F8B9B" font-family="Inter,Segoe UI,Arial,sans-serif" font-size="10">This is not the complete private contribution calendar.</text>',
        f'<text x="1380" y="378" text-anchor="end" fill="#7F8B9B" font-family="Inter,Segoe UI,Arial,sans-serif" font-size="9">REFRESHED {escape(updated)}</text>',
    ])
    return svg_shell(
        "Recent public GitHub activity",
        f"{events_total} visible public events across {active_days} active days in the recent 90-day window." if available else "GitHub public events feed could not be retrieved.",
        1440, 400, "".join(body)
    )



def build_project_radar_svg(repositories, updated: str) -> str:
    """Build a live snapshot of the user's selected project repositories."""
    featured = [
        ("AETHERGRID", "AETHERGRID"),
        ("SKILLSYNC-AI", "SKILLSYNC AI"),
        ("INKWAVE-NEXUS", "INKWAVE NEXUS"),
        ("TRACENEST", "TRACENEST"),
        ("NEXORA-V3-AI-Multi-Vendor-Marketplace", "NEXORA V3"),
        ("QuizVerse-Nexus", "QUIZVERSE NEXUS"),
        ("QUANTUM-CORE", "QUANTUM CORE"),
        ("TaskFlow-Pro", "TASKFLOW PRO"),
        ("Shubham-Bansal--Portfolio", "PERSONAL PORTFOLIO"),
    ]
    by_name = {str(repo.get("name", "")): repo for repo in repositories}
    cards = []
    cols = [36, 500, 964]
    rows = [104, 266, 428]
    for index, (key, label) in enumerate(featured):
        repo = by_name.get(key)
        col, row = index % 3, index // 3
        x, y = cols[col], rows[row]
        if repo is None:
            name = label
            description = "Repository metadata not available in this refresh."
            language = "N/A"
            stars = 0
            age = "N/A"
            href = f"https://github.com/{USERNAME}/{key}"
            status = "AWAITING API DATA"
        else:
            name = label
            description = str(repo.get("description") or "A project in the engineering archive.")
            if len(description) > 63:
                description = description[:60].rstrip() + "..."
            language = str(repo.get("language") or "MULTI-STACK")
            stars = int(repo.get("stargazers_count", 0))
            href = str(repo.get("html_url") or f"https://github.com/{USERNAME}/{key}")
            pushed = repo.get("pushed_at")
            if pushed:
                try:
                    pushed_date = datetime.fromisoformat(pushed.replace("Z", "+00:00")).date()
                    age_days = max(0, (datetime.now(timezone.utc).date() - pushed_date).days)
                    age = "TODAY" if age_days == 0 else f"{age_days}D AGO"
                except ValueError:
                    age = "DATE N/A"
            else:
                age = "DATE N/A"
            status = "HOMEPAGE SET" if repo.get("homepage") else "SOURCE + PREVIEW"
        cards.append(
            f'<a href="{escape(href, quote=True)}">'
            f'<rect x="{x}" y="{y}" width="430" height="132" rx="15" fill="#FFFFFF" fill-opacity=".035" stroke="#C7F464" stroke-opacity=".38"/>'
            f'<text x="{x + 20}" y="{y + 27}" fill="#C7F464" font-family="Inter,Segoe UI,Arial,sans-serif" font-size="10" font-weight="800" letter-spacing="1.8">{index + 1:02d} / PROJECT</text>'
            f'<text x="{x + 20}" y="{y + 57}" fill="#F4F5F7" font-family="Inter,Segoe UI,Arial,sans-serif" font-size="18" font-weight="800">{escape(name)}</text>'
            f'<text x="{x + 20}" y="{y + 79}" fill="#A5B0C0" font-family="Inter,Segoe UI,Arial,sans-serif" font-size="10.5">{escape(description)}</text>'
            f'<text x="{x + 20}" y="{y + 108}" fill="#73E3FF" font-family="Inter,Segoe UI,Arial,sans-serif" font-size="10" font-weight="700">{escape(language.upper())}</text>'
            f'<text x="{x + 167}" y="{y + 108}" fill="#A78BFA" font-family="Inter,Segoe UI,Arial,sans-serif" font-size="10">★ {stars}</text>'
            f'<text x="{x + 238}" y="{y + 108}" fill="#A5B0C0" font-family="Inter,Segoe UI,Arial,sans-serif" font-size="10">{escape(age)}</text>'
            f'<text x="{x + 410}" y="{y + 27}" text-anchor="end" fill="#A5B0C0" font-family="Inter,Segoe UI,Arial,sans-serif" font-size="8.5" font-weight="700">{escape(status)}</text>'
            f'</a>'
        )
    body = (
        '<text x="44" y="45" fill="#C7F464" font-family="Inter,Segoe UI,Arial,sans-serif" font-size="11" font-weight="800" letter-spacing="3">PROJECT RADAR / AUTO-REFRESHED FROM GITHUB</text>'
        '<text x="44" y="76" fill="#F4F5F7" font-family="Inter,Segoe UI,Arial,sans-serif" font-size="20" font-weight="800">Repository pulse — source, language, stars and last push</text>'
        + "".join(cards)
        + f'<text x="1380" y="590" text-anchor="end" fill="#7F8B9B" font-family="Inter,Segoe UI,Arial,sans-serif" font-size="9">UPDATED {escape(updated)} · CLICK ANY CARD TO OPEN ITS REPOSITORY</text>'
    )
    return svg_shell(
        "Live project radar",
        "A current public GitHub API snapshot of nine selected repositories, showing language, stars and last push date.",
        1440, 610, body
    )


def main() -> int:
    profile = github_get(f"https://api.github.com/users/{USERNAME}")
    if profile.get("login", "").lower() != USERNAME.lower():
        raise RuntimeError("GitHub API returned a different account than requested.")

    repositories = []
    page = 1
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

    public_owned = [repo for repo in repositories if not repo.get("fork", False) and not repo.get("private", False) and str(repo.get("name", "")).lower() != USERNAME.lower()]
    stars = sum(int(repo.get("stargazers_count", 0)) for repo in public_owned)
    forks = sum(int(repo.get("forks_count", 0)) for repo in public_owned)
    followers = int(profile.get("followers", 0))
    updated = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")

    language_bytes: Counter[str] = Counter()
    language_requests = 0
    for repo in public_owned:
        full_name = repo.get("full_name")
        if not full_name:
            continue
        language_data = github_get_optional(f"https://api.github.com/repos/{full_name}/languages")
        if isinstance(language_data, dict):
            language_bytes.update({str(key): int(value) for key, value in language_data.items()})
            language_requests += 1

    events = github_get_optional(f"https://api.github.com/users/{USERNAME}/events/public?per_page=100")

    outputs = {
        "profile-stats.svg": build_stats_svg(len(public_owned), stars, forks, followers, updated),
        "language-landscape.svg": build_languages_svg(language_bytes, language_requests, updated),
        "activity-heatmap.svg": build_activity_svg(events if isinstance(events, list) else None, updated),
    }
    for filename, output in outputs.items():
        with open(filename, "w", encoding="utf-8", newline="\n") as file:
            file.write(output)

    print(
        f"Updated profile visuals: public_repositories={len(public_owned)}, "
        f"stars={stars}, forks={forks}, followers={followers}, "
        f"language_repositories={language_requests}, "
        f"public_events={len(events) if isinstance(events, list) else 'unavailable'}, updated={updated}"
    )
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        raise SystemExit(1)
