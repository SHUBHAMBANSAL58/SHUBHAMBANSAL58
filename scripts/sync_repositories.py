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
    """Return a safe HTTP(S) URL; reject javascript:, mailto: and malformed hosts."""
    value = value.strip().rstrip(".,;:!?)\\\\]}")
    if not value:
        return ""
    if re.match(r"^[a-z][a-z0-9+.-]*:", value, re.IGNORECASE):
        if not re.match(r"^https?://", value, re.IGNORECASE):
            return ""
    else:
        value = "https://" + value
    parsed = urlparse(value)
    if parsed.scheme.lower() not in ("http", "https") or not parsed.netloc:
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
    updated = datetime.now(timezone.utc).strftime("%d %b %Y, %H:%M UTC")
    cards = []
    for index, repo in enumerate(repositories, start=1):
        name = str(repo.get("name") or "Untitled repository")
        full_name = str(repo.get("full_name") or f"{USERNAME}/{name}")
        repo_url = str(repo.get("html_url") or f"https://github.com/{full_name}")
        description = str(repo.get("description") or "A project in the engineering archive.")
        if len(description) > 150:
            description = description[:147].rstrip() + "..."
        language = str(repo.get("language") or "Multi-stack")
        stars = int(repo.get("stargazers_count", 0))
        pushed = short_date(str(repo.get("pushed_at") or repo.get("updated_at") or ""))
        info = metadata.get(full_name, {})
        demo_url = str(info.get("demo_url") or "")
        demo_source = str(info.get("demo_source") or "")
        screenshot = str(info.get("screenshot") or "")
        archived = bool(repo.get("archived", False))
        is_preview = bool(demo_url and ("preview" in demo_source.lower()))
        if archived:
            status = "ARCHIVED"
            status_color = "#7F8B9B"
        elif is_preview:
            status = "BROWSER PREVIEW"
            status_color = "#FF835C"
        elif demo_url:
            status = "DEPLOYED APP"
            status_color = "#C7F464"
        else:
            status = "SOURCE ONLY"
            status_color = "#73E3FF"

        inner = [
            f'<div align="right"><sub>BUILD {index:02d} / <span>{status}</span></sub></div>'
        ]
        if screenshot:
            preview_target = demo_url or repo_url
            inner.append(
                f'<a href="{html.escape(preview_target, quote=True)}">'
                f'<img src="{html.escape(screenshot, quote=True)}" width="100%" '
                f'alt="{html.escape(name, quote=True)} project preview"/></a>'
            )
        inner.append(f'<h3><a href="{html.escape(repo_url, quote=True)}">{html.escape(name)}</a></h3>')
        inner.append(f'<p>{html.escape(description)}</p>')
        inner.append(
            f'<p><code>{html.escape(language)}</code> &nbsp;·&nbsp; '
            f'⭐ {stars} &nbsp;·&nbsp; Updated {html.escape(pushed)}</p>'
        )
        source_badge = (
            f'<a href="{html.escape(repo_url, quote=True)}">'
            '<img src="https://img.shields.io/badge/SOURCE_CODE-222B36?style=for-the-badge&logo=github&logoColor=white" alt="Source code"/></a>'
        )
        if demo_url and is_preview:
            action_badge = (
                f'<a href="{html.escape(demo_url, quote=True)}">'
                '<img src="https://img.shields.io/badge/OPEN_PREVIEW-FF835C?style=for-the-badge&logo=googlechrome&logoColor=11151B" alt="Open browser preview"/></a>'
            )
            inner.append(f'<p>{action_badge} &nbsp; {source_badge}</p>')
        elif demo_url:
            action_badge = (
                f'<a href="{html.escape(demo_url, quote=True)}">'
                '<img src="https://img.shields.io/badge/OPEN_LIVE_APP-C7F464?style=for-the-badge&logo=googlechrome&logoColor=11151B" alt="Open deployed app"/></a>'
            )
            inner.append(f'<p>{action_badge} &nbsp; {source_badge}</p>')
        else:
            inner.append(f'<p>{source_badge} &nbsp; <sub>NO DEPLOYMENT URL DETECTED</sub></p>')
        cards.append('<td width="50%" valign="top">\n' + "\n".join(inner) + "\n</td>")

    rows = []
    for index in range(0, len(cards), 2):
        second = cards[index + 1] if index + 1 < len(cards) else '<td width="50%"></td>'
        rows.append("<tr>\n" + cards[index] + "\n" + second + "\n</tr>")
    table = "<table>\n" + "\n".join(rows) + "\n</table>" if rows else (
        "<p>No public repositories found yet. New public builds will appear here automatically.</p>"
    )

    deployed = sum(1 for item in metadata.values() if item.get("demo_url") and "preview" not in str(item.get("demo_source", "")).lower())
    previews = sum(1 for item in metadata.values() if item.get("demo_url") and "preview" in str(item.get("demo_source", "")).lower())
    return (
        f'<div align="center"><b>{len(repositories)} PUBLIC PROJECTS · {deployed} DEPLOYED APPS · {previews} BROWSER PREVIEWS</b>'
        f'<br/><sub>Synced {updated} · Automatic hourly discovery</sub></div>\n\n'
        + table
        + "\n\n<sub>Public, non-fork repositories are discovered automatically. Deployed app URLs come from repository homepage settings, GitHub Pages or explicit deployment links. Explicit browser previews are labelled separately. No URL is fabricated.</sub>"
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
        f'<text x="1165" y="{height - 15}" text-anchor="end" fill="#7F8B9B" font-family="Arial,sans-serif" font-size="8">SYNCED {html.escape(updated)} · SHOWING {len(visible)} OF {len(repositories)}</text>'
    )
    return svg_doc("Project universe", "Automatically discovered public repositories, deployment links and browser previews.", 1200, height, "".join(body))


