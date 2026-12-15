import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

from arkhimedes.install_plugin import ASAAPI_REPO, PLUGIN_REPO, install


class PluginInstallTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.work = Path(temp.name)
        self.root = self.work / "ARK server"
        self.win64 = self.root / "ShooterGame/Binaries/Win64"
        self.win64.mkdir(parents=True)
        (self.win64 / "ArkAscendedServer.exe").write_bytes(b"game")
        self.plugin_dir = self.win64 / "ArkApi/Plugins/LivePositions"
        self.asaapi = self.make_zip("AsaApi.zip", {
            "AsaApiLoader.exe": "loader", "ArkApi/AsaApi.dll": "api",
            "config.json": "loader settings", "ArkAscendedServer.exe": "not the game",
            "ArkApi/Plugins/Permissions/Permissions.dll": "not requested",
        })
        self.plugin = self.make_zip("LivePositions.zip", {
            "LivePositions/LivePositions.dll": "new plugin",
            "LivePositions/PluginInfo.json": "metadata", "LivePositions/config.json": "defaults",
            "../not-a-plugin-file": "unexpected",
        })

    def make_zip(self, name, files):
        path = self.work / name
        with ZipFile(path, "w") as archive:
            for entry, content in files.items():
                archive.writestr(entry, content)
        return path

    def test_explicit_download_installs_only_loader_and_livepositions(self):
        with patch("arkhimedes.install_plugin.fetch_release",
                   side_effect=[self.plugin, self.asaapi]) as download:
            install(self.root, with_asaapi=True)
        self.assertEqual([call.args[0] for call in download.call_args_list], [PLUGIN_REPO, ASAAPI_REPO])
        self.assertEqual((self.win64 / "AsaApiLoader.exe").read_bytes(), b"loader")
        self.assertEqual((self.win64 / "ArkApi/AsaApi.dll").read_bytes(), b"api")
        self.assertEqual((self.plugin_dir / "LivePositions.dll").read_bytes(), b"new plugin")
        self.assertEqual((self.win64 / "ArkAscendedServer.exe").read_bytes(), b"game")
        self.assertFalse((self.win64 / "ArkApi/Plugins/Permissions").exists())
        self.assertFalse((self.plugin_dir.parent / "not-a-plugin-file").exists())

    def test_update_keeps_existing_loader_and_plugin_configuration(self):
        self.plugin_dir.mkdir(parents=True)
        (self.win64 / "AsaApiLoader.exe").write_bytes(b"existing loader")
        (self.win64 / "ArkApi/AsaApi.dll").write_bytes(b"existing api")
        (self.plugin_dir / "config.json").write_bytes(b"my settings")
        (self.plugin_dir / "LivePositions.dll").write_bytes(b"old plugin")
        with patch("arkhimedes.install_plugin.fetch_release") as download:
            install(self.root, with_asaapi=True, plugin_zip=self.plugin)
        download.assert_not_called()
        self.assertEqual((self.win64 / "AsaApiLoader.exe").read_bytes(), b"existing loader")
        self.assertEqual((self.plugin_dir / "config.json").read_bytes(), b"my settings")
        self.assertEqual((self.plugin_dir / "LivePositions.dll").read_bytes(), b"new plugin")

    def test_missing_loader_requires_consent_and_bad_archive_does_not_install(self):
        with self.assertRaisesRegex(ValueError, "AsaApi is not installed"):
            install(self.root, plugin_zip=self.plugin)
        with self.assertRaisesRegex(ValueError, "missing:"):
            install(self.root, asaapi_zip=self.asaapi, plugin_zip=self.asaapi)
        self.assertFalse((self.win64 / "AsaApiLoader.exe").exists())
        self.assertFalse(self.plugin_dir.exists())
