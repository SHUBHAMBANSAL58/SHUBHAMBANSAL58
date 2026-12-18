#!/usr/bin/env python3
"""Automatically discover public repositories and sync the GitHub profile.

The script updates:
  README.md                 Auto-generated repository cards between marker comments.
  project-constellation.svg Dynamic project gallery.
  project-radar.svg         Dynamic repository activity radar.

A repository is included when it is public, owned by USERNAME and not a fork.
Demo discovery order:
  1. Repository homepage metadata.
  2. Enabled GitHub Pages URL.
  3. A clearly labelled demo/website link or a known deployment host in README.
No deployment URL is fabricated.
"""
from __future__ import annotations

import base64
import html
import json
import os
import re
import sys
from datetime import datetime, timezone
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlparse
from urllib.request import Request, urlopen

USERNAME = os.environ.get("PROFILE_GITHUB_USERNAME", "SHUBHAMBANSAL58")
TOKEN = os.environ.get("GITHUB_TOKEN", "")
PROFILE_REPO = USERNAME.lower()
START_MARKER = "<!-- AUTO_REPOSITORIES_START -->"
END_MARKER = "<!-- AUTO_REPOSITORIES_END -->"
DEPLOYMENT_HOSTS = (
    "vercel.app", "netlify.app", "pages.dev", "ai.studio", "web.app",
    "firebaseapp.com", "onrender.com", "railway.app", "fly.dev",
    "github.io", "surge.sh", "herokuapp.com", "replit.app", "glitch.me",
    "workers.dev", "render.com", "cloudfunctions.net",
)
IMAGE_EXTENSIONS = (".png", ".jpg", ".jpeg", ".webp", ".gif")