def build_project_radar_svg(repositories: list[dict], metadata: dict[str, dict], updated: str) -> str:
    total = len(repositories)
    deployed = sum(1 for item in metadata.values() if item.get("demo_url") and "preview" not in str(item.get("demo_source", "")).lower())
    previews = sum(1 for item in metadata.values() if item.get("demo_url") and "preview" in str(item.get("demo_source", "")).lower())
    source_only = max(0, total - deployed - previews)
    stars = sum(int(repo.get("stargazers_count", 0)) for repo in repositories)
    circumference = 2 * 3.141592653589793 * 64
    arc = circumference * deployed / total if total else 0
    body = (
        '<text x="42" y="38" fill="#C7F464" font-family="Arial,sans-serif" font-size="10" font-weight="800" letter-spacing="3">DEPLOYMENT RADAR / GITHUB API</text>'
        '<text x="42" y="68" fill="#F4F5F7" font-family="Arial,sans-serif" font-size="21" font-weight="800">Every build. One launchpad.</text>'
        '<circle cx="210" cy="158" r="64" fill="none" stroke="#283240" stroke-width="13"/>'
        f'<circle cx="210" cy="158" r="64" fill="none" stroke="#C7F464" stroke-width="13" stroke-linecap="round" stroke-dasharray="{arc:.1f} {circumference:.1f}" transform="rotate(-90 210 158)"/>'
        f'<text x="210" y="153" text-anchor="middle" fill="#F4F5F7" font-family="Arial,sans-serif" font-size="34" font-weight="900">{deployed}</text>'
        '<text x="210" y="176" text-anchor="middle" fill="#A5B0C0" font-family="Arial,sans-serif" font-size="9" font-weight="700">DEPLOYED</text>'
        f'<g><rect x="380" y="102" width="175" height="104" rx="15" fill="#111822" stroke="#C7F464" stroke-opacity=".65"/>'
        f'<text x="402" y="135" fill="#C7F464" font-family="Arial,sans-serif" font-size="10" font-weight="800" letter-spacing="1.5">PUBLIC BUILDS</text>'
        f'<text x="402" y="180" fill="#F4F5F7" font-family="Arial,sans-serif" font-size="34" font-weight="900">{total}</text></g>'
        f'<g><rect x="580" y="102" width="175" height="104" rx="15" fill="#111822" stroke="#FF835C" stroke-opacity=".7"/>'
        f'<text x="602" y="135" fill="#FF835C" font-family="Arial,sans-serif" font-size="10" font-weight="800" letter-spacing="1.5">BROWSER PREVIEWS</text>'
        f'<text x="602" y="180" fill="#F4F5F7" font-family="Arial,sans-serif" font-size="34" font-weight="900">{previews}</text></g>'
        f'<g><rect x="780" y="102" width="175" height="104" rx="15" fill="#111822" stroke="#73E3FF" stroke-opacity=".7"/>'
        f'<text x="802" y="135" fill="#73E3FF" font-family="Arial,sans-serif" font-size="10" font-weight="800" letter-spacing="1.5">SOURCE ONLY</text>'
        f'<text x="802" y="180" fill="#F4F5F7" font-family="Arial,sans-serif" font-size="34" font-weight="900">{source_only}</text></g>'
        f'<g><rect x="980" y="102" width="175" height="104" rx="15" fill="#111822" stroke="#A78BFA" stroke-opacity=".7"/>'
        f'<text x="1002" y="135" fill="#A78BFA" font-family="Arial,sans-serif" font-size="10" font-weight="800" letter-spacing="1.5">TOTAL STARS</text>'
        f'<text x="1002" y="180" fill="#F4F5F7" font-family="Arial,sans-serif" font-size="34" font-weight="900">{stars}</text></g>'
        f'<text x="1158" y="238" text-anchor="end" fill="#7F8B9B" font-family="Arial,sans-serif" font-size="8">REFRESHED {html.escape(updated)} · LINKS DISCOVERED, NOT UPTIME-MONITORED</text>'
    )
    return svg_doc("Deployment radar", f"{total} public projects, {deployed} deployed apps, {previews} browser previews and {source_only} source-only repositories.", 1200, 260, body)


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
