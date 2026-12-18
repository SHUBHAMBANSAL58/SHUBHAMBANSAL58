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
import validate_profile as validator


class GeneratedAssetRegressionTests(unittest.TestCase):
    def test_workflows_use_node24_compatible_action_majors(self):
        workflow_paths = (
            ROOT / ".github/workflows/profile-quality-gate.yml",
            ROOT / ".github/workflows/profile-stats.yml",
            ROOT / ".github/workflows/repository-auto-sync.yml",
        )
        for path in workflow_paths:
            with self.subTest(workflow=path.name):
                workflow = path.read_text(encoding="utf-8")
                self.assertIn("actions/checkout@v7", workflow)
                self.assertIn("actions/setup-python@v7", workflow)
                self.assertNotIn("actions/checkout@v5", workflow)
                self.assertNotIn("actions/setup-python@v5", workflow)

    def test_quality_gate_does_not_cancel_older_validation_runs(self):
        workflow = (ROOT / ".github/workflows/profile-quality-gate.yml").read_text(encoding="utf-8")
        self.assertIn("cancel-in-progress: false", workflow)

    def test_current_theme_asset_is_used_without_legacy_rainbow(self):
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        self.assertTrue((ROOT / "profile-3d-contrib/profile-night-green.svg").is_file())
        self.assertIn("profile-night-green.svg", readme)
        self.assertNotIn("profile-night-rainbow.svg", readme)

    def test_advanced_dashboard_uses_self_hosted_profile_visuals(self):
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        expected = (
            "profile-banner.svg",
            "profile-stats.svg",
            "language-landscape.svg",
            "project-radar.svg",
            "activity-heatmap.svg",
            "profile-3d-contrib/profile-night-green.svg",
            "profile-3d-contrib/profile-green.svg",
            "profile-3d-contrib/github-contribution-grid-snake.svg",
            "profile-3d-contrib/github-contribution-grid-snake-dark.svg",
        )
        for name in expected:
            with self.subTest(asset=name):
                self.assertTrue((ROOT / name).is_file(), name)
                self.assertIn(name, readme)
        self.assertLessEqual(readme.count("<img "), 40)
        self.assertIn("project-constellation.svg", readme)
        self.assertTrue((ROOT / "project-constellation.svg").is_file())
        self.assertNotIn("activity-feed.svg", readme)


class ReadmeValidationTests(unittest.TestCase):
    def test_profile_images_require_descriptive_alt_text(self):
        parser = validator.ReadmeAuditParser()
        parser.feed('<img src="https://example.com/image.svg">')
        parser.close()
        self.assertTrue(any("missing descriptive alt text" in error for error in parser.errors))

    def test_profile_image_with_alt_text_is_accepted(self):
        parser = validator.ReadmeAuditParser()
        parser.feed('<img src="https://example.com/image.svg" alt="Profile banner">')
        parser.close()
        self.assertEqual(parser.errors, [])


