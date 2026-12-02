# Endfield Studio

**中文** | [English](README.md)

《明日方舟：终末地》三生态一站式 Mod 工作台，统一覆盖 **EFMI (XXMI)**、**EFF** 与 **BEM (Better Endfield Next)**：3-Tab 桌面界面、免 Blender 纯 Python EFMI → BEM 极速转换、完整 Blender EFMI → EFF 重建管线、三生态统一模组与加载器管理、三格式 3D 查看器、GameBanana 多模式部署分流，以及游戏内 END 键换装面板插件。

架构与管线文档：[多生态架构说明](docs/ecosystem-architecture.md) · [BEM 纯 Python 转换管线](docs/bem-pipeline.md)。

---

<img src="docs/screenshots/01-home.png" width="860" alt="Studio 主页">

## 游戏内换装面板

游戏内按 **`END`** 呼出（可在 eff_mod_switcher.ini 改键）：按角色互斥点选皮肤、热重载即时生效，当前启用卡片上可直接开关部件热键。

<table>
<tr>
<td><img src="docs/screenshots/12-switcher-overlay.png" width="590" alt="游戏内切换面板"></td>
<td><img src="docs/screenshots/13-switcher-lightbox.png" width="370" alt="预览图放大"></td>
</tr>
<tr><td align="center"><sub>三栏卡片面板——同角色互斥切换</sub></td><td align="center"><sub>点击预览图放大查看</sub></td></tr>
</table>

完整文档：**[EFF Mod Switcher 插件文档](plugins/eff-mod-switcher/README.md)**。

## 转换工作台与批量队列

拖入 Mod 即可按网格索引指纹自动识别角色；LOD、材质、透明白布、开关、物理一档配齐，默认跑 Blender 离线审计三件套。整个文件夹拖进批量队列，每行独立自动识别角色。

<table>
<tr>
<td><img src="docs/screenshots/02-workspace.png" width="480" alt="转换工作台"></td>
<td><img src="docs/screenshots/03-batch-queue.png" width="480" alt="批量队列"></td>
</tr>
<tr><td align="center"><sub>转换工作台</sub></td><td align="center"><sub>批量队列逐行自动识别</sub></td></tr>
</table>

## Mod 库

<a href="docs/screenshots/04-mod-library.png"><img src="docs/screenshots/04-mod-library.png" width="700" alt="Mod 库"></a>

- 启用中（`plugin\mods\`）与待用（`plugin\mod_library\`）统一网格管理：预览图、角色分组、搜索、一键启用（同角色互斥）/停用/删除。
- 直接拖入 EFF 压缩包或文件夹校验导入；启动扫描 `plugin\mods\` 提示未纳管目录与同角色冲突，可一键收编。
- 自动探测 XXMI Launcher / EFMI `Mods` 目录，批量转换尚未入库的 Mod。
- **原地热键编辑**：录制热键、重命名开关，直接写回 `mod.ini`，无需重新转换。
- **可选显存纹理优化**：8K/4K 或未压缩 RGBA8 一键降 2K/1K BC7/BC5，支持单包/全库、备份与一键还原。


## GameBanana 模组站与下载管理

内置模组站微端：按分类或干员筛选浏览终末地目录，完整模组页含图集、文件附言、更新日志与楼中楼评论；下载直接进模组库，EFMI 压缩包自动进入转换暂存。

<table>
<tr>
<td><img src="docs/screenshots/07-gamebanana.png" width="480" alt="模组站信息流"></td>
<td><img src="docs/screenshots/08-gb-detail.png" width="480" alt="模组详情页"></td>
</tr>
<tr><td align="center"><sub>分类/干员筛选的模组目录</sub></td><td align="center"><sub>详情页：图集、文件与安全扫描</sub></td></tr>
<tr>
<td><img src="docs/screenshots/09-gb-comments.png" width="480" alt="楼中楼评论"></td>
<td><img src="docs/screenshots/10-download-center.png" width="480" alt="下载管理器"></td>
</tr>
<tr><td align="center"><sub>评论与嵌套回复</sub></td><td align="center"><sub>异步下载，记录跨重启持久化</sub></td></tr>
</table>

## 3D 查看器

预览 EFF 包（官方预制体或转换产物）：骨骼动画、材质、表情与舞台背景一应俱全，随从包使用独立骨骼播放。

<img src="docs/screenshots/11-viewer.png" width="700" alt="3D 查看器">

## 转换核心（CLI：`efmi2eff-cli.exe` / `studio/cli/convert.py`）

- **双输入路线**：EFMI 对象框架（Alpha-7/8、MergedSkeleton LOD0、VELO CrossIB、ShapeKeys）与 XXMI / SSMT CrossIB 直写包。
- **单会话快速管线**：缓存官方 `.blend`，重建、骨骼命名、挂载、导出、审计在同一个 Blender 会话内完成。
- **统一开关解析**：经典 `[Key*]` 热键 + 无热键菜单/滚轮 UI 变量通吃，自动清理开关名并分配不冲突的组合键。
- **材质渲染修复**：`_BaseMap` 与纯黑 `_EmissionMap` 识别、透脸叠加、BC1/BC3→BC7 转码、头发 `_DrawUnderBrow`、EFMITTL 半透布料 donor 识别。
- **双语**：GUI、CLI、Blender 预览插件、游戏内面板全部内置 `zh-CN` / `en-US`；CLI 支持 `--lang` / `EFMI2EFF_LANG` 单次覆盖。

---

## 快速开始

### 方式一：下载发行包（推荐）

从 GitHub Releases 下载 `Endfield-EFF-Studio-v<版本>-win64.zip`，解压后双击 **`Endfield-EFF-Studio.exe`**，打开**依赖**页一键安装依赖、EFF 框架和游戏内切换器。

### 方式二：源码运行

```powershell
# 1. 安装 Python 依赖（Python 3.12 / 3.13）
pip install -r requirements.txt

