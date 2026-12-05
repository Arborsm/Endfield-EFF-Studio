# Endfield Studio

**简体中文** | [English](README.md)

[![Release](https://img.shields.io/github/v/release/Arborsm/Endfield-Studio?label=Release)](https://github.com/Arborsm/Endfield-Studio/releases/latest)
[![CI Check](https://github.com/Arborsm/Endfield-Studio/actions/workflows/check.yml/badge.svg)](https://github.com/Arborsm/Endfield-Studio/actions/workflows/check.yml)
[![Nightly](https://github.com/Arborsm/Endfield-Studio/actions/workflows/nightly.yml/badge.svg)](https://github.com/Arborsm/Endfield-Studio/releases/tag/nightly)
[![License: AGPL-3.0](https://img.shields.io/badge/License-AGPL--3.0-blue.svg)](LICENSE)
[![Platform](https://img.shields.io/badge/Platform-Windows%20x64%20%7C%20Linux%20x64%20%2B%20Wine-informational)](docs/linux.md)

面向《明日方舟：终末地》的三生态模组桌面工作台，一站打通 **EFF**、**EFMI（XXMI）** 与 **BEM（Better Endfield Next）** —— 统一管理加载器与模组库、双引擎一键转换、离线 3D 预览、内置浏览 GameBanana 与游戏内即时换装。

<img src="docs/screenshots/01-home.png" width="860" alt="Endfield Studio 首页总览">

## 快速开始

1. 前往 **[GitHub Releases](https://github.com/Arborsm/Endfield-Studio/releases/latest)** 下载最新的 Windows **自定义安装器** `Endfield-Studio-Installer-v*-win64.exe`；安装器支持自选目录、覆盖升级保留数据，并可在安装引导中按模块预装依赖。也可以继续下载便携版 `.zip`。
2. 双击启动 **`Endfield-Studio.exe`**。
3. 打开「**依赖管理**」页，按需一键安装或更新对应生态加载器（`EFF` / `EFMI` / `BEM`）、转换工具链与游戏内切换器。安装器行为详见 **[docs/installer.md](docs/installer.md)**。

> **Linux（`x86_64` + Wine）**：桌面端与后端原生运行，Windows 侧工具通过 Wine 自动桥接。详见 **[docs/linux.md](docs/linux.md)**。

---

## 核心功能

### 三生态统一模组库（`EFF` · `EFMI` · `BEM`）

- 在同一界面管理三套加载器与模组目录，自动检测加载器共存冲突。
- 支持按干员筛选、同角色冲突提示、**同角色互斥**模式，以及一键保存/切换 **启用方案（Profiles）**。
- 内置各生态实用工具：EFF 免重转改开关热键与纹理显存压缩、BEM 预设直编、EFMI 一键送去转换。

<img src="docs/screenshots/04-mod-library.png" width="860" alt="三生态统一模组库">

### 双引擎模组转换

- **EFMI → EFF**：拖入文件夹或 `.zip` / `.7z` / `.rar` 即可自动识别 **37+ 位可操作角色**、特殊/首领形态及全部 **87 把武器**，完整保留换装开关、配色变体、半透材质与体型滑条。
- **EFMI → BEM（免 Blender 秒转）**：纯 Python 数秒输出 `.bem` 模组包，保留组合选项与体型滑条。
- **批量队列**：支持一次拖入多个模组，逐项自动识别目标并直接安装。

<table>
<tr>
<td><img src="docs/screenshots/02-workspace.png" width="480" alt="EFF 转换工作台"></td>
<td><img src="docs/screenshots/03-batch-queue.png" width="480" alt="批量转换队列"></td>
</tr>
<tr>
<td align="center"><sub>转换工作台</sub></td>
<td align="center"><sub>批量队列</sub></td>
</tr>
</table>

### 离线 3D 查看器

- 直接预览 EFF、EFMI、BEM 模组以及官方干员、武器、NPC 与基建设施，还原游戏卡通渲染。
- 直接读取本地游戏文件，全离线播放骨骼动画、94 组面部表情、伴生宠物（如艾尔黛拉粉羊）与多语种动作音效；缺少本地资产时自动回退在线源。
- 支持实时切开关/拉滑条、一键「**对比原版**」，或将当前镜头直接存为模组 `4:3` 封面图。

<img src="docs/screenshots/11-viewer.png" width="860" alt="3D 摄影棚查看器">

### 内置 GameBanana 与下载中心

- 按分类、排序或干员筛选浏览终末地模组，支持高清图集、更新日志与嵌套评论。
- 下载时选定目标生态（**EFF** / **EFMI** / **BEM**），后台自动解压导入或送入转换；改主意可免重下一键改部署。

<table>
<tr>
<td><img src="docs/screenshots/07-gamebanana.png" width="480" alt="GameBanana 模组站"></td>
<td><img src="docs/screenshots/08-gb-detail.png" width="480" alt="GameBanana 模组详情"></td>
</tr>
<tr>
<td align="center"><sub>模组站目录</sub></td>
<td align="center"><sub>模组详情与目标生态选择</sub></td>
</tr>
</table>

### 游戏内换装面板（`END`）

- 游戏内按 **`END`** 呼出悬浮面板，支持同角色互斥即时热重载换装与点击封面全屏放大。
- 生效卡片内直接切换部件开关与体型滑条，默认屏蔽零散 Mod 物理热键防误触。
- 完整配置说明见 **[plugins/eff-mod-switcher/README.md](plugins/eff-mod-switcher/README.md)**。

<table>
<tr>
<td><img src="docs/screenshots/12-switcher-overlay.png" width="590" alt="游戏内换装悬浮面板"></td>
<td><img src="docs/screenshots/13-switcher-lightbox.png" width="370" alt="游戏内全屏封面预览"></td>
</tr>
<tr>
<td align="center"><sub>游戏内 <code>END</code> 悬浮面板</sub></td>
<td align="center"><sub>全屏封面预览</sub></td>
</tr>
</table>

<details>
<summary>更多界面截图（依赖与缓存清理、诊断日志、评论区、下载中心）</summary>

<br>

<table>
<tr>
<td><img src="docs/screenshots/05-dependencies.png" width="480" alt="依赖管理与缓存清理"></td>
<td><img src="docs/screenshots/06-logs.png" width="480" alt="日志与诊断包导出"></td>
</tr>
<tr>
<td align="center"><sub>依赖管理与缓存清理</sub></td>
<td align="center"><sub>诊断与日志导出</sub></td>
</tr>
<tr>
<td><img src="docs/screenshots/09-gb-comments.png" width="480" alt="GameBanana 评论区"></td>
<td><img src="docs/screenshots/10-download-center.png" width="480" alt="下载中心"></td>
</tr>
<tr>
<td align="center"><sub>楼中楼评论区</sub></td>
<td align="center"><sub>下载中心</sub></td>
</tr>
</table>

</details>

---

## 命令行（CLI）

```powershell
# EFMI/XXMI 角色或武器 Mod 转 EFF（附带 Blender 离线审计）
python -m studio.cli.convert --mod <mod目录> --install "<游戏目录>\plugin\mod_library" --audit --yes --non-interactive

# 纯 Python 秒转 BEM（免 Blender）
python -m studio.cli.convert_bem --mod <mod目录> --deploy --auto-enable
```

完整参数请运行 `python -m studio.cli.convert --help` 或 `python -m studio.cli.convert_bem --help` 查看。

## 源码运行与构建

```powershell
git clone --recurse-submodules https://github.com/Arborsm/Endfield-Studio.git
cd Endfield-Studio
pip install -r requirements.txt
pnpm --dir apps/studio-desktop install
pnpm --dir apps/studio-desktop tauri dev
```

<details>
<summary>仓库结构与打包命令</summary>

- `studio/` — Python 后端、三生态适配（`eff` / `efmi` / `bem`）、双转换管线、离线 3D 查看器解码、CLI 与 JSON-RPC sidecar。
- `apps/studio-desktop/` — Tauri 2 + React + Three.js 桌面端。
- `plugins/eff-mod-switcher/` — C++17 游戏内换装面板插件（`eff_mod_switcher.dll`）。
- `locales/` & `packaging/` — 中英双语词表与跨平台便携包构建脚本。

```powershell
# 编译 C++ 游戏内切换器并运行核心测试
cmd /c plugins\eff-mod-switcher\build.bat

# 打包 Windows 便携发行版 ZIP
powershell -ExecutionPolicy Bypass -File packaging/build_tauri_release.ps1 -Zip
```

</details>

## 技术文档

- **架构与调研**：[多生态架构说明](docs/ecosystem-architecture.md) · [三模组生态调查报告](docs/endfield-studio-ecosystem-survey.md)
- **转换管线**：[EFMI → EFF 转换流程](docs/conversion-pipeline.md) · [EFMI 输入格式说明](docs/efmi-input-format.md) · [BEM 纯 Python 管线](docs/bem-pipeline.md)
- **查看器与平台**：[3D 查看器说明](docs/ardelia-viewer.md) · [Linux 与 Wine 指南](docs/linux.md) · [样例验证状态](docs/sample-status.md)
- **其他**：[游戏内换装插件说明](plugins/eff-mod-switcher/README.md) · [更新日志（CHANGELOG）](CHANGELOG.md)

## 许可与致谢

本项目基于 **[GNU AGPL-3.0](LICENSE)** 开源，基于 [EFF](https://github.com/ssice-a/EFF)、[EFF-blender](https://github.com/ssice-a/EFF-blender)、[AnimeStudio](https://github.com/ssice-a/AnimeStudio)、[Better Endfield](https://github.com/Dr-hydra/Better-Endfield)、[XXMI Launcher](https://github.com/SpectrumQT/XXMI-Launcher)、[EFMI-Package](https://github.com/SpectrumQT/EFMI-Package) 与 [XXMITools](https://github.com/leotorrez/XXMITools) 构建。《明日方舟：终末地》游戏资产版权归鹰角网络（Hypergryph / GRYPHLINK）所有，本仓库不包含任何游戏资产。