class UrlDiscoveryTests(unittest.TestCase):
    def test_normalise_url_adds_https_and_removes_punctuation(self):
        self.assertEqual(sync.normalise_url("example.com/app)."), "https://example.com/app")
        self.assertEqual(sync.normalise_url("https://example.com"), "https://example.com")

    def test_normalise_url_rejects_invalid_urls(self):
        self.assertEqual(sync.normalise_url(""), "")
        self.assertEqual(sync.normalise_url("https://"), "")
        self.assertEqual(sync.normalise_url("mailto:hello@example.com"), "")

    def test_normalise_url_rejects_insecure_http_urls(self):
        self.assertEqual(sync.normalise_url("http://example.com/app"), "")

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

    def test_homepage_browser_preview_is_not_labelled_as_a_deployment(self):
        preview = "https://raw.githack.com/sample/project/main/index.html"
        url, source = sync.detect_demo_url(
            {"full_name": "sample/project", "homepage": preview, "has_pages": False},
            "",
        )
        self.assertEqual(url, preview)
        self.assertIn("preview", source.lower())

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
                "screenshot": "https://example.com/preview.png",
            },
            "sample/source-only": {
                "demo_url": "",
                "demo_source": "",
                "screenshot": "",
            },
        }

    def test_project_table_has_all_sources_and_correct_demo_fallback(self):
        generated = sync.build_repository_cards(self.repositories, self.metadata)
        self.assertEqual(generated.count('class="project-source"'), 2)
        self.assertEqual(generated.count(">Source ↗</a>"), 2)
        self.assertEqual(generated.count(">Live ↗</a>"), 1)
        self.assertIn("SOURCE ONLY", generated)
        self.assertIn("2 PUBLIC PROJECTS", generated)
        self.assertIn("<th>STARS</th>", generated)
        self.assertIn("<th>UPDATED</th>", generated)
        self.assertIn("★ 3", generated)
        self.assertIn("18 Dec 2026", generated)

    def test_project_table_escapes_remote_repository_metadata(self):
        generated = sync.build_repository_cards(self.repositories, self.metadata)
        self.assertIn("A &lt;safe&gt; &amp; useful &quot;project&quot;.", generated)
        self.assertNotIn('A <safe> & useful "project".', generated)

    def test_preview_is_not_labelled_as_a_live_deployment(self):
        metadata = {
            "sample/live-safe": {
                "demo_url": "https://raw.githack.com/sample/project/main/index.html",
                "demo_source": "README browser preview",
                "screenshot": "",
            }
        }
        generated = sync.build_repository_cards(self.repositories[:1], metadata)
        self.assertIn(">Preview ↗</a>", generated)
        self.assertNotIn(">Live ↗</a>", generated)

    def test_project_table_uses_text_links_instead_of_large_screenshot_tiles(self):
        generated = sync.build_repository_cards(self.repositories, self.metadata)
        self.assertIn("<thead>", generated)
        self.assertIn("<th>PROJECT</th>", generated)
        self.assertNotIn("<img ", generated)
        self.assertNotIn("for-the-badge", generated)

    def test_unchanged_repositories_produce_identical_project_table_output(self):
        first = sync.build_repository_cards(self.repositories, self.metadata)
        second = sync.build_repository_cards(self.repositories, self.metadata)
        self.assertEqual(first, second)
        self.assertIn("Automatically discovered every hour", first)

    def test_project_overview_svgs_do_not_create_hourly_timestamp_commits(self):
        first_gallery = sync.build_project_gallery_svg(self.repositories, self.metadata, "2026-12-18 10:00 UTC")
        second_gallery = sync.build_project_gallery_svg(self.repositories, self.metadata, "2026-12-18 11:00 UTC")
        first_radar = sync.build_project_radar_svg(self.repositories, self.metadata, "2026-12-18 10:00 UTC")
        second_radar = sync.build_project_radar_svg(self.repositories, self.metadata, "2026-12-18 11:00 UTC")
        self.assertEqual(first_gallery, second_gallery)
        self.assertEqual(first_radar, second_radar)

    def test_generated_project_svgs_are_valid_xml(self):
        gallery = sync.build_project_gallery_svg(self.repositories, self.metadata, "2026-12-18 12:00 UTC")
        radar = sync.build_project_radar_svg(self.repositories, self.metadata, "2026-12-18 12:00 UTC")
        for document in (gallery, radar):
            ET.fromstring(document)
        self.assertIn("2 public builds", gallery)
        self.assertIn("PROJECT ATLAS", radar)
        self.assertIn("LIVE DEPLOYMENT", radar)
        self.assertIn("Live &amp; Safe", radar)
        self.assertIn("★ 3", radar)
        self.assertIn("SOURCE ONLY", radar)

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
            "repo": {"name": "SHUBHAMBANSAL58/project-alpha"},
        }
        populated = stats.build_activity_svg([event], "2026-12-18 12:00 UTC")
        ET.fromstring(empty)
        ET.fromstring(populated)
        self.assertIn("VISIBLE EVENTS", populated)
        self.assertIn("Contribution pulse", populated)
        self.assertIn("RECENT ACTIVITY STREAM", populated)
        self.assertIn("PUSH", populated)
        self.assertIn("project-alpha", populated)
        self.assertIn("No recent public actions", empty)


if __name__ == "__main__":
    unittest.main(verbosity=2)