# 2. 启动桌面 Studio
python studio/gui/main.py

# 3. 或用 CLI 转换单个 Mod（含完整审计三件套）
python studio/cli/convert.py `
  --mod inputs/efmi-mods/<mod目录> `
  --install "E:\Games\GRYPHLINK\games\Arknights Endfield\plugin\mod_library" `
  --audit --yes --non-interactive
```

### 常用 CLI 参数

```text
--mod <路径>                 EFMI/XXMI 源 Mod 目录（必填）
--character <id>             目标角色 id（省略时按网格指纹/名称自动识别）
--eff <路径>                 官方 .eff 源包；缺失时用 AnimeStudio 现生成
--out <路径>                 输出包目录（默认 outputs/exports/<名称>）
--install <路径>             转换完成后复制到该目录；名为 mod_library 的目标写入 mod.ini.off
--lods 0,1,2,3               发布到的官方 LOD 档位
--audit                      导出后跑 Blender 审计三件套 + mod.ini 热键/贴图检查
--physics off|inherit        实验性官方物理继承
--no-switches / --no-colors  禁用热键开关 / 颜色变体
--no-ttl                     禁用 TTL 半透材质自动检测
--switch-key '$var=KEY'      覆盖开关热键（可重复）
--switch-label '$var=名称'   覆盖开关显示名（可重复）
--yes --non-interactive      自动确认依赖下载，不弹交互
--lang system|zh-CN|en-US    单次覆盖 CLI 进度/提示语言
```

---

## 多语言与仓库布局

- catalog 位置：`locales/studio/`（GUI/CLI）、`locales/eff-mod-switcher/`（游戏内插件）、`locales/blender-preview/`（Blender 插件）——`zh-CN` / `en-US` key 必须同步，提交前跑 `python scripts/check_i18n.py`。
- `studio/` 为产品运行时；`apps/studio-desktop/` 为新一代 Tauri 2 + React + three.js 桌面端 Studio（含 3D 查看器与 GameBanana 模组站）；`scripts/` 为研究/批量/审计脚本；`plugins/eff-mod-switcher/` 为 C++ 游戏内插件；`tools/` 仅保留三个过渡期兼容入口。

## 构建与 CI

```powershell
cmd /c plugins\eff-mod-switcher\build.bat                                   # 游戏内插件
powershell -ExecutionPolicy Bypass -File packaging/build_tauri_release.ps1 -Zip   # 完整发行 zip
```

- [`.github/workflows/check.yml`](.github/workflows/check.yml)——每次 push/PR：C++ 离线测试、Python 单元测试、i18n 校验、桌面端类型检查与测试。
- [`.github/workflows/release.yml`](.github/workflows/release.yml)——`v*` tag 触发；发布说明取自 [`CHANGELOG.md`](CHANGELOG.md) 对应章节，升版本前务必更新。
- [`.github/workflows/nightly.yml`](.github/workflows/nightly.yml)——每日滚动预发布。

## 文档

- [艾尔黛拉查看器复刻记录](docs/ardelia-viewer.md)
- [EFF Mod Switcher 插件文档](plugins/eff-mod-switcher/README.md) · [转换管线技术笔记](docs/conversion-pipeline.md) · [输入格式事实](docs/efmi-input-format.md) · [样例状态](docs/sample-status.md)
- 截图可复现：`apps/studio-desktop/scripts/capture-readme.mjs`（桌面端 UI，WebView2 CDP）、`scripts/dev/capture_gui_screenshots.py`（旧版 Qt 外壳）与 `eff_mod_switcher_preview.exe --screenshot`（游戏内面板）。

## 许可与致谢

本项目以 **[GNU AGPL-3.0](LICENSE)** 发布——站在 [EFF](https://github.com/ssice-a/EFF)、[EFF-blender](https://github.com/ssice-a/EFF-blender)、[AnimeStudio](https://github.com/ssice-a/AnimeStudio)、[EFMI-Package](https://github.com/SpectrumQT/EFMI-Package)、[XXMITools](https://github.com/leotorrez/XXMITools) 等上游工具的肩膀上。游戏资产版权归鹰角网络所有，本仓库不包含任何游戏资产。
