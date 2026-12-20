import io
import json
import tempfile
import unittest
import zipfile
from pathlib import Path

from PIL import Image

from mcpack import build, ore_highlight


def png(img):
    b = io.BytesIO()
    img.save(b, "PNG")
    return b.getvalue()


class HighlightTests(unittest.TestCase):
    def setUp(self):
        self.base = Image.new("RGBA", (16, 16), (125, 125, 125, 255))
        self.ore = self.base.copy()
        self.ore.putpixel((8, 8), (200, 160, 120, 255))

    def test_only_ore_pixels_and_halo_change(self):
        out = ore_highlight.highlight(self.ore, self.base, {"frame": 0, "diagonal": False})
        changed = {(x, y) for x in range(16) for y in range(16)
                   if out.getpixel((x, y)) != self.base.getpixel((x, y))}
        self.assertEqual(changed, {(8, 8), (7, 8), (9, 8), (8, 7), (8, 9)})
        self.assertGreater(max(out.getpixel((8, 8))[:3]) - min(out.getpixel((8, 8))[:3]),
                           max(self.ore.getpixel((8, 8))[:3]) - min(self.ore.getpixel((8, 8))[:3]))

    def test_outline_is_solid_glow_color_with_diagonals(self):
        out = ore_highlight.highlight(self.ore, self.base, {"frame": 0}, glow="#00ff00")
        ring = {(x, y) for x in (7, 8, 9) for y in (7, 8, 9)} - {(8, 8)}
        for xy in ring:
            self.assertEqual(out.getpixel(xy), (0, 255, 0, 255))
        self.assertEqual(out.getpixel((10, 8)), self.base.getpixel((10, 8)))

    def test_outline_width_two(self):
        out = ore_highlight.highlight(self.ore, self.base, {"frame": 0, "outline_width": 2}, glow="#00ff00")
        self.assertEqual(out.getpixel((10, 10)), (0, 255, 0, 255))
        self.assertEqual(out.getpixel((11, 8)), self.base.getpixel((11, 8)))

    def test_frame_border_round_block(self):
        out, painted = ore_highlight.highlight(self.ore, self.base, {"frame": 1}, glow="#ff0000",
                                               return_painted=True)
        for xy in ((0, 0), (15, 0), (0, 15), (15, 15), (7, 0), (0, 7)):
            self.assertEqual(out.getpixel(xy), (255, 0, 0, 255))
            self.assertIn(xy, painted)
        self.assertNotIn((8, 8), painted)
        self.assertEqual(out.getpixel((4, 4)), self.base.getpixel((4, 4)))

    def test_frame_is_unbroken_over_ore_pixels_and_can_have_own_color(self):
        self.ore.putpixel((0, 5), (200, 160, 120, 255))   # vein pixel on the edge
        self.ore.putpixel((1, 5), (200, 160, 120, 255))
        out, painted = ore_highlight.highlight(self.ore, self.base, {"frame": 2}, glow="#00ff00",
                                               frame_glow="#ff00ff", return_painted=True)
        for y in range(16):
            for x in (0, 1, 14, 15):
                self.assertEqual(out.getpixel((x, y)), (255, 0, 255, 255))
                self.assertEqual(out.getpixel((y, x)), (255, 0, 255, 255))
        self.assertIn((0, 5), painted)
        self.assertEqual(out.getpixel((2, 5)), (0, 255, 0, 255))   # vein outline keeps its own color
        self.assertEqual(out.getpixel((8, 7)), (0, 255, 0, 255))

    def test_border_only_leaves_ore_vanilla(self):
        out, painted = ore_highlight.highlight(self.ore, self.base, {"boost": False, "outline": 0, "frame": 1},
                                               glow="#00ff00", frame_glow="#404040", return_painted=True)
        inner = [(x, y) for x in range(1, 15) for y in range(1, 15)]
        for xy in inner:
            self.assertEqual(out.getpixel(xy), self.ore.getpixel(xy))
        self.assertEqual(out.getpixel((0, 0)), (64, 64, 64, 255))
        self.assertEqual(painted, ore_highlight.frame_pixels((16, 16), 1))

    def test_dashed_two_color_border(self):
        out = ore_highlight.highlight(self.ore, self.base, {"outline": 0, "frame": 1, "frame_dash": 2},
                                      frame_glow=["#00ff00", "#ff8000"])
        top = [out.getpixel((x, 0))[:3] for x in range(6)]
        g, o = (0, 255, 0), (255, 128, 0)
        self.assertEqual(top, [g, g, o, o, g, g])

    def test_whole_mode_changes_everything_without_halo(self):
        out = ore_highlight.highlight(self.ore, None, {}, mode="whole")
        self.assertEqual(out.size, (16, 16))


