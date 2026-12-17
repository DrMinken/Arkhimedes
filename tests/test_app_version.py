import unittest

from arkhimedes import __version__
from arkhimedes.server import github_release_status


class GithubReleaseStatusTests(unittest.TestCase):
    def test_current_release_tag_is_not_reported_as_an_update_by_default(self):
        status = github_release_status({"tag_name": f"v{__version__}"})
        self.assertFalse(status["update_available"])

    def test_detects_newer_release_and_accepts_v_prefix(self):
        status = github_release_status({"tag_name": "v1.6.0"}, "1.5.2")
        self.assertTrue(status["update_available"])
        self.assertEqual(status["latest"], "1.6.0")

    def test_same_release_is_not_an_update_and_versions_are_zero_padded(self):
        self.assertFalse(github_release_status({"tag_name": "1.5.2"}, "1.5.2")["update_available"])
        self.assertTrue(github_release_status({"tag_name": "1.5.2.1"}, "1.5.2")["update_available"])

    def test_rejects_non_version_release_tags(self):
        with self.assertRaises(ValueError):
            github_release_status({"tag_name": "latest"})


if __name__ == "__main__":
    unittest.main()
