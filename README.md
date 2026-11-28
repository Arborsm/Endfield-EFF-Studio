# Endfield EFF Studio v1.0.2

**English** | [中文文档](README.zh-CN.md)

An all-in-one workbench for *Arknights: Endfield* mods: convert **EFMI/XXMI mods to EFF Format 3**, manage your EFF mod library, install runtime dependencies, and switch character skins in-game with the bundled F9 overlay plugin.

---

## Screenshots

### Home — environment check and update center
![Home](docs/screenshots/01-home.png)

### Conversion workspace — mod inspection, character detection, pipeline stages
![Conversion workspace](docs/screenshots/02-workspace.png)

### Batch queue — convert multiple EFMI/XXMI mods in order
![Batch queue](docs/screenshots/03-batch-queue.png)

### Mod library — previews, per-character grouping, one-click enable/disable
![Mod library](docs/screenshots/04-mod-library.png)

### Dependencies and downloads — Blender, EFF_Blender, AnimeStudio, EFF runtime, switcher
![Dependencies](docs/screenshots/05-dependencies.png)

### Task logs — real-time colored console output
![Logs](docs/screenshots/06-logs.png)

### Character picker — all 40+ official characters with source readiness
![Character picker](docs/screenshots/07-character-picker.png)

---

## Features

