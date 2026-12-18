#!/usr/bin/env python3
"""Validate the GitHub profile README, local visual assets and helper scripts."""
from __future__ import annotations

import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
README = ROOT / "README.md"
USERNAME = "SHUBHAMBANSAL58"
START = "<!-- AUTO_REPOSITORIES_START -->"
END = "<!-- AUTO_REPOSITORIES_END -->"


def main() -> int:
    errors: list[str] = []
    if not README.is_file():
        print("FAIL: README.md is missing.")
        return 1

    readme = README.read_text(encoding="utf-8")
    if readme.count(START) != 1 or readme.count(END) != 1:
        errors.append("README must contain exactly one pair of repository sync markers.")
    elif readme.index(START) >= readme.index(END):
        errors.append("Repository sync markers are out of order.")
    else:
        section = readme[readme.index(START) + len(START):readme.index(END)]
        if "PUBLIC PROJECTS" not in section and "PUBLIC REPOSITORIES" not in section:
            errors.append("The generated repository showcase header is missing.")
        if f"https://github.com/{USERNAME}/" not in section:
            errors.append("The generated repository showcase has no source links.")
        source_cards = section.count("SOURCE_CODE-")
        action_cards = section.count("OPEN_LIVE_APP-") + section.count("OPEN_PREVIEW-") + section.count("NO DEPLOYMENT URL DETECTED")
        if source_cards and source_cards != action_cards:
            errors.append(f"Project card action mismatch: {source_cards} source cards but {action_cards} demo/source states.")
        demo_targets = re.findall(
            r"""<a href=["']([^"']+)["']>\s*<img src=["']https://img\.shields\.io/badge/OPEN_LIVE_APP-""",
            section,
        )
        for target in demo_targets:
            if target.startswith(("https://raw.githubusercontent.com/", "https://github.com/")):
                errors.append(f"A source URL is incorrectly labelled as a deployed app: {target}")
        if not any(label in section for label in ("OPEN_LIVE_APP-", "OPEN_PREVIEW-", "NO DEPLOYMENT URL DETECTED")):
            errors.append("The generated showcase has neither demo buttons nor the source-only fallback.")

    raw_prefix = f"https://raw.githubusercontent.com/{USERNAME}/{USERNAME}/main/"
    local_assets = re.findall(
        r"""(?:src|href)=["']""" + re.escape(raw_prefix) + r"""([^"']+)["']""",
        readme,
    )
    for asset in local_assets:
        if not (ROOT / asset).is_file():
            errors.append(f"README references a missing local asset: {asset}")

    for link in re.findall(r"""href=["']([^"']+)["']""", readme):
        if link.startswith("http://"):
            errors.append(f"Non-HTTPS external link found: {link}")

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
    )
    for path in required:
        if not path.is_file() or path.stat().st_size == 0:
            errors.append(f"Required automation file is missing or empty: {path.relative_to(ROOT)}")

    if re.search(r"(?:ghp_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,})", readme):
        errors.append("A token-like credential was found in README.md.")

    if errors:
        print("PROFILE QUALITY GATE: FAILED")
        for error in errors:
            print(f" - {error}")
        return 1

    print(f"PROFILE QUALITY GATE: PASS · {len(local_assets)} local asset references · SVG XML valid")
    print("README markers, generated project section, assets and automation files are consistent.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
