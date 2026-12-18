#!/usr/bin/env python3
"""Validate the GitHub profile README, local assets, SVGs and automation."""
from __future__ import annotations

import re
import sys
import xml.etree.ElementTree as ET
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlparse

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
        if "PUBLIC PROJECTS" not in section and "PUBLIC REPOSITORIES" not in section:
            errors.append("The generated repository showcase header is missing.")
        if f"https://github.com/{USERNAME}/" not in section:
            errors.append("The generated repository showcase has no source links.")

        source_cards = section.count("SOURCE_CODE-")
        action_cards = (
            section.count("OPEN_LIVE_APP-")
            + section.count("OPEN_PREVIEW-")
            + section.count("NO DEPLOYMENT URL DETECTED")
        )
        if source_cards != action_cards:
            errors.append(
                f"Project card action mismatch: {source_cards} source cards but {action_cards} demo/source states."
            )
        if not any(label in section for label in ("OPEN_LIVE_APP-", "OPEN_PREVIEW-", "NO DEPLOYMENT URL DETECTED")):
            errors.append("The generated showcase has neither demo buttons nor a source-only fallback.")

        demo_targets = re.findall(
            r"""<a href=["']([^"']+)["']>\s*<img src=["']https://img\.shields\.io/badge/OPEN_LIVE_APP-""",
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
            if not parsed.netloc:
                errors.append(f"Malformed external URL: {url}")
        elif url.startswith("#"):
            anchor = url[1:]
            if anchor and anchor not in parser.ids:
                errors.append(f"README anchor target does not exist: {url}")
        elif not url.startswith("mailto:"):
            errors.append(f"Unsupported link scheme or relative URL: {url}")

    local_assets = []
    for url in parser.sources + parser.hrefs + [u for s in parser.srcsets for u in srcset_urls(s)]:
        if url.startswith(RAW_PREFIX):
            asset = url[len(RAW_PREFIX):].split("?", 1)[0].split("#", 1)[0]
            local_assets.append(asset)
            if not (ROOT / asset).is_file():
                errors.append(f"README references a missing local asset: {asset}")

    required_visuals = (
        "profile-banner.svg",
        "profile-footer.svg",
        "engineering-terminal.svg",
        "engineering-orbit.svg",
        "build-pipeline.svg",
        "portfolio-spotlight.svg",
        "profile-stats.svg",
        "language-landscape.svg",
        "activity-heatmap.svg",
        "project-constellation.svg",
        "project-radar.svg",
        "profile-3d-contrib/profile-night-green.svg",
        "profile-3d-contrib/profile-green-animate.svg",
        "profile-3d-contrib/github-contribution-grid-snake.svg",
        "profile-3d-contrib/github-contribution-grid-snake-dark.svg",
    )
    for relative in required_visuals:
        if not (ROOT / relative).is_file():
            errors.append(f"Required profile visual is missing: {relative}")

    light_snake = ROOT / "profile-3d-contrib/github-contribution-grid-snake.svg"
    dark_snake = ROOT / "profile-3d-contrib/github-contribution-grid-snake-dark.svg"
    if light_snake.is_file() and "#C7F464" not in light_snake.read_text(encoding="utf-8"):
        errors.append("Light contribution snake is missing the Orbital lime accent.")
    if dark_snake.is_file() and "#73E3FF" not in dark_snake.read_text(encoding="utf-8"):
        errors.append("Dark contribution snake is missing the Orbital cyan accent.")
    if "profile-night-rainbow.svg" in readme:
        errors.append("README still references the retired rainbow contribution theme.")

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
