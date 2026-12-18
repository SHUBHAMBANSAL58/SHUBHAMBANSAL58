#!/usr/bin/env python3
"""Validate the GitHub profile README, local assets, SVGs and automation."""
from __future__ import annotations

import re
import sys
import xml.etree.ElementTree as ET
from html.parser import HTMLParser
from pathlib import Path, PurePosixPath
from urllib.parse import unquote, urlparse

ROOT = Path(__file__).resolve().parents[1]
README = ROOT / "README.md"
USERNAME = "SHUBHAMBANSAL58"
START = "<!-- AUTO_REPOSITORIES_START -->"
END = "<!-- AUTO_REPOSITORIES_END -->"
RAW_PREFIX = f"https://raw.githubusercontent.com/{USERNAME}/{USERNAME}/main/"
VOID_TAGS = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "param", "source", "track", "wbr"}


class ReadmeAuditParser(HTMLParser):
    """Collect link/image references and detect duplicate HTML IDs."""
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.errors: list[str] = []
        self.ids: set[str] = set()
        self.hrefs: list[str] = []
        self.sources: list[str] = []
        self.srcsets: list[str] = []

    def handle_starttag(self, tag: str, attrs) -> None:
        values = dict(attrs)
        if tag.lower() == "img" and not str(values.get("alt") or "").strip():
            self.errors.append(f"Image is missing descriptive alt text: {values.get('src') or '<unknown source>'}")
        identifier = values.get("id")
        if identifier:
            if identifier in self.ids:
                self.errors.append(f"Duplicate HTML id: {identifier}")
            self.ids.add(identifier)
        href = values.get("href")
        src = values.get("src")
        srcset = values.get("srcset")
        if href:
            self.hrefs.append(href)
        if src:
            self.sources.append(src)
        if srcset:
            self.srcsets.append(srcset)


def srcset_urls(value: str) -> list[str]:
    """Extract URLs from a conventional comma-separated srcset attribute."""
    urls = []
    for candidate in value.split(","):
        candidate = candidate.strip()
        if candidate:
            urls.append(candidate.split()[0])
    return urls