### 1. Desktop Studio (`Endfield-EFF-Studio.exe` / `studio/gui/main.py`)
- **Home (onboarding & update center)**: four-step environment self-check (auto-detects CN/global game installs via registry and `Player.log`, EFF + F9 plugin readiness, 5 conversion core dependencies, mod library health and conflict warnings), plus a multi-module version radar (checks Studio, EFF framework, F9 switcher, EFF_Blender and AnimeStudio on startup and every 60 minutes, with one-click update or version skipping).
- **Conversion workspace**: drop in a mod for automatic character detection (mesh index fingerprint + folder/INI matching); configure LODs, materials, transparent cloth, switches and physics; runs the offline Blender audit trio by default; installs straight into `<game>\plugin\mod_library\` by default.
- **Batch queue**: drop multiple EFMI/XXMI mods to convert them sequentially with live stage and progress display.
- **Mod library**:
  - Unified management of `<game>\plugin\mods\` (active) and `<game>\plugin\mod_library\` (standby), with preview thumbnails, character grouping, search, one-click enable (mutually exclusive per character) / disable / delete;
  - **Drop EFF archives (`.zip` / `.7z` / `.rar`) or folders** to validate and import them into the library;
  - **Startup scan of `plugin\mods\`**: prompts when unmanaged EFF folders or same-character conflicts are found, with one-click consolidation into the library;
  - **EFMI mods folder auto-detection & batch conversion**: scans XXMI Launcher / EFMI `Mods` paths, filters non-character helper packs and already-imported items, and sends the rest to the batch queue;
  - **In-place hotkey and display-name editing**: click the **Keys** button on any mod with switches to record hotkeys or rename switches, written directly back to `mod.ini` / `mod.ini.off` without reconversion;
  - **Optional texture VRAM optimization**: downscale 8K/4K or uncompressed RGBA8 DDS textures to 2K/1K BC7/BC5 per mod or library-wide (also available in workspace/CLI via `--max-texture-size 2048|1024`), with optional backup and one-click restore.
- **Dependencies & downloads**:
  - One-click detection and install/update of **Blender 5.2.5 Portable**, **EFF_Blender add-on**, **EFF Shared Native Tools**, **AnimeStudio**, and the **Endfield asset index** (prebuilt cloud / local incremental / local package import);
  - One-click install/update/uninstall of the **EFF runtime framework (`eff.dll` + proxy loader)** from GitHub `ssice-a/EFF` (updates back up the original `d3dcompiler_47.dll` and preserve user `eff.ini` and mods);
  - One-click install/update/uninstall of the bundled **EFF Mod Switcher (`eff_mod_switcher.dll` + 43 character avatars)**.
- **Task logs**: real-time colored console output with direct links to output folders.
- **Bilingual UI**: Studio GUI, CLI progress, the Blender preview add-on and the in-game switcher all ship with `zh-CN` / `en-US` catalogs; the GUI language is selectable in the Dependencies page preferences (takes full effect after restart), and the CLI supports `--lang` / `EFMI2EFF_LANG` overrides per run.

### 2. Conversion core (CLI: `efmi2eff-cli.exe` / `studio/cli/convert.py`)
- **Dual input routes**: full support for EFMI object-framework (including Alpha-7/8, MergedSkeleton LOD0, VELO CrossIB, ShapeKeys) and raw XXMI / SSMT CrossIB direct-write packs.
- **Single-session fast pipeline**: cached official character `.blend` files; reconstruction, bone naming, attachment, export and the audit trio all complete in one Blender session.
- **Automatic preview extraction**: scales the source mod's `preview.*` / `1.*` / `cover.*` into `preview.jpg` in the exported package.
- **Unified parsing of classic hotkeys + UI-driven switches**:
  - Supports `[Key*]` sections and key-less on-screen menu/wheel UI variables (e.g. `$\ns\ui_show_*`, `$zfgui_show_*`, `$draw_component_*`, plus single-variable and compound `&&`/`||`/`!=` alias folding in `[CommandListProcessToggles]`);
  - Automatic switch-name cleanup and safe combo-key assignment by mod hash offset, avoiding all EFF global reserved keys.
- **Material and rendering fixes**: automatic `_BaseMap` vs pure-black `_EmissionMap` detection, transparent face overlay (`9750205d`), BC1/BC3 → BC7 transcoding via `texconv`, hair `_DrawUnderBrow` handling, EFMITTL translucent-cloth donor detection and render-queue separation.

### 3. In-game mod switcher (`plugins/eff-mod-switcher/`)
- Press **`F9`** in-game for a 3-column card panel with click-to-zoom previews, mutually-exclusive per-character skin switching with hot reload, inline per-part switches on the active card, and global hotkey conflict blocking enabled by default.
- Full documentation: **[EFF Mod Switcher plugin docs](plugins/eff-mod-switcher/README.md)**.

---

## Quick start

### Option 1: Download the release package (recommended)

Download `Endfield-EFF-Studio-v<version>-win64.zip` from GitHub Releases, extract it, and double-click **`Endfield-EFF-Studio.exe`**. Open the **Dependencies** page to install dependencies, the EFF framework, and the in-game switcher with one click.

### Option 2: Run from source

```powershell
# 1. Install Python dependencies (Python 3.12 / 3.13)
pip install -r requirements.txt

# 2. Start the desktop Studio
python studio/gui/main.py

# 3. Or convert one mod via CLI with the full audit trio
python studio/cli/convert.py `
  --mod inputs/efmi-mods/<mod-folder> `
  --install "E:\Games\GRYPHLINK\games\Arknights Endfield\plugin\mod_library" `
  --audit --yes --non-interactive
```

### Common CLI arguments

```text
--mod <path>                 EFMI/XXMI source mod directory (required)
--character <id>             target character id (auto-detected from mesh fingerprint/name when omitted)
--eff <path>                 official .eff source package; generated with AnimeStudio when missing
--out <path>                 output package directory (default outputs/exports/<name>)
--install <path>             copy result into this directory; targets named mod_library are written as mod.ini.off
--lods 0,1,2,3               official LOD targets to publish to
--audit                      run the Blender audit trio + mod.ini hotkey/texture checks after export
--physics off|inherit        experimental official physics inheritance
--no-switches / --no-colors  disable hotkey switches / colour variants
--no-ttl                     disable automatic TTL translucent material detection
--switch-key '$var=KEY'      override a switch hotkey (repeatable)
--switch-label '$var=Name'   override a switch display name (repeatable)
--yes --non-interactive      auto-confirm dependency downloads and never prompt
--lang system|zh-CN|en-US    override CLI progress/prompt language for this run
```

