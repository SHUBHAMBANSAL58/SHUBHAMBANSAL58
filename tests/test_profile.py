#!/usr/bin/env python3
"""Offline regression tests for the GitHub profile generators."""
from __future__ import annotations

import sys
import unittest
import xml.etree.ElementTree as ET
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import sync_repositories as sync
import update_profile_stats as stats


class GeneratedAssetRegressionTests(unittest.TestCase):
    def test_current_theme_assets_exist_and_use_matching_snake_accents(self):
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        light_snake = ROOT / "profile-3d-contrib/github-contribution-grid-snake.svg"
        dark_snake = ROOT / "profile-3d-contrib/github-contribution-grid-snake-dark.svg"
        self.assertTrue((ROOT / "profile-night-green.svg").is_file() if (ROOT / "profile-night-green.svg").is_file() else (ROOT / "profile-3d-contrib/profile-night-green.svg").is_file())
        self.assertIn("profile-night-green.svg", readme)
        self.assertNotIn("profile-night-rainbow.svg", readme)
        self.assertIn("#C7F464", light_snake.read_text(encoding="utf-8"))
        self.assertIn("#73E3FF", dark_snake.read_text(encoding="utf-8"))

    def test_all_profile_dashboard_assets_are_present(self):
        expected = (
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
        )
        for name in expected:
            with self.subTest(asset=name):
                self.assertTrue((ROOT / name).is_file(), name)


class UrlDiscoveryTests(unittest.TestCase):
    def test_normalise_url_adds_https_and_removes_punctuation(self):
        self.assertEqual(sync.normalise_url("example.com/app)."), "https://example.com/app")
        self.assertEqual(sync.normalise_url("https://example.com"), "https://example.com")

    def test_normalise_url_rejects_invalid_urls(self):
        self.assertEqual(sync.normalise_url(""), "")
        self.assertEqual(sync.normalise_url("https://"), "")
        self.assertEqual(sync.normalise_url("mailto:hello@example.com"), "")

    def test_reserved_github_and_badge_hosts_are_not_deployments(self):
        self.assertTrue(sync.host_is_reserved("github.com"))
        self.assertTrue(sync.host_is_reserved("img.shields.io"))
        self.assertFalse(sync.host_is_deployment("github.com"))
        self.assertFalse(sync.host_is_deployment("img.shields.io"))

    def test_discovers_explicit_vercel_deployment(self):
        readme = "[Live Demo](https://sample-project.vercel.app)"
        url, source = sync.detect_demo_url(
            {"full_name": "sample/project", "homepage": "", "has_pages": False},
            readme,
        )
        self.assertEqual(url, "https://sample-project.vercel.app")
        self.assertIn("deployment", source.lower())

    def test_discovers_explicit_browser_preview_separately(self):
        preview = "https://raw.githack.com/sample/project/main/index.html"
        url, source = sync.detect_demo_url(
            {"full_name": "sample/project", "homepage": "", "has_pages": False},
            f"[Browser Preview]({preview})",
        )
        self.assertEqual(url, preview)
        self.assertIn("preview", source.lower())

    def test_does_not_mistake_unlabelled_raw_preview_for_deployment(self):
        preview = "https://raw.githack.com/sample/project/main/index.html"
        url, _ = sync.detect_demo_url(
            {"full_name": "sample/project", "homepage": "", "has_pages": False},
            f"[Source mirror]({preview})",
        )
        self.assertEqual(url, "")

    def test_ignores_github_source_and_shields_links(self):
        readme = (
            "[Source](https://github.com/sample/project) "
            "[Badge](https://img.shields.io/badge/build-passing-green)"
        )
        url, _ = sync.detect_demo_url(
            {"full_name": "sample/project", "homepage": "", "has_pages": False},
            readme,
        )
        self.assertEqual(url, "")

    def test_repository_homepage_has_priority(self):
        homepage = "https://sample-project.vercel.app"
        url, source = sync.detect_demo_url(
            {
                "full_name": "sample/project",
                "homepage": homepage,
                "has_pages": False,
            },
            "[Live Demo](https://other-project.vercel.app)",
        )
        self.assertEqual(url, homepage)
        self.assertEqual(source, "Repository homepage")


