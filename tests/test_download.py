from __future__ import annotations

import hashlib
import io
import json
import os
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

from mcpack import sources


def jar_bytes():
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        z.writestr("assets/minecraft/textures/block/stone.png", b"x")
    return b.getvalue()


class FakeOpener:
    def __init__(self, jar: bytes, sha1: str | None = None, version: str = "26.4.1"):
        self.urls = []
        self.pages = {
            sources.VERSION_MANIFEST: json.dumps({"versions": [
                {"id": version, "url": "https://piston-meta.mojang.com/v1/packages/x/26.4.1.json"}]}).encode(),
            "https://piston-meta.mojang.com/v1/packages/x/26.4.1.json": json.dumps({"downloads": {"client": {
                "url": "https://piston-data.mojang.com/v1/objects/y/client.jar",
                "sha1": sha1 or hashlib.sha1(jar).hexdigest(), "size": len(jar)}}}).encode(),
            "https://piston-data.mojang.com/v1/objects/y/client.jar": jar,
        }

    def __call__(self, url):
        self.urls.append(url)
        return io.BytesIO(self.pages[url])


class DownloadTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        for p in (mock.patch.dict(os.environ, {"XDG_CACHE_HOME": self.tmp.name}),
                  mock.patch.object(sources.sys, "platform", "linux")):
            p.start()
            self.addCleanup(p.stop)

    def test_downloads_verifies_and_caches(self):
        jar = jar_bytes()
        opener = FakeOpener(jar)
        path = sources.download_client_jar("26.4.1", opener=opener, log=lambda *_: None)
        self.assertEqual(path, Path(self.tmp.name) / "mcpack" / "minecraft" / "26.4.1.jar")
        self.assertEqual(path.read_bytes(), jar)
        self.assertTrue(all("mojang.com" in u for u in opener.urls))
        self.assertEqual(sources.cached_minecraft_jar("26.4.1"), path)
        self.assertEqual(sources.cached_minecraft_jar(), path)
        # second call reuses the cache without fetching the jar again
        opener2 = FakeOpener(jar)
        sources.download_client_jar("26.4.1", opener=opener2, log=lambda *_: None)
        self.assertNotIn("https://piston-data.mojang.com/v1/objects/y/client.jar", opener2.urls)

    def test_sha1_mismatch_is_rejected_and_not_saved(self):
        opener = FakeOpener(jar_bytes(), sha1="0" * 40)
        with self.assertRaises(RuntimeError):
            sources.download_client_jar("26.4.1", opener=opener, log=lambda *_: None)
        self.assertIsNone(sources.cached_minecraft_jar("26.4.1"))

    def test_unknown_version(self):
        with self.assertRaises(RuntimeError):
            sources.download_client_jar("1.0.0-nope", opener=FakeOpener(jar_bytes()), log=lambda *_: None)


if __name__ == "__main__":
    unittest.main()
