import os
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

from mcpack import sources


def make_jar(path: Path, with_textures: bool):
    path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(path, "w") as z:
        if with_textures:
            z.writestr("assets/minecraft/textures/block/stone.png", b"x")
        else:
            z.writestr("net/fabricmc/loader/Main.class", b"x")


class MinecraftDirTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.home = Path(self.tmp.name)
        env = {k: v for k, v in os.environ.items() if k != "MINECRAFT_DIR"}
        self.patches = [
            mock.patch.dict(os.environ, env, clear=True),
            mock.patch.object(Path, "home", return_value=self.home),
            mock.patch.object(sources.sys, "platform", "linux"),
        ]
        for p in self.patches:
            p.start()

    def tearDown(self):
        for p in reversed(self.patches):
            p.stop()
        self.tmp.cleanup()

    def test_env_var_wins(self):
        os.environ["MINECRAFT_DIR"] = str(self.home / "custom")
        self.assertEqual(sources.minecraft_dir(), self.home / "custom")

    def test_linux_defaults_to_dot_minecraft(self):
        self.assertEqual(sources.minecraft_dir(), self.home / ".minecraft")

    def test_linux_flatpak(self):
        d = self.home / ".var/app/com.mojang.Minecraft/.minecraft"
        d.mkdir(parents=True)
        self.assertEqual(sources.minecraft_dir(), d)

    def test_linux_snap(self):
        d = self.home / "snap/mc-installer/current/.minecraft"
        d.mkdir(parents=True)
        self.assertEqual(sources.minecraft_dir(), d)

    def test_linux_official_launcher_beats_flatpak(self):
        (self.home / ".minecraft").mkdir()
        (self.home / ".var/app/com.mojang.Minecraft/.minecraft").mkdir(parents=True)
        self.assertEqual(sources.minecraft_dir(), self.home / ".minecraft")

    def test_linux_snap_numbered_revision(self):
        d = self.home / "snap/mc-installer/665/.minecraft"
        (d / "versions").mkdir(parents=True)
        self.assertEqual(sources.minecraft_dir(), d)

    def test_used_snap_beats_empty_dot_minecraft(self):
        # e.g. ~/.minecraft/resourcepacks made by an earlier --install, while the game runs from Snap
        (self.home / ".minecraft/resourcepacks").mkdir(parents=True)
        d = self.home / "snap/mc-installer/665/.minecraft"
        d.mkdir(parents=True)
        (d / "launcher_profiles.json").write_text("{}")
        self.assertEqual(sources.minecraft_dir(), d)

    def test_used_dot_minecraft_beats_snap(self):
        (self.home / ".minecraft/versions").mkdir(parents=True)
        (self.home / "snap/mc-installer/665/.minecraft/versions").mkdir(parents=True)
        self.assertEqual(sources.minecraft_dir(), self.home / ".minecraft")

    def test_macos_unchanged(self):
        with mock.patch.object(sources.sys, "platform", "darwin"):
            self.assertEqual(sources.minecraft_dir(), self.home / "Library/Application Support/minecraft")


class FindJarTests(unittest.TestCase):
    def test_skips_newer_jar_without_textures(self):
        with tempfile.TemporaryDirectory() as d:
            mc = Path(d)
            vanilla = mc / "versions/26.4.1/26.4.1.jar"
            loader = mc / "versions/fabric-loader-0.20.1-26.4.1/fabric-loader-0.20.1-26.4.1.jar"
            make_jar(vanilla, True)
            make_jar(loader, False)
            os.utime(vanilla, (1, 1))           # loader jar is the newest
            self.assertEqual(sources.find_minecraft_jar(mc), vanilla)

    def test_picks_requested_version(self):
        with tempfile.TemporaryDirectory() as d:
            mc = Path(d)
            old = mc / "versions/26.3/26.3.jar"
            new = mc / "versions/26.4.1/26.4.1.jar"
            make_jar(old, True)
            make_jar(new, True)
            os.utime(old, (1, 1))
            self.assertEqual(sources.find_minecraft_jar(mc), new)
            self.assertEqual(sources.find_minecraft_jar(mc, version="26.3"), old)
            self.assertIsNone(sources.find_minecraft_jar(mc, version="1.0"))

    def test_none_when_only_loader_jars(self):
        with tempfile.TemporaryDirectory() as d:
            mc = Path(d)
            make_jar(mc / "versions/fabric/fabric.jar", False)
            self.assertIsNone(sources.find_minecraft_jar(mc))


if __name__ == "__main__":
    unittest.main()