def main() -> int:
    errors: list[str] = []
    if not README.is_file():
        print("FAIL: README.md is missing.")
        return 1

    readme = README.read_text(encoding="utf-8")
    if len(readme.encode("utf-8")) > 50_000:
        errors.append("README exceeds the 50 KB GitHub profile readability budget.")

    if readme.count(START) != 1 or readme.count(END) != 1:
        errors.append("README must contain exactly one pair of repository sync markers.")
        section = ""
    elif readme.index(START) >= readme.index(END):
        errors.append("Repository sync markers are out of order.")
        section = ""
    else:
        section = readme[readme.index(START) + len(START):readme.index(END)]
        if not any(label in section for label in ("PUBLIC PROJECTS", "PUBLIC REPOSITORIES", "PUBLIC PROJECT INDEX")):
            errors.append("The generated repository showcase header is missing.")
        if f"https://github.com/{USERNAME}/" not in section:
            errors.append("The generated repository showcase has no source links.")

        source_cards = section.count('class="project-source"')
        source_links = section.count(">Source ↗</a>")
        if source_cards == 0 or source_links != source_cards:
            errors.append(
                f"Project table source-link mismatch: {source_cards} project rows but {source_links} source links."
            )
        if not any(label in section for label in (">Live ↗</a>", ">Preview ↗</a>", "SOURCE ONLY")):
            errors.append("The generated project table has no deployment state or source-only fallback.")
        if "<table>" not in section or "<th>PROJECT</th>" not in section:
            errors.append("The generated project showcase is not in the compact table format.")
        for required_column in ("<th>STACK</th>", "<th>STATUS</th>", "<th>STARS</th>", "<th>UPDATED</th>", "<th>LINKS</th>"):
            if required_column not in section:
                errors.append(f"Project directory is missing its {required_column} metadata column.")
        if "<img " in section:
            errors.append("Project table must not inject large screenshot tiles into the profile.")

        demo_targets = re.findall(
            r"""<a href=["']([^"']+)["']>(?:Live|Preview) ↗</a>""",
            section,
        )
        for target in demo_targets:
            host = urlparse(target).netloc.lower()
            if target.startswith(("https://raw.githubusercontent.com/", "https://github.com/")) or host == "img.shields.io":
                errors.append(f"A source or badge URL is incorrectly labelled as a deployed app: {target}")

    parser = ReadmeAuditParser()
    try:
        parser.feed(readme)
        parser.close()
    except Exception as exc:  # HTMLParser errors should be reported, not hidden.
        errors.append(f"README HTML parsing failed: {exc}")
    errors.extend(parser.errors)

    all_links = parser.hrefs + parser.sources
    all_links.extend(url for srcset in parser.srcsets for url in srcset_urls(srcset))
    for url in all_links:
        if url.startswith(("http://", "//", "javascript:")):
            errors.append(f"Unsafe or non-HTTPS external URL: {url}")
        elif url.startswith("https://"):
            parsed = urlparse(url)
            if not parsed.netloc or not parsed.hostname:
                errors.append(f"Malformed external URL: {url}")
            elif parsed.username or parsed.password:
                errors.append(f"External URL must not contain embedded credentials: {url}")
            else:
                try:
                    _ = parsed.port
                except ValueError:
                    errors.append(f"External URL contains an invalid port: {url}")
        elif url.startswith("#"):
            anchor = url[1:]
            if anchor and anchor not in parser.ids:
                errors.append(f"README anchor target does not exist: {url}")
        elif not url.startswith("mailto:"):
            errors.append(f"Unsupported link scheme or relative URL: {url}")

    local_assets = []
    for url in parser.sources + parser.hrefs + [u for s in parser.srcsets for u in srcset_urls(s)]:
        if url.startswith(RAW_PREFIX):
            asset = unquote(url[len(RAW_PREFIX):].split("?", 1)[0].split("#", 1)[0])
            local_assets.append(asset)
            relative_asset = PurePosixPath(asset)
            if relative_asset.is_absolute() or ".." in relative_asset.parts:
                errors.append(f"README local asset path escapes the repository: {asset}")
                continue
            candidate = ROOT.joinpath(*relative_asset.parts).resolve()
            if ROOT.resolve() not in candidate.parents or not candidate.is_file():
                errors.append(f"README references a missing or unsafe local asset: {asset}")

    required_visuals = (
        "profile-banner.svg",
        "profile-stats.svg",
        "language-landscape.svg",
        "project-radar.svg",
        "project-constellation.svg",
        "activity-heatmap.svg",
        "engineering-terminal.svg",
        "engineering-orbit.svg",
        "build-pipeline.svg",
        "profile-footer.svg",
        "profile-3d-contrib/profile-night-green.svg",
        "profile-3d-contrib/profile-green.svg",
        "profile-3d-contrib/github-contribution-grid-snake.svg",
        "profile-3d-contrib/github-contribution-grid-snake-dark.svg",
    )
    for relative in required_visuals:
        if not (ROOT / relative).is_file():
            errors.append(f"Required profile visual is missing: {relative}")

    if "profile-night-rainbow.svg" in readme:
        errors.append("README still references the retired rainbow contribution theme.")
    if "streak-stats.demolab.com" not in readme or "github-profile-trophy.vercel.app" not in readme:
        errors.append("README is missing the contribution streak or trophy showcase.")
    if "Auto-updating repository showcase" not in readme and "The Profile Automation Engine" not in readme:
        errors.append("README is missing its automatic repository showcase explanation.")
    for workflow in ("repository-auto-sync.yml", "profile-quality-gate.yml", "profile-stats.yml"):
        if workflow not in readme:
            errors.append(f"README is missing a visible workflow link: {workflow}")

    # Write-producing workflows must not share a concurrency group. GitHub allows
    # only one running and one pending run per group; unrelated refreshes can
    # otherwise cancel each other's pending run and leave a red status badge.
    sync_workflow = ROOT / ".github/workflows/repository-auto-sync.yml"
    stats_workflow = ROOT / ".github/workflows/profile-stats.yml"
    def workflow_group(path: Path) -> str:
        if not path.is_file():
            return ""
        match = re.search(r"(?m)^  group:\s*([^#\s]+)", path.read_text(encoding="utf-8"))
        return match.group(1) if match else ""

    sync_group = workflow_group(sync_workflow)
    stats_group = workflow_group(stats_workflow)
    if not sync_group or not stats_group:
        errors.append("Repository sync and profile stats workflows must declare concurrency groups.")
    elif sync_group == stats_group:
        errors.append("Repository sync and profile stats workflows must use separate concurrency groups.")

    if readme.count("<img ") > 40:
        errors.append("README exceeds the 40-image visual-density budget.")

    light_snake = ROOT / "profile-3d-contrib/github-contribution-grid-snake.svg"
    dark_snake = ROOT / "profile-3d-contrib/github-contribution-grid-snake-dark.svg"
    if light_snake.is_file() and "#C7F464" not in light_snake.read_text(encoding="utf-8"):
        errors.append("Light contribution snake is missing the Orbital lime accent.")
    if dark_snake.is_file() and "#73E3FF" not in dark_snake.read_text(encoding="utf-8"):
        errors.append("Dark contribution snake is missing the Orbital cyan accent.")
    for svg_path in ROOT.rglob("*.svg"):
        try:
            ET.parse(svg_path)
        except (ET.ParseError, OSError) as exc:
            errors.append(f"Invalid SVG {svg_path.relative_to(ROOT)}: {exc}")

    required = (
        ROOT / ".github/workflows/repository-auto-sync.yml",
        ROOT / ".github/workflows/profile-stats.yml",
        ROOT / ".github/workflows/profile-quality-gate.yml",
        ROOT / "scripts/sync_repositories.py",
        ROOT / "scripts/update_profile_stats.py",
        ROOT / "tests/test_profile.py",
    )
    for path in required:
        if not path.is_file() or path.stat().st_size == 0:
            errors.append(f"Required automation/test file is missing or empty: {path.relative_to(ROOT)}")

    if re.search(r"(?:ghp_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,})", readme):
        errors.append("A token-like credential was found in README.md.")

    if errors:
        print("PROFILE QUALITY GATE: FAILED")
        for error in errors:
            print(f" - {error}")
        return 1

    print(
        f"PROFILE QUALITY GATE: PASS · {len(local_assets)} local asset references · "
        f"{len(parser.hrefs)} links · {len(parser.sources)} images · all SVGs valid"
    )
    print("README markers, deployment/source labels, anchors, asset paths and automation files are consistent.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
