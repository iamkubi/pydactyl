"""Unit tests for the integration test version parsing and compatibility matrix."""

from unittest import TestCase

from tests.integration.compatibility import (
    is_compatible,
    matches_specifiers,
    parse_version,
    resolve_panel_profile,
    supported_panel_tracks_for_pydactyl,
)


class IntegrationCompatibilityTests(TestCase):

    def test_parse_version_variants(self):
        v1 = parse_version('v1.15.3')
        self.assertEqual((v1.major, v1.minor, v1.patch), (1, 15, 3))
        self.assertFalse(v1.is_prerelease)

        v2_beta = parse_version('2.0.0-beta.4')
        self.assertEqual((v2_beta.major, v2_beta.minor, v2_beta.patch), (2, 0, 0))
        self.assertTrue(v2_beta.is_prerelease)

        v2_stable = parse_version('2.0.0')
        self.assertTrue(v2_beta < v2_stable)

        dev = parse_version('2.1.4.dev5+g12345')
        self.assertEqual((dev.major, dev.minor, dev.patch), (2, 1, 4))
        self.assertTrue(dev.is_prerelease)

    def test_matches_specifiers(self):
        self.assertTrue(matches_specifiers('1.15.3', ['<2.0']))
        self.assertFalse(matches_specifiers('2.0.0', ['<2.0']))
        self.assertFalse(matches_specifiers('2.0.0-beta.4', ['<2.0']))
        self.assertTrue(matches_specifiers('2.0.0-beta.4', ['>=2.0']))
        self.assertTrue(matches_specifiers('2.0.0', ['>=2.0']))
        self.assertTrue(matches_specifiers('2.1.3', ['>=2.0', '<2.2']))
        self.assertFalse(matches_specifiers('2.2.0', ['>=2.0', '<2.2']))
        self.assertTrue(matches_specifiers('2.2.0', ['>=2.2']))

    def test_resolve_panel_profile(self):
        prof1, img1 = resolve_panel_profile('1.15')
        self.assertEqual(prof1.track, '1.15')
        self.assertEqual(img1, 'ghcr.io/pterodactyl/panel:v1.15.3')
        self.assertFalse(prof1.explicit_migrate)

        prof2, img2 = resolve_panel_profile('2.0')
        self.assertEqual(prof2.track, '2.0')
        self.assertEqual(img2, 'ghcr.io/pterodactyl/panel:v2.0.0')
        self.assertTrue(prof2.explicit_migrate)

        prof2_beta, img2_beta = resolve_panel_profile('2.0.0-beta.4')
        self.assertEqual(prof2_beta.track, '2.0')
        self.assertEqual(img2_beta, 'ghcr.io/pterodactyl/panel:v2.0.0-beta.4')

    def test_compatibility_matrix(self):
        self.assertEqual(supported_panel_tracks_for_pydactyl('2.1.3'), ['1.15'])
        self.assertEqual(supported_panel_tracks_for_pydactyl('2.2.0'), ['1.15', '2.0'])

        ok_115, _ = is_compatible('2.1.3', '1.15.3')
        self.assertTrue(ok_115)

        ok_20_on_21, _ = is_compatible('2.1.3', '2.0.0')
        self.assertFalse(ok_20_on_21)

        ok_20_on_22, _ = is_compatible('2.2.0', '2.0.0')
        self.assertTrue(ok_20_on_22)