---

## Internationalization and repository layout

- Studio GUI/CLI catalogs live in `locales/studio/`; the in-game switcher catalog lives in `locales/eff-mod-switcher/`; the Blender material preview add-on catalog lives in `locales/blender-preview/`.
- When adding or editing user-visible text, use lowercase dotted keys and named `{name}` placeholders; write complete sentences and split `key.one` / `key.other` for English plurals — never concatenate half-sentences.
- Keep `zh-CN` and `en-US` in sync for every key and run `python scripts/check_i18n.py` before committing. C++ and Blender generated blocks are covered by unit tests, or check manually with `python scripts/generate_switcher_i18n.py --check` and `python scripts/generate_blender_preview_i18n.py --check`.
- `studio/` contains the product runtime; `scripts/` holds research, batch, audit and legacy prototypes; `blender_addons/` is the standalone Blender preview add-on; `plugins/eff-mod-switcher/` is the C++ in-game plugin.
- `tools/convert_gui.py`, `tools/convert_mod.py` and `tools/dependency_manager.py` are transitional compatibility shims kept for at least one release; new features must not be added under `tools/`.

---

## Building and CI

### Build the in-game plugin (requires Visual Studio 2022/2026 C++ toolchain)

```powershell
cmd /c plugins\eff-mod-switcher\build.bat
```

### Package the full Windows release zip

```powershell
powershell -ExecutionPolicy Bypass -File packaging/build_release.ps1 -Zip
```

Output: `release/Endfield-EFF-Studio-v<version>-win64.zip`. The packaging script generates `eff_preview_materials_addon.zip` from `blender_addons/eff_preview_materials.py` on the fly; the binary zip is no longer committed.

### GitHub Actions CI

Three pipelines with clear responsibilities:
- **Everyday checks** ([`.github/workflows/check.yml`](.github/workflows/check.yml)): runs on every push to `main` and every PR (no PyInstaller packaging, fast) — compiles `eff_mod_switcher` and runs the C++ offline unit tests + Python syntax/unit tests + i18n catalog validation + headless Qt GUI smoke tests;
- **Official release** ([`.github/workflows/release.yml`](.github/workflows/release.yml)): only on `v*` tags (e.g. `v1.0.0`) or manual dispatch; packages the full Studio release plus the standalone plugin package; release notes are extracted from the matching [`CHANGELOG.md`](CHANGELOG.md) section, so update it before every version bump;
- **Nightly** ([`.github/workflows/nightly.yml`](.github/workflows/nightly.yml)): checks `main` for new commits daily at 02:00 (UTC+8), packages and rolls the `nightly` pre-release.

---

## Documentation

- [EFF Mod Switcher in-game plugin usage and development docs](plugins/eff-mod-switcher/README.md)
- [EFMI/XXMI → EFF conversion pipeline technical notes](docs/conversion-pipeline.md)
- [EFMI/XXMI input format facts](docs/efmi-input-format.md)
- [Sample in-game verification and batch audit status](docs/sample-status.md)
- UI screenshots are captured with `scripts/dev/capture_gui_screenshots.py` (offscreen Qt, English UI).

---

## License and credits

This project is released under the **[GNU Affero General Public License v3.0 (AGPL-3.0)](LICENSE)**.

It builds on the open-source upstream toolchain: [EFF](https://github.com/ssice-a/EFF), [EFF-blender](https://github.com/ssice-a/EFF-blender), [AnimeStudio](https://github.com/ssice-a/AnimeStudio), [EFMI-Package](https://github.com/SpectrumQT/EFMI-Package), [XXMITools](https://github.com/leotorrez/XXMITools). Game assets are the property of Hypergryph; this repository does not contain any game assets.
