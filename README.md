# minecraft-resource-packs

A monorepo of Minecraft Java resource packs. Each pack lives in `packs/<id>/` and is built
into `dist/<id>.zip`.

**No Mojang or mod artwork is stored in this repo.** Packs are generated at build time from
the jars already on your machine (your Minecraft version jar, your mods folder).

## Packs

| Pack | What it does |
| --- | --- |
| `ore-highlight` | Leaves ores looking vanilla but draws a 1px glowing border in each ore's color round the block (copper alternates green and orange), so ores are easy to spot even in dark caves. Vein outlines and a saturation boost can be turned back on in `pack.json`. |

## Quick start

```sh
python3 -m pip install -r requirements.txt
python3 -m mcpack.build ore-highlight --install   # builds dist/ore-highlight.zip and copies it to your resourcepacks folder
python3 -m unittest discover -s tests -t .        # tests
```

The Minecraft jar is auto-detected from `<minecraft dir>/versions` (newest one). Override with
`--jar minecraft=/path/to/1.x.jar`. The pack format is read from that jar; if that fails, pass
`--format MAJOR[.MINOR]`.

## Supporting another mod

Each pack has one JSON file per namespace in `packs/<id>/modules/`. To add a mod:

1. Copy `packs/ore-highlight/modules/example-mod.json.disabled` to `<modid>.json`.
2. Set `namespace` to the mod id and list its ore textures (paths are relative to
   `assets/<modid>/textures/`). `base` names a host block from `bases`; prefix a base path with
   `minecraft:` to borrow vanilla stone etc. Use `"mode": "whole"` for blocks that are entirely ore.
3. Build. Modules whose jar isn't found are skipped, so you can keep many modules committed and
   only the ones you have installed get built. Point at jars with `--mods-dir` or `--jar <modid>=PATH`.

Tune the look globally in `pack.json` (`style`), per module, or per ore: `boost` (vein saturation/contrast on or off), `saturation`, `contrast`,
`outline` (0..1 blend toward the glow color), `outline_width` (pixels), `diagonal`, `frame` (border
width in pixels, 0 for none), `threshold`, plus optional per-ore `glow` and `frame_glow` colors
(`frame_glow` colors the block border and defaults to `glow`; a list of colors makes a dashed border,
with `frame_dash` setting the dash length). Set `"emissive": true`
in `pack.json` to make the outlines glow in the dark: it writes `_e.png` overlays (used by OptiFine)
and, for full-cube blocks, block models that draw the overlay again at full brightness in vanilla.

## Adding a new pack

Create `packs/<new-id>/pack.json` plus a `modules/` folder. Shared tooling is in `mcpack/`
(`sources.py` reads jars, `build.py` assembles the zip); a new kind of texture effect is a new module
next to `ore_highlight.py`.

## Layout

```
mcpack/                  shared build tooling
packs/ore-highlight/     pack.json + modules/<namespace>.json
tests/
build/, dist/            generated, git-ignored
```