def request_bytes(url: str, accept: str = "application/vnd.github+json") -> bytes:
    headers = {
        "Accept": accept,
        "User-Agent": "shubham-bansal-auto-profile-sync",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    if TOKEN:
        headers["Authorization"] = f"Bearer {TOKEN}"
    request = Request(url, headers=headers)
    try:
        with urlopen(request, timeout=30) as response:
            return response.read()
    except (HTTPError, URLError, TimeoutError) as exc:
        raise RuntimeError(f"Request failed for {url}: {exc}") from exc


def github_json(url: str):
    return json.loads(request_bytes(url).decode("utf-8"))


def github_json_optional(url: str):
    try:
        return github_json(url)
    except RuntimeError as exc:
        print(f"WARNING: Optional GitHub endpoint unavailable: {exc}", file=sys.stderr)
        return None


def fetch_public_repositories() -> list[dict]:
    repositories: list[dict] = []
    page = 1
    while True:
        batch = github_json(
            f"https://api.github.com/users/{USERNAME}/repos"
            f"?type=owner&per_page=100&page={page}&sort=updated"
        )
        if not isinstance(batch, list):
            raise RuntimeError("Unexpected response from GitHub repositories API.")
        repositories.extend(batch)
        if len(batch) < 100:
            break
        page += 1
        if page > 20:
            raise RuntimeError("Repository pagination exceeded the safety limit.")

    visible = []
    for repo in repositories:
        if repo.get("fork", False):
            continue
        if repo.get("private", False):
            continue
        if str(repo.get("name", "")).lower() == PROFILE_REPO:
            continue
        visible.append(repo)
    visible.sort(
        key=lambda item: item.get("pushed_at") or item.get("updated_at") or "",
        reverse=True,
    )
    return visible


def fetch_readme(repo: dict) -> str:
    full_name = repo.get("full_name")
    if not full_name:
        return ""
    data = github_json_optional(f"https://api.github.com/repos/{full_name}/readme")
    if not isinstance(data, dict) or not data.get("content"):
        return ""
    try:
        return base64.b64decode(data["content"]).decode("utf-8", errors="replace")
    except (ValueError, TypeError):
        return ""


def normalise_url(value: str) -> str:
    """Return a safe HTTPS URL; reject insecure, active and malformed URL schemes."""
    value = value.strip().rstrip(".,;:!?)\\\\]}")
    if not value:
        return ""
    if re.match(r"^[a-z][a-z0-9+.-]*:", value, re.IGNORECASE):
        if not re.match(r"^https?://", value, re.IGNORECASE):
            return ""
    else:
        value = "https://" + value
    parsed = urlparse(value)
    if parsed.scheme.lower() != "https" or not parsed.netloc:
        return ""
    if parsed.username or parsed.password or any(char.isspace() for char in parsed.netloc):
        return ""
    try:
        _ = parsed.port
    except ValueError:
        return ""
    return value

def host_is_deployment(host: str) -> bool:
    host = host.lower().split(":", 1)[0]
    return any(host == suffix or host.endswith("." + suffix) for suffix in DEPLOYMENT_HOSTS)


def host_is_reserved(host: str) -> bool:
    host = host.lower().split(":", 1)[0]
    reserved = (
        "github.com", "raw.githubusercontent.com", "gist.github.com",
        "gist.githubusercontent.com", "img.shields.io",
        "readme-typing-svg.demolab.com", "skillicons.dev",
        "komarev.com", "avatars.githubusercontent.com",
    )
    return any(host == suffix or host.endswith("." + suffix) for suffix in reserved)


def is_browser_preview_host(host: str) -> bool:
    host = host.lower().split(":", 1)[0]
    return host == "raw.githack.com" or host.endswith(".raw.githack.com")


def detect_demo_url(repo: dict, readme: str) -> tuple[str, str]:
    homepage = normalise_url(str(repo.get("homepage") or ""))
    if homepage:
        host = urlparse(homepage).netloc.lower()
        if not host_is_reserved(host):
            if is_browser_preview_host(host):
                return homepage, "Repository homepage browser preview"
            return homepage, "Repository homepage"

    if repo.get("has_pages"):
        pages = github_json_optional(f"https://api.github.com/repos/{repo.get('full_name')}/pages")
        if isinstance(pages, dict):
            pages_url = normalise_url(str(pages.get("html_url") or ""))
            if pages_url:
                return pages_url, "GitHub Pages"

    candidates: list[tuple[int, str, str]] = []
    markdown_link = re.compile(r"\[([^\]]{1,120})\]\((https?://[^)\s]+)\)", re.IGNORECASE)
    for label, raw_url in markdown_link.findall(readme):
        url = normalise_url(raw_url)
        if not url:
            continue
        host = urlparse(url).netloc.lower()
        label_is_demo = bool(re.search(r"(live|demo|website|deploy|preview|launch|open app|visit app|browser)", label, re.I))
        label_is_preview = bool(re.search(r"(preview|browser)", label, re.I))

        if host_is_reserved(host):
            continue
        if is_browser_preview_host(host):
            if label_is_preview:
                candidates.append((95, url, "README browser preview"))
            continue
        if host_is_deployment(host):
            candidates.append((150 if label_is_demo else 120, url, "README deployment link"))
        elif label_is_demo:
            candidates.append((110, url, "README labelled demo link"))

    # Accept known deployment URLs in plain text, but never source-code hosts.
    for match in re.findall(r"https?://[^\s<>()\"']+", readme, re.IGNORECASE):
        url = normalise_url(match)
        if not url:
            continue
        host = urlparse(url).netloc.lower()
        if host_is_reserved(host) or is_browser_preview_host(host):
            continue
        if host_is_deployment(host):
            candidates.append((80, url, "README deployment URL"))

    if candidates:
        candidates.sort(key=lambda item: item[0], reverse=True)
        for _, url, source in candidates:
            return url, source
    return "", ""


def detect_screenshot(repo: dict) -> str:
    full_name = repo.get("full_name")
    branch = repo.get("default_branch")
    if not full_name or not branch:
        return ""
    tree = github_json_optional(
        f"https://api.github.com/repos/{full_name}/git/trees/{quote(str(branch), safe='')}"
        "?recursive=1"
    )
    if not isinstance(tree, dict):
        return ""
    choices = []
    for item in tree.get("tree", []):
        if item.get("type") != "blob":
            continue
        path = str(item.get("path", ""))
        lower = path.lower()
        if not lower.endswith(IMAGE_EXTENSIONS):
            continue
        if any(term in lower for term in ("logo", "favicon", "avatar", "icon", "product-image", "product_")):
            continue
        score = 0
        if "screenshot" in lower or "screenshots" in lower:
            score += 100
        if "preview" in lower or "command-center" in lower or "dashboard" in lower:
            score += 45
        if "/docs/" in lower or lower.startswith("docs/"):
            score += 15
        # Do not mistake ordinary product imagery for a screenshot.
        if score <= 0:
            continue
        choices.append((score, len(path), path))
    if not choices:
        return ""
    choices.sort(key=lambda item: (-item[0], item[1], item[2]))
    path = choices[0][2]
    return (
        f"https://raw.githubusercontent.com/{full_name}/"
        f"{quote(str(branch), safe='')}/{quote(path, safe='/')}"
    )


def short_date(value: str) -> str:
    if not value:
        return "Date unavailable"
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
        return dt.strftime("%d %b %Y")
    except ValueError:
        return "Date unavailable"


def build_repository_cards(repositories: list[dict], metadata: dict[str, dict]) -> str:
    """Render a complete repository directory with live status and GitHub metadata."""
    rows = []

    for repo in repositories:
        name = str(repo.get("name") or "Untitled repository")
        full_name = str(repo.get("full_name") or f"{USERNAME}/{name}")
        repo_url = str(repo.get("html_url") or f"https://github.com/{full_name}")
        description = str(repo.get("description") or "A project in the engineering archive.")
        if len(description) > 112:
            description = description[:109].rstrip() + "..."
        language = str(repo.get("language") or "Multi-stack")
        stars = int(repo.get("stargazers_count", 0))
        pushed = short_date(str(repo.get("pushed_at") or repo.get("updated_at") or ""))
        info = metadata.get(full_name, {})
        demo_url = str(info.get("demo_url") or "")
        demo_source = str(info.get("demo_source") or "")
        archived = bool(repo.get("archived", False))
        is_preview = bool(demo_url and "preview" in demo_source.lower())

        if archived:
            status = "ARCHIVED"
        elif is_preview:
            status = "PREVIEW"
        elif demo_url:
            status = "LIVE"
        else:
            status = "SOURCE ONLY"

        safe_name = html.escape(name)
        safe_description = html.escape(description)
        safe_language = html.escape(language)
        safe_repo_url = html.escape(repo_url, quote=True)

        links = []
        if demo_url:
            safe_demo_url = html.escape(demo_url, quote=True)
            label = "Preview ↗" if is_preview else "Live ↗"
            links.append(f'<a href="{safe_demo_url}">{label}</a>')
        links.append(f'<a href="{safe_repo_url}">Source ↗</a>')

        rows.append(
            "<tr>"
            f'<td><strong><a href="{safe_repo_url}">{safe_name}</a></strong>'
            f"<br/><sub>{safe_description}</sub></td>"
            f"<td><code>{safe_language}</code></td>"
            f"<td><sub>{status}</sub></td>"
            f"<td align=\"center\">★ {stars}</td>"
            f"<td><sub>{html.escape(pushed)}</sub></td>"
            f'<td class="project-source">{" · ".join(links)}</td>'
            "</tr>"
        )

    deployed = sum(
        1 for item in metadata.values()
        if item.get("demo_url") and "preview" not in str(item.get("demo_source", "")).lower()
    )
    previews = sum(
        1 for item in metadata.values()
        if item.get("demo_url") and "preview" in str(item.get("demo_source", "")).lower()
    )

    if rows:
        table = (
            '<table><thead><tr><th>PROJECT</th><th>STACK</th><th>STATUS</th>'
            '<th>STARS</th><th>UPDATED</th><th>LINKS</th></tr></thead>'
            '<tbody>\n' + "\n".join(rows) + "\n</tbody></table>"
        )
    else:
        table = "<p>No public repositories yet. New public projects will appear here automatically.</p>"

    preview_label = "PREVIEW" if previews == 1 else "PREVIEWS"
    live_label = "LIVE APP" if deployed == 1 else "LIVE APPS"
    return (
        f'<div align="center"><strong>{len(repositories)} PUBLIC PROJECTS · '
        f'{deployed} {live_label} · {previews} {preview_label}</strong>'
        f'<br/><sub>Automatically discovered every hour · No manual project-card edits</sub></div>\n\n'
        + table
        + "\n\n<sub>Only public, non-fork repositories are listed. Live links are discovered from repository settings, GitHub Pages or explicit deployment links; browser previews are labelled separately. Stars and last-push dates come from GitHub repository metadata.</sub>"
    )

def build_project_gallery_svg(repositories: list[dict], metadata: dict[str, dict], updated: str) -> str:
    visible = repositories[:15]
    columns = 3
    card_w, card_h, gap_x, gap_y = 360, 118, 24, 15
    rows = max(1, (len(visible) + columns - 1) // columns)
    height = 104 + rows * (card_h + gap_y) + 28
    deployed = sum(1 for item in metadata.values() if item.get("demo_url") and "preview" not in str(item.get("demo_source", "")).lower())
    previews = sum(1 for item in metadata.values() if item.get("demo_url") and "preview" in str(item.get("demo_source", "")).lower())
    body = [
        '<text x="38" y="38" fill="#C7F464" font-family="Arial,sans-serif" font-size="11" font-weight="800" letter-spacing="3">THE PROJECT UNIVERSE / LIVE REPOSITORY INDEX</text>',
        f'<text x="38" y="68" fill="#F4F5F7" font-family="Arial,sans-serif" font-size="20" font-weight="800">{len(repositories)} public builds · {deployed} deployed apps · {previews} previews</text>',
    ]
    for index, repo in enumerate(visible):
        col, row = index % columns, index // columns
        x = 30 + col * (card_w + gap_x)
        y = 88 + row * (card_h + gap_y)
        full_name = str(repo.get("full_name") or "")
        name = str(repo.get("name") or "Untitled")
        description = str(repo.get("description") or "Project in the public engineering archive.")
        description = description[:48].rstrip() + ("…" if len(description) > 48 else "")
        lang = str(repo.get("language") or "MULTI-STACK").upper()[:18]
        info = metadata.get(full_name, {})
        demo_url = str(info.get("demo_url") or "")
        is_preview = bool(demo_url and "preview" in str(info.get("demo_source", "")).lower())
        status = "BROWSER PREVIEW" if is_preview else ("DEPLOYED APP" if demo_url else "SOURCE ONLY")
        border = "#FF835C" if is_preview else ("#C7F464" if demo_url else "#73E3FF")
        stars = int(repo.get("stargazers_count", 0))
        body.append(
            f'<rect x="{x}" y="{y}" width="{card_w}" height="{card_h}" rx="14" fill="#111822" stroke="{border}" stroke-opacity=".8"/>'
            f'<text x="{x + 16}" y="{y + 24}" fill="{border}" font-family="monospace" font-size="9" letter-spacing="1.4">{index + 1:02d} / {status}</text>'
            f'<text x="{x + 16}" y="{y + 53}" fill="#F4F5F7" font-family="Arial,sans-serif" font-size="16" font-weight="800">{html.escape(name[:31])}</text>'
            f'<text x="{x + 16}" y="{y + 76}" fill="#A5B0C0" font-family="Arial,sans-serif" font-size="10">{html.escape(description)}</text>'
            f'<text x="{x + 16}" y="{y + 101}" fill="#73E3FF" font-family="Arial,sans-serif" font-size="9" font-weight="700">{html.escape(lang)}</text>'
            f'<text x="{x + 176}" y="{y + 101}" fill="#A78BFA" font-family="Arial,sans-serif" font-size="9">STAR {stars}</text>'
        )
    body.append(
        f'<text x="1165" y="{height - 15}" text-anchor="end" fill="#7F8B9B" font-family="Arial,sans-serif" font-size="8">AUTOMATIC HOURLY SYNC · SHOWING {len(visible)} OF {len(repositories)}</text>'
    )
    return svg_doc("Project universe", "Automatically discovered public repositories, deployment links and browser previews.", 1200, height, "".join(body))


def build_project_radar_svg(repositories: list[dict], metadata: dict[str, dict], updated: str) -> str:
    """Render a data-driven project atlas; content changes only when repo data changes."""
    total = len(repositories)
    deployed = sum(
        1 for item in metadata.values()
        if item.get("demo_url") and "preview" not in str(item.get("demo_source", "")).lower()
    )
    previews = sum(
        1 for item in metadata.values()
        if item.get("demo_url") and "preview" in str(item.get("demo_source", "")).lower()
    )
    source_only = max(0, total - deployed - previews)
    total_stars = sum(int(repo.get("stargazers_count", 0)) for repo in repositories)

    visible = repositories[:12]
    columns = 3
    card_width, card_height = 356, 126
    gap_x, gap_y = 24, 15
    rows = max(1, (len(visible) + columns - 1) // columns)
    first_y = 174
    height = first_y + rows * (card_height + gap_y) + 30

    body = [
        '<text x="38" y="38" fill="#C7F464" font-family="Arial,sans-serif" font-size="10" font-weight="800" letter-spacing="3">PROJECT ATLAS / LIVE GITHUB INDEX</text>',
        '<text x="38" y="68" fill="#F4F5F7" font-family="Arial,sans-serif" font-size="22" font-weight="900">Built in public. Tracked automatically.</text>',
        f'<text x="38" y="91" fill="#9AA6B5" font-family="Arial,sans-serif" font-size="10">SHOWING {len(visible)} OF {total} PUBLIC PROJECTS · SORTED BY LAST PUSH</text>',
    ]

    summary = [
        ("PUBLIC BUILDS", total, "#C7F464"),
        ("LIVE APPS", deployed, "#73E3FF"),
        ("PREVIEWS", previews, "#FF835C"),
        ("SOURCE ONLY", source_only, "#A78BFA"),
        ("TOTAL STARS", total_stars, "#E9C46A"),
    ]
    summary_width = 208
    for index, (label, value, accent) in enumerate(summary):
        x = 38 + index * 226
        body.append(
            f'<g><rect x="{x}" y="108" width="{summary_width}" height="52" rx="11" fill="#111822" stroke="{accent}" stroke-opacity=".48"/>'
            f'<text x="{x + 14}" y="128" fill="{accent}" font-family="Arial,sans-serif" font-size="8.5" font-weight="800" letter-spacing="1">{label}</text>'
            f'<text x="{x + 14}" y="149" fill="#F4F5F7" font-family="Arial,sans-serif" font-size="19" font-weight="900">{value}</text></g>'
        )

    for index, repo in enumerate(visible):
        column, row = index % columns, index // columns
        x = 38 + column * (card_width + gap_x)
        y = first_y + row * (card_height + gap_y)
        name = str(repo.get("name") or "Untitled repository")
        description = str(repo.get("description") or "Project in the public engineering archive.")
        if len(description) > 53:
            description = description[:50].rstrip() + "..."
        language = str(repo.get("language") or "MULTI-STACK").upper()
        stars = int(repo.get("stargazers_count", 0))
        pushed = short_date(str(repo.get("pushed_at") or repo.get("updated_at") or ""))
        full_name = str(repo.get("full_name") or "")
        info = metadata.get(full_name, {})
        demo_url = str(info.get("demo_url") or "")
        is_preview = bool(demo_url and "preview" in str(info.get("demo_source", "")).lower())
        archived = bool(repo.get("archived", False))

        if archived:
            status, accent = "ARCHIVED", "#7F8B9B"
        elif is_preview:
            status, accent = "BROWSER PREVIEW", "#FF835C"
        elif demo_url:
            status, accent = "LIVE DEPLOYMENT", "#C7F464"
        else:
            status, accent = "SOURCE ONLY", "#73E3FF"

        safe_name = html.escape(name[:34])
        safe_description = html.escape(description)
        safe_language = html.escape(language[:18])
        safe_pushed = html.escape(pushed.upper())

        body.append(
            f'<g><rect x="{x}" y="{y}" width="{card_width}" height="{card_height}" rx="14" fill="#111822" stroke="{accent}" stroke-opacity=".58"/>'
            f'<rect x="{x + 14}" y="{y + 13}" width="5" height="98" rx="2.5" fill="{accent}"/>'
            f'<text x="{x + 31}" y="{y + 25}" fill="{accent}" font-family="monospace" font-size="8.5" font-weight="800" letter-spacing="1.3">{index + 1:02d} / {status}</text>'
            f'<text x="{x + 31}" y="{y + 54}" fill="#F4F5F7" font-family="Arial,sans-serif" font-size="15" font-weight="900">{safe_name}</text>'
            f'<text x="{x + 31}" y="{y + 75}" fill="#A5B0C0" font-family="Arial,sans-serif" font-size="9.5">{safe_description}</text>'
            f'<path d="M{x + 31} {y + 88}H{x + card_width - 16}" stroke="#66758A" stroke-opacity=".25"/>'
            f'<text x="{x + 31}" y="{y + 106}" fill="#73E3FF" font-family="monospace" font-size="8.5" font-weight="700">{safe_language}</text>'
            f'<text x="{x + 176}" y="{y + 106}" fill="#E9C46A" font-family="monospace" font-size="8.5">★ {stars}</text>'
            f'<text x="{x + card_width - 16}" y="{y + 106}" text-anchor="end" fill="#9AA6B5" font-family="monospace" font-size="8.5">{safe_pushed}</text></g>'
        )

    body.append(
        f'<text x="1160" y="{height - 12}" text-anchor="end" fill="#7F8B9B" font-family="Arial,sans-serif" font-size="8">AUTO-SYNCED FROM GITHUB API · DEPLOYMENT URL DISCOVERY IS NOT UPTIME MONITORING</text>'
    )
    description = (
        f"{total} public repositories, {deployed} live deployments, {previews} browser previews, "
        f"{source_only} source-only projects and {total_stars} stars. The atlas is sorted by last push."
    )
    return svg_doc("Project atlas", description, 1200, height, "".join(body))

def svg_doc(title: str, description: str, width: int, height: int, body: str) -> str:
    return f'''<?xml version="1.0" encoding="UTF-8"?>
<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}" role="img" aria-labelledby="title desc">
<title id="title">{html.escape(title)}</title>
<desc id="desc">{html.escape(description)}</desc>
<defs>
 <linearGradient id="bg" x1="0" y1="0" x2="1" y2="1"><stop stop-color="#090C12"/><stop offset="1" stop-color="#171D28"/></linearGradient>
 <pattern id="grid" width="30" height="30" patternUnits="userSpaceOnUse"><path d="M30 0H0V30" fill="none" stroke="#A5B0C0" stroke-opacity=".055"/></pattern>
</defs>
<rect width="{width}" height="{height}" rx="22" fill="url(#bg)"/>
<rect width="{width}" height="{height}" rx="22" fill="url(#grid)"/>
{body}
<rect x="1" y="1" width="{width - 2}" height="{height - 2}" rx="21" fill="none" stroke="#C7F464" stroke-opacity=".28"/>
</svg>
'''


def main() -> int:
    repositories = fetch_public_repositories()
    metadata: dict[str, dict] = {}
    for index, repo in enumerate(repositories, start=1):
        full_name = str(repo.get("full_name") or "")
        print(f"[{index}/{len(repositories)}] Discovering {full_name}")
        readme = fetch_readme(repo)
        demo_url, demo_source = detect_demo_url(repo, readme)
        screenshot = detect_screenshot(repo)
        metadata[full_name] = {
            "demo_url": demo_url,
            "demo_source": demo_source,
            "screenshot": screenshot,
        }

    now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    readme_path = "README.md"
    try:
        with open(readme_path, "r", encoding="utf-8") as file:
            readme_content = file.read()
    except OSError as exc:
        raise RuntimeError(f"Cannot read profile README: {exc}") from exc

    if START_MARKER not in readme_content or END_MARKER not in readme_content:
        raise RuntimeError("README.md is missing AUTO_REPOSITORIES marker comments; refusing to overwrite content.")

    generated = build_repository_cards(repositories, metadata)
    start = readme_content.index(START_MARKER) + len(START_MARKER)
    end = readme_content.index(END_MARKER, start)
    new_readme = readme_content[:start] + "\n\n" + generated + "\n\n" + readme_content[end:]
    with open(readme_path, "w", encoding="utf-8", newline="\n") as file:
        file.write(new_readme)

    gallery = build_project_gallery_svg(repositories, metadata, now)
    radar = build_project_radar_svg(repositories, metadata, now)
    with open("project-constellation.svg", "w", encoding="utf-8", newline="\n") as file:
        file.write(gallery)
    with open("project-radar.svg", "w", encoding="utf-8", newline="\n") as file:
        file.write(radar)

    print(
        f"SYNC COMPLETE: repositories={len(repositories)}, "
        f"with_demo={sum(1 for item in metadata.values() if item['demo_url'])}, "
        f"with_screenshot={sum(1 for item in metadata.values() if item['screenshot'])}, "
        f"updated={now}"
    )
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        raise SystemExit(1)
