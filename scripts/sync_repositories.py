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
    value = value.strip().rstrip(".,;:!?)\\]}")
    if not value:
        return ""
    if not re.match(r"^https?://", value, re.IGNORECASE):
        value = "https://" + value
    parsed = urlparse(value)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        return ""
    return value


def host_is_deployment(host: str) -> bool:
    host = host.lower().split(":", 1)[0]
    return any(host == suffix or host.endswith("." + suffix) for suffix in DEPLOYMENT_HOSTS)


def detect_demo_url(repo: dict, readme: str) -> tuple[str, str]:
    homepage = normalise_url(str(repo.get("homepage") or ""))
    if homepage:
        host = urlparse(homepage).netloc.lower()
        if host not in ("github.com", "www.github.com"):
            return homepage, "Repository homepage"

    if repo.get("has_pages"):
        pages = github_json_optional(f"https://api.github.com/repos/{repo.get('full_name')}/pages")
        if isinstance(pages, dict):
            pages_url = normalise_url(str(pages.get("html_url") or ""))
            if pages_url:
                return pages_url, "GitHub Pages"

    candidates: list[tuple[int, str, str]] = []
    markdown_link = re.compile(r"\[([^\]]{1,100})\]\((https?://[^)\s]+)\)", re.IGNORECASE)
    for label, raw_url in markdown_link.findall(readme):
        url = normalise_url(raw_url)
        if not url:
            continue
        host = urlparse(url).netloc.lower()
        label_is_demo = bool(re.search(r"(live|demo|website|deploy|preview|launch|open app|visit app)", label, re.I))
        if host_is_deployment(host):
            candidates.append((100 if label_is_demo else 80, url, "README deployment link"))
        elif label_is_demo and host not in ("github.com", "www.github.com"):
            candidates.append((90, url, "README labelled demo link"))

    for match in re.findall(r"https?://[^\s<>()\"']+", readme, re.IGNORECASE):
        url = normalise_url(match)
        if not url:
            continue
        host = urlparse(url).netloc.lower()
        if host_is_deployment(host):
            candidates.append((70, url, "README deployment URL"))

    if candidates:
        candidates.sort(key=lambda item: item[0], reverse=True)
        seen = set()
        for _, url, source in candidates:
            if url not in seen:
                return url, source
            seen.add(url)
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
        description = str(repo.get("description") or "No repository description added yet.")
        if len(description) > 190:
            description = description[:187].rstrip() + "..."
        language = str(repo.get("language") or "Multi-stack")
        stars = int(repo.get("stargazers_count", 0))
        pushed = short_date(str(repo.get("pushed_at") or repo.get("updated_at") or ""))
        info = metadata.get(full_name, {})
        demo_url = info.get("demo_url", "")
        screenshot = info.get("screenshot", "")
        archived = bool(repo.get("archived", False))
        status = "ARCHIVED" if archived else ("DEMO LINK FOUND" if demo_url else "SOURCE AVAILABLE")

        inner = [
            f'<div align="right"><sub>BUILD {index:02d} / {"ARCHIVED" if archived else ("DEMO LINK" if demo_url else "SOURCE ONLY")}</sub></div>'
        ]
        if screenshot:
            preview_target = demo_url or repo_url
            inner.append(
                f'<a href="{html.escape(preview_target, quote=True)}">'
                f'<img src="{html.escape(screenshot, quote=True)}" width="100%" '
                f'alt="{html.escape(name, quote=True)} project preview"/></a>'
            )
        inner.append(
            f'<h3><a href="{html.escape(repo_url, quote=True)}">{html.escape(name)}</a></h3>'
        )
        inner.append(f'<p>{html.escape(description)}</p>')
        inner.append(
            f'<p><code>{html.escape(language)}</code> &nbsp;·&nbsp; '
            f'⭐ {stars} &nbsp;·&nbsp; Updated {html.escape(pushed)} '
            f'&nbsp;·&nbsp; <sub>{status}</sub></p>'
        )
        source_badge = (
            f'<a href="{html.escape(repo_url, quote=True)}">'
            '<img src="https://img.shields.io/badge/VIEW_SOURCE-253247?style=for-the-badge&logo=github&logoColor=white" alt="View source"/></a>'
        )
        if demo_url:
            demo_badge = (
                f'<a href="{html.escape(demo_url, quote=True)}">'
                '<img src="https://img.shields.io/badge/OPEN_DEMO-D6A84F?style=for-the-badge&logo=googlechrome&logoColor=101827" alt="Open project demo"/></a>'
            )
            inner.append(f'<p>{source_badge} &nbsp; {demo_badge}</p>')
        else:
            inner.append(
                f'<p>{source_badge} &nbsp; <sub>NO DEPLOYMENT URL DETECTED</sub></p>'
            )
        cards.append("<td width=\"50%\" valign=\"top\">\n" + "\n".join(inner) + "\n</td>")

    rows = []
    for index in range(0, len(cards), 2):
        second = cards[index + 1] if index + 1 < len(cards) else '<td width="50%"></td>'
        rows.append("<tr>\n" + cards[index] + "\n" + second + "\n</tr>")
    table = "<table>\n" + "\n".join(rows) + "\n</table>" if rows else (
        "<p>No public repositories found yet. Public projects will appear here automatically.</p>"
    )

    return (
        f'<div align="center"><b>{len(repositories)} PUBLIC PROJECTS · {sum(1 for item in metadata.values() if item.get("demo_url"))} DEMO LINKS DETECTED</b>'
        f'<br/><sub>Last synchronized: {updated} · Automatic hourly sync</sub></div>\n\n'
        + table
        + "\n\n<sub>Every public, non-fork repository owned by this account is discovered automatically. "
          "Live links are detected from repository homepage settings, enabled GitHub Pages, "
          "or deployment links in each repository README. Projects without a detected deployment "
          "still appear with their source link; no demo URL is invented.</sub>"
    )