class ShowcaseGenerationTests(unittest.TestCase):
    def setUp(self):
        self.repositories = [
            {
                "name": "Live & Safe",
                "full_name": "sample/live-safe",
                "html_url": "https://github.com/sample/live-safe",
                "description": 'A <safe> & useful "project".',
                "language": "Python",
                "stargazers_count": 3,
                "pushed_at": "2026-12-18T12:00:00Z",
                "archived": False,
            },
            {
                "name": "Source Only",
                "full_name": "sample/source-only",
                "html_url": "https://github.com/sample/source-only",
                "description": "A repository without a deployment.",
                "language": "TypeScript",
                "stargazers_count": 0,
                "pushed_at": "2026-12-17T12:00:00Z",
                "archived": False,
            },
        ]
        self.metadata = {
            "sample/live-safe": {
                "demo_url": "https://live-safe.vercel.app",
                "demo_source": "Repository homepage",
                "screenshot": "",
            },
            "sample/source-only": {
                "demo_url": "",
                "demo_source": "",
                "screenshot": "",
            },
        }

    def test_cards_have_source_and_correct_demo_fallback(self):
        generated = sync.build_repository_cards(self.repositories, self.metadata)
        self.assertEqual(generated.count("SOURCE_CODE-"), 2)
        self.assertEqual(generated.count("OPEN_LIVE_APP-"), 1)
        self.assertEqual(generated.count("NO DEPLOYMENT URL DETECTED"), 1)
        self.assertIn("2 PUBLIC PROJECTS", generated)

    def test_cards_escape_remote_repository_metadata(self):
        generated = sync.build_repository_cards(self.repositories, self.metadata)
        self.assertIn("A &lt;safe&gt; &amp; useful &quot;project&quot;.", generated)
        self.assertNotIn('A <safe> & useful "project".', generated)

    def test_preview_card_is_not_labelled_as_production(self):
        metadata = {
            "sample/live-safe": {
                "demo_url": "https://raw.githack.com/sample/project/main/index.html",
                "demo_source": "README browser preview",
                "screenshot": "",
            }
        }
        generated = sync.build_repository_cards(self.repositories[:1], metadata)
        self.assertIn("OPEN_PREVIEW-", generated)
        self.assertNotIn("OPEN_LIVE_APP-", generated)

    def test_generated_project_svgs_are_valid_xml(self):
        gallery = sync.build_project_gallery_svg(self.repositories, self.metadata, "2026-12-18 12:00 UTC")
        radar = sync.build_project_radar_svg(self.repositories, self.metadata, "2026-12-18 12:00 UTC")
        for document in (gallery, radar):
            ET.fromstring(document)
        self.assertIn("2 public builds", gallery)
        self.assertIn("DEPLOYED", radar)


class TelemetryGenerationTests(unittest.TestCase):
    def test_stats_and_language_svgs_are_valid(self):
        documents = (
            stats.build_stats_svg(9, 7, 1, 12, "2026-12-18 12:00 UTC"),
            stats.build_languages_svg(Counter({"Python": 500, "TypeScript": 300}), 2, "2026-12-18 12:00 UTC"),
        )
        for document in documents:
            ET.fromstring(document)

    def test_activity_svg_handles_empty_and_populated_feeds(self):
        empty = stats.build_activity_svg([], "2026-12-18 12:00 UTC")
        event = {
            "created_at": datetime.now(timezone.utc).isoformat(),
            "type": "PushEvent",
        }
        populated = stats.build_activity_svg([event], "2026-12-18 12:00 UTC")
        ET.fromstring(empty)
        ET.fromstring(populated)
        self.assertIn("VISIBLE PUBLIC EVENTS", populated)
        self.assertIn("Recent public GitHub activity", populated)


if __name__ == "__main__":
    unittest.main(verbosity=2)