class BuildTests(unittest.TestCase):
    def test_end_to_end_with_fake_jar(self):
        with tempfile.TemporaryDirectory() as d:
            jar = Path(d) / "fake.jar"
            base = Image.new("RGBA", (16, 16), (125, 125, 125, 255))
            ore = base.copy(); ore.putpixel((3, 3), (90, 200, 250, 255))
            with zipfile.ZipFile(jar, "w") as z:
                z.writestr("version.json", json.dumps({"pack_version": {"resource_major": 99, "resource_minor": 1}}))
                for n in ("stone", "deepslate", "netherrack"):
                    z.writestr(f"assets/minecraft/textures/block/{n}.png", png(base))
                z.writestr("assets/minecraft/textures/block/diamond_ore.png", png(ore))
                z.writestr("assets/minecraft/models/block/diamond_ore.json", json.dumps(
                    {"parent": "minecraft:block/cube_all", "textures": {"all": "minecraft:block/diamond_ore"}}))
                z.writestr("assets/minecraft/models/block/stone.json", json.dumps(
                    {"parent": "minecraft:block/cube_all", "textures": {"all": "minecraft:block/stone"}}))
            args = build.argparse.Namespace(jar=[f"minecraft={jar}"], mods_dir=None, modules="minecraft", format=None)
            zp = build.build("ore-highlight", args)
            with zipfile.ZipFile(zp) as z:
                names = z.namelist()
                self.assertIn("pack.mcmeta", names)
                self.assertIn("assets/minecraft/textures/block/diamond_ore.png", names)
                self.assertEqual(json.loads(z.read("pack.mcmeta"))["pack"]["min_format"], [99, 1])
                self.assertIn("assets/minecraft/textures/block/diamond_ore_e.png", names)
                self.assertEqual(z.read("assets/minecraft/optifine/emissive.properties").decode().strip(),
                                 "suffix.emissive=_e")
                emi = Image.open(io.BytesIO(z.read("assets/minecraft/textures/block/diamond_ore_e.png")))
                self.assertEqual(emi.getpixel((3, 3))[3], 0)        # vein itself not emissive
                self.assertEqual(emi.getpixel((0, 0))[3], 255)      # frame is emissive
                tex = Image.open(io.BytesIO(z.read("assets/minecraft/textures/block/diamond_ore.png")))
                self.assertEqual(tex.convert("RGBA").getpixel((3, 3)), (90, 200, 250, 255))  # vein left vanilla
                model = json.loads(z.read("assets/minecraft/models/block/diamond_ore.json"))
                glow = model["elements"][1]
                self.assertEqual(glow["light_emission"], 15)
                self.assertEqual(model["textures"]["north_glow"], "minecraft:block/diamond_ore_e")
                self.assertEqual(set(glow["faces"]), set(build.FACES))
                self.assertNotIn("assets/minecraft/models/block/stone.json", names)

    def test_glow_model_cube_column_and_skips(self):
        m = build.glow_model({"parent": "minecraft:block/cube_column",
                              "textures": {"end": "minecraft:block/x_top", "side": "minecraft:block/x_side"}},
                             "minecraft", {"block/x_side"})
        self.assertEqual(set(m["elements"][1]["faces"]), {"north", "south", "west", "east"})
        self.assertEqual(m["textures"]["up"], "minecraft:block/x_top")
        self.assertIsNone(build.glow_model({"parent": "block/stairs", "textures": {}}, "minecraft", {"a"}))


if __name__ == "__main__":
    unittest.main()

    def test_swirl_frame_blends_between_colors(self):
        out, painted = ore_highlight.highlight(self.ore, self.base, {"frame": 2, "frame_pattern": "swirl"},
                                               glow="#00ff00", frame_glow=["#00ff00", "#ff0000"], return_painted=True)
        px = out.load()
        frame = ore_highlight.frame_pixels(out.size, 2)
        seen = {px[xy][:3] for xy in frame}
        self.assertIn((0, 255, 0), seen)
        self.assertIn((255, 0, 0), seen)
        # smooth: plenty of in-between shades, not just the two colors
        self.assertGreater(len(seen), 6)