def build_project_gallery_svg(repositories: list[dict], metadata: dict[str, dict], updated: str) -> str:
    visible = repositories[:15]
    columns = 3
    card_w, card_h, gap_x, gap_y = 360, 116, 24, 16
    rows = max(1, (len(visible) + columns - 1) // columns)
    height = 104 + rows * (card_h + gap_y) + 28
    body = [
        '<text x="38" y="38" fill="#D6A84F" font-family="Arial,sans-serif" font-size="11" font-weight="800" letter-spacing="3">AUTOMATIC PROJECT DISCOVERY / PUBLIC REPOSITORIES</text>',
        f'<text x="38" y="68" fill="#F4F6F9" font-family="Arial,sans-serif" font-size="20" font-weight="800">{len(repositories)} repositories found · newest updates first</text>',
    ]
    for index, repo in enumerate(visible):
        col, row = index % columns, index // columns
        x = 30 + col * (card_w + gap_x)
        y = 88 + row * (card_h + gap_y)
        full_name = str(repo.get("full_name") or "")
        name = str(repo.get("name") or "Untitled")
        description = str(repo.get("description") or "No description added yet.")
        description = description[:49].rstrip() + ("…" if len(description) > 49 else "")
        lang = str(repo.get("language") or "MULTI-STACK").upper()[:18]
        info = metadata.get(full_name, {})
        demo = bool(info.get("demo_url"))
        status = "LIVE APP DETECTED" if demo else "SOURCE REPOSITORY"
        border = "#D6A84F" if demo else "#52647B"
        stars = int(repo.get("stargazers_count", 0))
        body.append(
            f'<rect x="{x}" y="{y}" width="{card_w}" height="{card_h}" rx="14" fill="#111C2B" stroke="{border}" stroke-opacity=".8"/>'
            f'<text x="{x + 16}" y="{y + 25}" fill="#D6A84F" font-family="monospace" font-size="9" letter-spacing="1.4">{index + 1:02d} / REPOSITORY</text>'
            f'<text x="{x + 16}" y="{y + 53}" fill="#F4F6F9" font-family="Arial,sans-serif" font-size="17" font-weight="800">{html.escape(name[:30])}</text>'
            f'<text x="{x + 16}" y="{y + 75}" fill="#9AABC2" font-family="Arial,sans-serif" font-size="10">{html.escape(description)}</text>'
            f'<text x="{x + 16}" y="{y + 100}" fill="#58D6FF" font-family="Arial,sans-serif" font-size="9" font-weight="700">{html.escape(lang)}</text>'
            f'<text x="{x + 176}" y="{y + 100}" fill="#E8D9B8" font-family="Arial,sans-serif" font-size="9">STAR {stars}</text>'
            f'<text x="{x + 342}" y="{y + 25}" text-anchor="end" fill="{border}" font-family="Arial,sans-serif" font-size="8" font-weight="700">{status}</text>'
        )
    body.append(
        f'<text x="1165" y="{height - 16}" text-anchor="end" fill="#8294AC" font-family="Arial,sans-serif" font-size="8">SYNCED {html.escape(updated)} · SHOWING {len(visible)} OF {len(repositories)}</text>'
    )
    return svg_doc("Auto-discovered project gallery", "Automatically detected public GitHub repositories and deployment status.", 1200, height, "".join(body))


def build_project_radar_svg(repositories: list[dict], metadata: dict[str, dict], updated: str) -> str:
    visible = repositories[:18]
    columns = 3
    row_h = 44
    rows = max(1, (len(visible) + columns - 1) // columns)
    height = 122 + rows * row_h + 28
    body = [
        '<text x="44" y="42" fill="#D6A84F" font-family="Arial,sans-serif" font-size="11" font-weight="800" letter-spacing="3">REPOSITORY RADAR / GITHUB API</text>',
        f'<text x="44" y="73" fill="#F4F6F9" font-family="Arial,sans-serif" font-size="20" font-weight="800">Automatic discovery · {len(repositories)} public projects</text>',
    ]
    for index, repo in enumerate(visible):
        col, row = index % columns, index // columns
        x = 38 + col * 464
        y = 100 + row * row_h
        name = str(repo.get("name") or "Untitled")[:28]
        language = str(repo.get("language") or "Multi-stack")[:14]
        stars = int(repo.get("stargazers_count", 0))
        info = metadata.get(str(repo.get("full_name") or ""), {})
        state = "LIVE" if info.get("demo_url") else "SOURCE"
        body.append(
            f'<rect x="{x}" y="{y}" width="438" height="34" rx="8" fill="#FFFFFF" fill-opacity=".035" stroke="#40516A" stroke-opacity=".8"/>'
            f'<text x="{x + 12}" y="{y + 22}" fill="#F4F6F9" font-family="Arial,sans-serif" font-size="11" font-weight="700">{html.escape(name)}</text>'
            f'<text x="{x + 238}" y="{y + 22}" fill="#58D6FF" font-family="Arial,sans-serif" font-size="9">{html.escape(language)}</text>'
            f'<text x="{x + 345}" y="{y + 22}" fill="#E8D9B8" font-family="Arial,sans-serif" font-size="9">★ {stars}</text>'
            f'<text x="{x + 425}" y="{y + 22}" text-anchor="end" fill="#D6A84F" font-family="Arial,sans-serif" font-size="8" font-weight="700">{state}</text>'
        )
    body.append(
        f'<text x="1380" y="{height - 13}" text-anchor="end" fill="#8294AC" font-family="Arial,sans-serif" font-size="8">REFRESHED {html.escape(updated)} · SHOWING {len(visible)} OF {len(repositories)}</text>'
    )
    return svg_doc("Live repository radar", "Public repository names, languages, stars and detected deployment status.", 1440, height, "".join(body))


def svg_doc(title: str, description: str, width: int, height: int, body: str) -> str:
    return f'''<?xml version="1.0" encoding="UTF-8"?>
<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}" role="img" aria-labelledby="title desc">
<title id="title">{html.escape(title)}</title>
<desc id="desc">{html.escape(description)}</desc>
<defs>
 <linearGradient id="bg" x1="0" y1="0" x2="1" y2="1"><stop stop-color="#080D16"/><stop offset="1" stop-color="#172235"/></linearGradient>
 <pattern id="grid" width="30" height="30" patternUnits="userSpaceOnUse"><path d="M30 0H0V30" fill="none" stroke="#A8B7C9" stroke-opacity=".05"/></pattern>
</defs>
<rect width="{width}" height="{height}" rx="22" fill="url(#bg)"/>
<rect width="{width}" height="{height}" rx="22" fill="url(#grid)"/>
{body}
<rect x="1" y="1" width="{width - 2}" height="{height - 2}" rx="21" fill="none" stroke="#D6A84F" stroke-opacity=".28"/>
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
