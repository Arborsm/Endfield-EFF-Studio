# Endfield Studio

**English** | [简体中文](README.zh-CN.md)

[![Release](https://img.shields.io/github/v/release/Arborsm/Endfield-Studio?label=Release)](https://github.com/Arborsm/Endfield-Studio/releases/latest)
[![CI Check](https://github.com/Arborsm/Endfield-Studio/actions/workflows/check.yml/badge.svg)](https://github.com/Arborsm/Endfield-Studio/actions/workflows/check.yml)
[![Nightly](https://github.com/Arborsm/Endfield-Studio/actions/workflows/nightly.yml/badge.svg)](https://github.com/Arborsm/Endfield-Studio/releases/tag/nightly)
[![License: AGPL-3.0](https://img.shields.io/badge/License-AGPL--3.0-blue.svg)](LICENSE)
[![Platform](https://img.shields.io/badge/Platform-Windows%20x64%20%7C%20Linux%20x64%20%2B%20Wine-informational)](docs/linux.md)

**Endfield Studio (`v1.1.0`)** is the all-in-one multi-ecosystem mod workbench for *Arknights: Endfield*, uniting **EFF**, **EFMI (XXMI Launcher)**, and **BEM (Better Endfield Next)** in a single Tauri 2 desktop application:

- **Unified 3-Ecosystem Hub**: side-by-side loader status matrix, one-click runtime install/update/toggle, and a shared Mod Library across EFF, EFMI, and BEM.
- **Dual Conversion Engines**: general **EFMI/XXMI → EFF Format 3** pipeline (37+ playable characters, alternate/boss targets, and all **87 catalog weapons**) plus a zero-Blender **pure-Python EFMI/XXMI → BEM 1.0 / 1.1 / 1.3** fast converter.
- **Offline-First 3D Studio Viewer**: direct preview of EFF, EFMI, and BEM packages alongside official operators, weapons, NPCs, and facilities — complete with local VFS skeletal animations, 94 bone-driven facial expressions, persistent companions, synced multilingual audio, and Warfarin toon shading.
- **GameBanana Micro-Client & Smart Download Router**, **Cache & Storage Manager**, **In-Game `END` Mod Switcher Overlay**, **Standalone CLI**, and **Linux Desktop + Wine Support**.

Architecture & pipeline docs: [Multi-Ecosystem Architecture](docs/ecosystem-architecture.md) · [EFMI → EFF Conversion Pipeline](docs/conversion-pipeline.md) · [BEM Pure-Python Pipeline](docs/bem-pipeline.md) · [Linux & Wine Guide](docs/linux.md).

<img src="docs/screenshots/01-home.png" width="860" alt="Endfield Studio v1.1.0 unified 3-ecosystem overview home">
<p><sub>Unified 3-Ecosystem Overview Home — live loader matrix (EFF / EFMI / BEM), coexistence checks, update radar, and quick launch actions</sub></p>

---

## Unified 3-Ecosystem Mod Library (`EFF` · `EFMI` · `BEM`)

Manage every *Endfield* mod ecosystem through one modular library interface (`4:3` HiDPI virtualized cover grid & compact list view, collapsible character filter rail, search, and one-click preview in the 3D Viewer):

- **Runtime Loader Control**: toggle `eff.dll` (`EFF`), manage `Better Endfield Next` `runtime.ini` + `xinput1_4.dll` proxy (`BEM`), or launch via `XXMI Launcher` (`EFMI`) with automatic coexistence conflict warnings.
- **Conflict Detection, Exclusive Mode & Profiles**: highlights multi-active mods on the same character, enforces optional **Exclusive per Character** switching, and saves/applies full **Mod Profiles** (backing up and restoring per-mod EFF `state.ini` switch & slider states).
- **Ecosystem-Native Power Tools**:
  - **EFF**: active (`plugin\mods\`) + standby (`plugin\mod_library\`) management, stale-export badges, inline `[KeySwitch*]` hotkey/label editing without reconversion, and optional BC7/BC5 texture VRAM downscaling with one-click restore.
  - **BEM**: built-in **BEM 1.0 appearance, BEM 1.1 `option_groups`, and BEM 1.5 `driver_hotkeys`** preset editor written straight to `runtime.ini`.
  - **EFMI**: auto-detects the XXMI `Mods` directory (`DISABLED ` prefix toggles) with one-click dispatch to either the EFF Workspace, Batch Queue, or BEM Fast Converter.

<a href="docs/screenshots/04-mod-library.png"><img src="docs/screenshots/04-mod-library.png" width="860" alt="Unified Mod Library with 4:3 cover cards, character rail, and profile bar"></a>
<p><sub>Unified Mod Library — 4:3 HiDPI cover cards, character filter rail, conflict detection, and Profile presets</sub></p>

---

## Dual Conversion Engines

### 1. `EFMI/XXMI → EFF Format 3` Full Reconstruction Pipeline

Drop a folder or `.7z` / `.zip` / `.rar` archive (including multi-mod bundles sharing ancestor/sibling `namespace` controllers) — the target character or weapon is auto-detected offline via `config/character_fingerprints.json` mesh/IB CRC32C fingerprints:

- **Full Target Coverage**: supports all **37+ playable characters**, alternate/enemy forms (`zhuangfangyi_ult`, `si_boss` mapped-bone compute pass), and all **87 catalog weapons (`wpn_*`)** via `0`-armature static `MeshS_*` reconstruction and auxiliary `ib_skip_only` sight/part hiding.
- **General 3DMigoto Semantic Engine & Finite-Domain Visibility Solver**: full boolean/relational/arithmetic AST (`||`, `&&`, `!(A || B)`, `< <= > >=`, float cycle switches `float_key_swaps`, `persist` defaults) decomposed into mutually disjoint Cartesian boxes — zero `CONDITION_OR_OVERLAP` drops and zero multi-mesh z-fighting.
- **Dynamic Cutouts, Compute Bakes & Multi-Slot Materials**: DirectX-UV `ps-t61`/`ps-t116` `FXMap`/`Cutout` triangle mask compaction; pre-Blender compute-shader diffuse overlay baking; compound multi-slot material variants (`_BaseMap`, `_BumpMap`/`_SplitNormalMap`, `_MetallicGlossMap`, `_HighlightMap`/`_LineMap`, `_EmissionMap` with `_UseEmission=1` activation); conditional official texture hash overrides; and float-cycle `EFMITTL` translucent cloth baking.
- **Lossless Normals, Tangents & Driven Morphs**: preserves 10-bit octahedral normals and bit-30 packed tangents (`preserve_normals=True`), exports GIMI/compute sparse shape keys as Format-3 `[Control*]` sliders (`max > 1.0` supported), compiles `[Present]` outfit-driven anti-clipping morphs into `[Parameter*]`/`[Binding*]` expressions, and verifies exports in a single cached Blender 5.2 session with the 3-script offline audit gate.

### 2. Pure-Python `EFMI/XXMI → BEM 1.0 / 1.1 / 1.3` Fast Converter

Convert EFMI mods into validated `.bem` packages in seconds **without launching Blender** (reachable from the BEM Convert page or via card shortcuts in the EFMI and EFF libraries):

- **Merged-Skeleton Remapping & Split Donor Inference**: passthroughs `vb0`/`vb1` streams, remaps 16-bit merged-skeleton `vb2` indices into compact per-mesh `<= 256` native BEM palettes (`unorm16×4` weights summing to `65535`), and infers split-IB bone donors.
- **Composable Options & Body Sliders**: compiles EFMI switches into BEM 1.1 `option_groups` + `component_rules` and packed shape keys into BEM 1.3 `sparse-position-f32` `mesh_deformations`, packing via `BemConverter.exe` or the built-in pure-Python Zstd writer.

<table>
<tr>
<td><img src="docs/screenshots/02-workspace.png" width="480" alt="EFF Conversion Workspace inspecting components, switches, and character"></td>
<td><img src="docs/screenshots/03-batch-queue.png" width="480" alt="Batch Queue with per-mod auto-detection"></td>
</tr>
<tr>
<td align="center"><sub>EFF Convert Workspace — component/switch inspection, overrides & health summary</sub></td>
<td align="center"><sub>Batch Queue — multi-mod drag-and-drop with per-row target auto-detection</sub></td>
</tr>
</table>

---

## Offline-First 3D Studio Viewer

Inspect **EFF**, **EFMI**, and **BEM** mods alongside dynamically discovered official operators (37 playable operators), catalog weapons, NPCs, and facilities in a studio-grade viewport:

- **Offline Local VFS Animation, Facial & Companion Decoding**: decodes ACL v10 skeletal animations (`< 1e-5` error vs reference GLB), UI `AnimatorController` state-machine montages (Overview / Weapon / Equip / Skill / Combat), **94 bone-driven facial expressions** + combat emotion curves, **persistent companions on independent rigs** (e.g. Ardelia's pink sheep), weapon sockets, and synced CN/EN/JP/KR motion audio directly from your local Endfield installation — falling back to `studio.warfarin.wiki` automatically only when local game assets are unavailable.
- **Game-Accurate Warfarin Toon Shading**: `1024×32` 3D `_ShadowLutTex`, Kajiya-Kay dual-band hair anisotropy (`_LineMap` + `_SpecRampMap`), stencil eye-through-hair & dual-pass `hairt` bangs, view-angle `_SilkStockings` dye, iris `_MatcapTex`, strict `_UseEmission` gating, and AP1 filmic display mapping.
- **Mod Authoring Utilities**: toggle switches and morph sliders live (persisting `state.ini`), click **Compare Vanilla** to A/B against the unmodded operator, or click **Set as Cover** to write a crisp `4:3` `preview.jpg` straight into the mod package.

<img src="docs/screenshots/11-viewer.png" width="860" alt="3D Studio Viewer showing Ardelia playing Overview with her pink sheep companion">
<p><sub>3D Studio Viewer — Ardelia (<code>chr_0025_ardelia</code>) playing Overview with her independent-rig pink sheep companion, toon shading, and monochrome studio panels</sub></p>

---

## GameBanana Browser & Smart Download Router

Browse the *Arknights: Endfield* GameBanana catalog directly inside Studio with category/character filters, full-res image galleries, changelogs, and nested comment replies. Pick your target ecosystem (**EFF**, **EFMI**, or **BEM**) — the persistent Download Center extracts archives safely, imports ready packages, or routes EFMI packs straight into conversion (with one-click redeploy if you change your mind, without re-downloading).

<table>
<tr>
<td><img src="docs/screenshots/07-gamebanana.png" width="480" alt="GameBanana mod feed with category and character filters"></td>
<td><img src="docs/screenshots/08-gb-detail.png" width="480" alt="GameBanana mod detail page with gallery and files"></td>
</tr>
<tr>
<td align="center"><sub>GameBanana Feed — category, sort & character filters</sub></td>
<td align="center"><sub>Mod Detail — hero gallery, file list & target ecosystem selector</sub></td>
</tr>
<tr>
<td><img src="docs/screenshots/09-gb-comments.png" width="480" alt="GameBanana nested comment threads"></td>
<td><img src="docs/screenshots/10-download-center.png" width="480" alt="Async Download Center drawer"></td>
</tr>
<tr>
<td align="center"><sub>Comments — nested reply threads & author badges</sub></td>
<td align="center"><sub>Download Center — async progress, auto-routing & one-click redeploy</sub></td>
</tr>
</table>

---

## Toolchain, Storage Manager & Diagnostics

The **Dependencies** page organizes runtimes and build tools across `EFF`, `EFMI`, and `BEM` tabs (Blender 5.2.5 portable, continuous-channel `EFF_Blender`, `AnimeStudio`, EFF Runtime, `eff_mod_switcher.dll`, `XXMI Launcher`, `Better Endfield Next`, and `BEM-Tools`), paired with a categorized **Cache & Storage Management** card and a full **Diagnostics & Logs** view (one-click diagnostic `.zip` bundling session logs, audit reports, and game-side plugin logs).

<table>
<tr>
<td><img src="docs/screenshots/05-dependencies.png" width="480" alt="Dependencies and Cache/Storage Management page"></td>
<td><img src="docs/screenshots/06-logs.png" width="480" alt="Diagnostics and real-time job logs page"></td>
</tr>
<tr>
<td align="center"><sub>Dependencies & Storage — per-ecosystem toolchain tabs & safe cache cleanup</sub></td>
<td align="center"><sub>Diagnostics & Logs — live task output, warning filter & diagnostic ZIP export</sub></td>
</tr>
</table>

---

## In-Game Mod Switcher (`eff_mod_switcher.dll`)

Press **`END`** in-game (customizable via `toggle_key` in `plugin\eff_mod_switcher.ini`) to open the native overlay:

- **3-Column Lock-Free Card Grid & Full-Screen Lightbox**: streams `preview.jpg` covers into memory without holding Windows file locks; click any cover zoom icon to inspect full-screen.
- **Mutually-Exclusive Hot Reload**: swaps active skins per character via zero-lock `mod.ini.off` staging and triggers `AP_ReloadConfig` automatically.
- **Inline Switches, Body Sliders & Global Hotkey Shield**: toggle `[KeySwitch*]` states and drag `[ShapeControl*]` sliders right inside the active card drawer via the official EFF v2.0.19+ Control API (`EFF_InvokeModBinding` / `EFF_SetModControlValue`), while blocking stray physical mod hotkeys by default.

<table>
<tr>
<td><img src="docs/screenshots/12-switcher-overlay.png" width="590" alt="In-game EFF Mod Switcher overlay"></td>
<td><img src="docs/screenshots/13-switcher-lightbox.png" width="370" alt="In-game switcher full-screen cover lightbox"></td>
</tr>
<tr>
<td align="center"><sub>In-game <code>END</code> overlay — 3-column cards, inline switches & sliders</sub></td>
<td align="center"><sub>Full-screen cover preview lightbox</sub></td>
</tr>
</table>

Full plugin guide: **[EFF Mod Switcher README](plugins/eff-mod-switcher/README.md)**.

---

## Quick Start

### Option 1: Portable Release (Recommended)

1. Download **`Endfield-Studio-v1.1.0-win64-tauri.zip`** from **[GitHub Releases](https://github.com/Arborsm/Endfield-Studio/releases/latest)** and extract it anywhere (upgrading over an older portable folder or `%APPDATA%\Endfield-EFF-Studio` config migrates automatically).
2. Launch **`Endfield-Studio.exe`**.
3. Open **Dependencies** to install or update your chosen ecosystem runtimes (`EFF` / `EFMI` / `BEM`), toolchain components, and the in-game switcher with one click.

> **Linux (`x86_64` + Wine)**: build or extract `Endfield-Studio-v1.1.0-linux-x64-tauri` and run `./Endfield-Studio.sh`. The Tauri desktop UI and Python backend run natively while Windows-only tools (`blender.exe`, `AnimeStudio`, `texconv.exe`) run seamlessly under Wine. See **[docs/linux.md](docs/linux.md)**.

### Option 2: Run from Source

```powershell
# 1. Clone the repository (with upstream reference submodules)
git clone --recurse-submodules https://github.com/Arborsm/Endfield-Studio.git
cd Endfield-Studio

# 2. Install Python (3.12 / 3.13) & frontend dependencies
pip install -r requirements.txt
pnpm --dir apps/studio-desktop install

# 3. Launch the Tauri 2 desktop Studio in development mode
pnpm --dir apps/studio-desktop tauri dev
```

### Standalone CLI (`efmi2eff-cli` / `studio.cli.*`)

```powershell
# Convert an EFMI/XXMI character or weapon mod to EFF Format 3 with full Blender audits
python -m studio.cli.convert `
  --mod inputs/efmi-mods/<mod-folder> `
  --install "E:\Games\GRYPHLINK\games\Arknights Endfield\plugin\mod_library" `
  --audit --yes --non-interactive

# Convert an EFMI/XXMI character mod to BEM (.bem 1.0 / 1.1 / 1.3) in pure Python (no Blender)
python -m studio.cli.convert_bem `
  --mod inputs/efmi-mods/<mod-folder> `
  --deploy --auto-enable
```

Common `studio.cli.convert` (`efmi2eff-cli.exe`) flags:

```text
--mod <path>                 EFMI/XXMI source mod directory (required)
--character <id>             character or wpn_* id (auto-detected from mesh/IB fingerprint when omitted)
--eff <path>                 official unpacked .eff source; generated on demand when missing
--out <path>                 output package directory (default outputs/exports/<name>)
--install <path>             install directly into mods/ or mod_library/ (writes mod.ini.off for mod_library)
--lods 0,1,2,3               official LOD targets to publish to (default 0,1,2,3)
--audit                      run the 3-script Blender audit gate + mod.ini hotkey/texture verification
--max-texture-size <px>      optional DDS VRAM cap (e.g. 2048 or 1024)
--physics off|inherit        experimental official physics inheritance
--no-switches / --no-colors  disable hotkey switches / colour-variant generation
--no-ttl                     disable automatic EFMITTL translucent cloth handling
--switch-key '$var=KEY'      override a switch hotkey (repeatable)
--switch-label '$var=Label'  override a switch display label (repeatable)
--yes --non-interactive      auto-confirm toolchain downloads and never prompt
--lang system|zh-CN|en-US    override CLI progress/report language for this run
```

---

## Repository Layout & Building

- `studio/` — Python product runtime: `ecosystems/` (`eff`, `efmi`, `bem` adapters), `pipeline/` (`efmi` semantic parser/decoder, `blender` fast reconstruction/export/audits, `shared` bone-slot mapper), `viewer/` (package descriptor, offline VFS ACL/facial/companion decoders, Warfarin fallback), `server/` (isolated-stdout JSON-RPC sidecar), `core/`, `deps/`, `cli/`, and `i18n/`.
- `apps/studio-desktop/` — Tauri 2 (Rust) + React 19 + Fluent UI v9 + Three.js desktop shell (`src/pages/library/` unified library, `src/viewer/` toon renderer & motion player, `src/rpc/schema.ts` typed 83-method RPC contract, `scripts/capture-readme.mjs` automated screenshot harness).
- `plugins/eff-mod-switcher/` — C++17 Win32/GDI+ in-game overlay plugin (`eff_mod_switcher.dll`), offline previewer, and 64-assertion core test suite.
- `locales/` — bilingual `zh-CN` / `en-US` catalogs for Studio, the Switcher DLL, and the Blender material preview add-on (validated together with desktop `en.json`/`zh-CN.json` via `python scripts/check_i18n.py`).
- `packaging/` — PyInstaller specs (`studio-backend.spec`, `efmi2eff-cli.spec`) and portable release assemblers (`build_tauri_release.ps1`, `build_tauri_release.sh`, `linux-launcher.sh`). `tools/` retains only the `convert_mod.py` CLI freeze shim.

```powershell
# Build C++ in-game switcher + run offline core tests
cmd /c plugins\eff-mod-switcher\build.bat

# Assemble full Windows portable release ZIP (freezes sidecar + CLI, builds Tauri, runs frozen smoke test)
powershell -ExecutionPolicy Bypass -File packaging/build_tauri_release.ps1 -Zip
```

- [`.github/workflows/check.yml`](.github/workflows/check.yml) — push/PR full-stack gate: C++ plugin build & tests, Python compile + unit tests, 4-catalog i18n check, frontend `typecheck`/`vitest`/`vite build`, and Rust `cargo fmt`/`clippy -D warnings`.
- [`.github/workflows/release.yml`](.github/workflows/release.yml) — `v*` tag release builder; extracts release notes from [`CHANGELOG.md`](CHANGELOG.md).
- [`.github/workflows/nightly.yml`](.github/workflows/nightly.yml) — daily rolling `nightly` pre-release from `main`.

## Documentation

- [Multi-Ecosystem Architecture (`EFF` / `EFMI` / `BEM`)](docs/ecosystem-architecture.md) · [Three-Ecosystem Technical Survey](docs/endfield-studio-ecosystem-survey.md)
- [EFMI/XXMI → EFF Format 3 Conversion Pipeline](docs/conversion-pipeline.md) · [EFMI/XXMI Input Format Reference](docs/efmi-input-format.md) · [BEM Pure-Python Pipeline](docs/bem-pipeline.md)
- [3D Studio Viewer & Ardelia Verification Notes](docs/ardelia-viewer.md) · [Linux Desktop & Wine Guide](docs/linux.md) · [Sample Verification Status](docs/sample-status.md)
- [EFF Mod Switcher In-Game Plugin Guide](plugins/eff-mod-switcher/README.md) · [Changelog](CHANGELOG.md)

## License & Credits

Released under **[GNU AGPL-3.0](LICENSE)**. Built on top of [EFF](https://github.com/ssice-a/EFF), [EFF-blender](https://github.com/ssice-a/EFF-blender), [AnimeStudio](https://github.com/ssice-a/AnimeStudio), [Better Endfield](https://github.com/Dr-hydra/Better-Endfield), [XXMI Launcher](https://github.com/SpectrumQT/XXMI-Launcher), [EFMI-Package](https://github.com/SpectrumQT/EFMI-Package), and [XXMITools](https://github.com/leotorrez/XXMITools). All *Arknights: Endfield* game assets belong to Hypergryph / GRYPHLINK; no game assets are distributed in this repository.
