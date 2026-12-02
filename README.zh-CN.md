# Endfield Studio

**简体中文** | [English](README.md)

[![Release](https://img.shields.io/github/v/release/Arborsm/Endfield-Studio?label=Release)](https://github.com/Arborsm/Endfield-Studio/releases/latest)
[![CI Check](https://github.com/Arborsm/Endfield-Studio/actions/workflows/check.yml/badge.svg)](https://github.com/Arborsm/Endfield-Studio/actions/workflows/check.yml)
[![Nightly](https://github.com/Arborsm/Endfield-Studio/actions/workflows/nightly.yml/badge.svg)](https://github.com/Arborsm/Endfield-Studio/releases/tag/nightly)
[![License: AGPL-3.0](https://img.shields.io/badge/License-AGPL--3.0-blue.svg)](LICENSE)
[![Platform](https://img.shields.io/badge/Platform-Windows%20x64%20%7C%20Linux%20x64%20%2B%20Wine-informational)](docs/linux.md)

**Endfield Studio（`v1.1.0`）** 是面向《明日方舟：终末地》的三生态一站式模组工作台，在统一的 Tauri 2 桌面端内全面打通 **EFF**、**EFMI（XXMI Launcher）** 与 **BEM（Better Endfield Next）** 三大生态：

- **三加载器多生态中枢**：首页并列展示三套加载器实时状态矩阵，支持运行时一键安装/更新/启停，以及跨 EFF、EFMI、BEM 的统一模组库管理。
- **双引擎转换核心**：通用 **EFMI/XXMI → EFF Format 3** 重建管线（覆盖 **37+ 位可操作干员**、特殊形态/首领目标及全部 **87 把图鉴武器**）与免 Blender 的 **纯 Python EFMI/XXMI → BEM 1.0 / 1.1 / 1.3** 秒级快速转换器。
- **离线优先 3D 摄影棚查看器**：支持直接预览 EFF、EFMI、BEM 三格式模组包与官方干员、武器、NPC 及基建设施——直接从本地游戏 VFS 解码骨骼动画、94 组骨骼面部表情、独立骨架伴生实体与多语种动作音效，深度还原终末地/Warfarin 卡通渲染。
- **GameBanana 内置模组站与智能分流下载中心**、**缓存与存储管理**、**游戏内 `END` 键换装悬浮面板**、**独立 CLI 工具**，以及 **Linux 桌面端 + Wine 跨平台支持**。

架构与技术文档：[多生态架构说明](docs/ecosystem-architecture.md) · [EFMI → EFF 转换管线](docs/conversion-pipeline.md) · [BEM 纯 Python 转换管线](docs/bem-pipeline.md) · [Linux 与 Wine 指南](docs/linux.md)。

<img src="docs/screenshots/01-home.png" width="860" alt="Endfield Studio v1.1.0 三生态统一总览首页">
<p><sub>三生态统一总览首页——EFF / EFMI / BEM 加载器状态矩阵、共存冲突检测、多模块版本雷达与快捷入口</sub></p>

---

## 三生态统一模组库（`EFF` · `EFMI` · `BEM`）

三套模组库共享统一的模块化界面（`4:3` 高分屏自适应虚拟化封面网格与紧凑列表双视图、可折叠角色筛选侧栏、实时搜索，以及一键送入 3D 查看器预览）：

- **加载器启停与共存保护**：支持一键切换 `eff.dll`（`EFF`）、管理 `Better Endfield Next` `runtime.ini` 与 `xinput1_4.dll` 代理归属（`BEM`）、或通过 `XXMI Launcher` 启动（`EFMI`），自动检测双运行时同时激活等共存风险。
- **同角色冲突检测、互斥模式与方案预设（Profiles）**：自动提示同角色多包启用冲突，支持持久化「**同角色互斥**」开关，并可一键保存/切换整套 **启用方案（Profiles）**（EFF 同步备份并恢复各模组的 `state.ini` 开关与滑条存档）。
- **各生态专属增强工具**：
  - **EFF**：统一管理生效目录（`plugin\mods\`）与待命库（`plugin\mod_library\`），提供过期产物提示徽标、免重转原地录制/重命名 `mod.ini` `[KeySwitch*]` 热键，以及带备份还原的可选 BC7/BC5 显存纹理降采样优化。
  - **BEM**：内置 **BEM 1.0 外观、BEM 1.1 `option_groups` 组合选项与 BEM 1.5 `driver_hotkeys` 动态驱动热键**预设编辑器，保存直写 `runtime.ini`。
  - **EFMI**：自动探测 XXMI `Mods` 目录（`DISABLED ` 前缀启停），支持一键发送到 EFF 转换工作台、批量队列或 BEM 快速转换器。

<a href="docs/screenshots/04-mod-library.png"><img src="docs/screenshots/04-mod-library.png" width="860" alt="三生态统一模组库：4:3 封面卡片、角色筛选侧栏与方案栏"></a>
<p><sub>统一模组库——4:3 HiDPI 封面卡片、角色筛选侧栏、冲突提醒与方案预设栏</sub></p>

---

## 双引擎模组转换核心

### 1. `EFMI/XXMI → EFF Format 3` 全特性重建管线

支持直接拖入模组文件夹或 `.7z` / `.zip` / `.rar` 压缩包（拆分多子包压缩包时自动保留祖先/兄弟共享 `namespace` 控制器）——无需预先解包即可通过 `config/character_fingerprints.json` 网格/IB CRC32C 指纹离线精准识别目标干员或武器：

- **全角色 + 全武器覆盖**：支持全部 **37+ 位可操作角色**、特殊/首领形态（`zhuangfangyi_ult` 大招形态、`si_boss` 首领骨骼映射计算管线），以及全部 **87 把官方武器目标（`wpn_*`）** 的无骨骼纯静态 `MeshS_*` 重建导出与 `ib_skip_only` 瞄具/副件隐藏。
- **通用 3DMigoto 语义引擎与有限域布尔可见性求解器**：完整解析布尔/关系/算术 AST（`||`、`&&`、`!(A || B)`、`< <= > >=`、浮点循环开关 `float_key_swaps` 与 `persist` 默认值），在有限开关域上分解为两两互斥的笛卡尔盒覆盖，彻底根除 `CONDITION_OR_OVERLAP` 退化与多躯干/多丝袜 Z-fighting 叠模。
- **动态 UV 遮罩裁切、计算着色器烘焙与多槽位复合材质变体**：在 DirectX UV 空间采样 `ps-t61`/`ps-t116` `FXMap`/`Cutout` 遮罩生成无穿模精简子网格；启动 Blender 前预烘焙计算着色器漫反射叠层；结构化支持双变量 `&&` 复合条件与全槽位材质变体（`_BaseMap`、`_BumpMap`/`_SplitNormalMap`、`_MetallicGlossMap`、`_HighlightMap`/`_LineMap`、`_EmissionMap` 自动开启 `_UseEmission=1`）、按开关切换的官方贴图哈希覆盖，以及浮点循环 `EFMITTL` 半透薄纱烘焙。
- **无损法线切线与开关联动形态滑条**：无损保留 10-bit 八面体法线与 bit-30 打包切线（命中 `preserve_normals=True`），将稀疏/计算形态键导出为 Format 3 `[Control*]` 连续滑条（保留 `max > 1.0` 超范围上限），并将 `[Present]` 服装开关驱动的防穿模形变编译为 `[Parameter*]`/`[Binding*]` 表达式；基于角色官方 `.blend` 缓存在单次 Blender 5.2 会话内高速完成导出与离线审计三件套。

### 2. 纯 Python `EFMI/XXMI → BEM 1.0 / 1.1 / 1.3` 秒级转换管线

**完全无需启动 Blender**，数秒内将 EFMI 源模组转换为通过校验的 `.bem` 包（可从侧栏 BEM 转换页或 EFMI / EFF 模组库卡片菜单一键进入）：

- **合并骨架重映射与拆分供体推断**：字节级直通 `vb0`/`vb1` 顶点流，将上游工具拒绝的 16-bit 合并骨架 `vb2` 索引重编码为紧凑局部 `<= 256` 原生 BEM 调色板（`unorm16×4` 权重和严格归一化至 `65535`），并自动推断同源拆分 IB 的骨骼供体。
- **可组合选项组与连续体型滑条**：自动将 EFMI 部件开关编译为 BEM 1.1 `option_groups` + `component_rules`，将打包形态键编码为 BEM 1.3 `sparse-position-f32` 形变帧，优先调用 `BemConverter.exe` 权威校验打包并提供纯 Python Zstd 原生写入兜底。

<table>
<tr>
<td><img src="docs/screenshots/02-workspace.png" width="480" alt="EFF 转换工作台：检视组件、部件开关与目标角色"></td>
<td><img src="docs/screenshots/03-batch-queue.png" width="480" alt="批量转换队列：逐行自动识别目标"></td>
</tr>
<tr>
<td align="center"><sub>EFF 转换工作台——组件/开关检视、键位覆写与导出健康摘要</sub></td>
<td align="center"><sub>批量队列——支持多包/多压缩包拖入与逐行角色/武器自动识别</sub></td>
</tr>
</table>

---

## 离线优先 3D 摄影棚查看器

在统一摄影棚视口中直接预览 **EFF**、**EFMI**、**BEM** 三格式模组包，以及从本地游戏资产动态发现的全部官方干员（37 位可操作干员）、官方武器、NPC 与基建设施：

- **全离线本地 VFS 动作、面部表情与伴生实体直解**：直接从本地游戏目录（`endfield_assets.eidx` + `.ab` + `SkeletalMorph` + `USPC`）解码 ACL v10 骨骼动画（与参考 GLB 误差 `< 1e-5`）、UI `AnimatorController` 菜单状态机切页串联（总览/武器/装备/技能/战斗）、**94 组骨骼面部表情**与战斗表情曲线、**独立骨架常驻伴生实体**（如艾尔黛拉粉羊及配对道具动作）、武器挂点，以及中/英/日/韩多语种同步动作音效——默认全离线秒开，仅在缺少本地游戏资产时自动无缝回退 `studio.warfarin.wiki` 在线源。
- **深度对齐终末地/Warfarin 卡通渲染**：支持 `1024×32` 3D `_ShadowLutTex`、Kajiya-Kay 双带头发各向异性高光（`_LineMap` + `_SpecRampMap`）、透发眼部模板测试与双通道 `hairt` 半透刘海、视线角 `_SilkStockings` 丝袜染色、虹膜 `_MatcapTex`、严格 `_UseEmission` 门控与 AP1 电影级色调映射。
- **创作者实用工具**：右侧单色摄影棚玻璃面板支持实时切换部件开关与体型滑条（可写回 `state.ini`）；查看模组时支持顶部栏一键「**对比原版**」，或点击「**设为封面**」将当前镜头裁切为高清 `4:3` `preview.jpg` 写入模组目录并即刻刷新模组库缩略图。

<img src="docs/screenshots/11-viewer.png" width="860" alt="3D 摄影棚查看器：艾尔黛拉与粉羊伴生实体同步播放总览动作">
<p><sub>3D 摄影棚查看器——艾尔黛拉（<code>chr_0025_ardelia</code>）与独立骨架粉羊伴生实体同步播放「总览」动作</sub></p>

---

## GameBanana 内置模组站与智能分流下载中心

无需离开桌面端即可按分类、排序或角色筛选浏览终末地 GameBanana 模组目录，查看高清图集、文件说明、更新日志与嵌套楼中楼评论。下载时直接指定目标生态（**EFF**、**EFMI** 或 **BEM**）——右上角常驻下载中心在后台安全解压并自动导入对应模组库或送入转换管线；若转换失败或改变主意，支持免重新下载一键改部署到其他生态。

<table>
<tr>
<td><img src="docs/screenshots/07-gamebanana.png" width="480" alt="GameBanana 模组站信息流"></td>
<td><img src="docs/screenshots/08-gb-detail.png" width="480" alt="GameBanana 模组详情页"></td>
</tr>
<tr>
<td align="center"><sub>模组站目录——分类、排序与干员侧栏筛选</sub></td>
<td align="center"><sub>模组详情页——毛玻璃图集、文件列表与目标生态选择</sub></td>
</tr>
<tr>
<td><img src="docs/screenshots/09-gb-comments.png" width="480" alt="GameBanana 楼中楼评论区"></td>
<td><img src="docs/screenshots/10-download-center.png" width="480" alt="后台异步下载中心抽屉"></td>
</tr>
<tr>
<td align="center"><sub>楼中楼评论区——自动加载嵌套回复与作者标识</sub></td>
<td align="center"><sub>下载中心——跨重启持久化进度、自动分流与免重下改部署</sub></td>
</tr>
</table>

---

## 依赖工具链、缓存存储管理与诊断日志

**依赖管理**页按 `EFF`、`EFMI`、`BEM` 三生态分栏管理全部运行时与转换工具链（便携版 Blender 5.2.5、continuous 通道 `EFF_Blender`、`AnimeStudio`、EFF 运行时、`eff_mod_switcher.dll`、`XXMI Launcher`、`Better Endfield Next` 与 `BEM-Tools`），内置按类别统计的「**缓存与存储管理**」卡片（一键安全清理暂存解压、导出副本、`.ab` 缓存与贴图缓存），配合**日志与诊断**页支持一键打包完整诊断 ZIP（含会话日志、审计报告与游戏侧插件日志）。

<table>
<tr>
<td><img src="docs/screenshots/05-dependencies.png" width="480" alt="依赖管理与缓存存储管理页面"></td>
<td><img src="docs/screenshots/06-logs.png" width="480" alt="日志与诊断包导出页面"></td>
</tr>
<tr>
<td align="center"><sub>依赖与存储管理——三生态分栏探测、一键补全与分类缓存清理</sub></td>
<td align="center"><sub>诊断与日志——实时任务输出、告警过滤与一键导出诊断包</sub></td>
</tr>
</table>

---

## 游戏内换装悬浮面板（`eff_mod_switcher.dll`）

在游戏内按下 **`END`** 键（可在 `plugin\eff_mod_switcher.ini` 的 `toggle_key` 自定义）即可呼出原生悬浮面板：

- **3 列无锁大图卡片与全屏放大灯箱**：采用内存流解码 `preview.jpg` 封面，零磁盘文件句柄占用；点击卡片右上角放大按钮即可全屏查看高清预览图。
- **同角色互斥换装与自动热重载**：点选任意皮肤自动通过零文件锁 `mod.ini.off` 停用同角色旧包并调用 `AP_ReloadConfig` 即时热重载生效，支持单角色恢复原皮与全局临时开关。
- **卡片内联部件开关、体型滑条与防冲突热键屏蔽**：生效卡片下方直接展开 `[KeySwitch*]` 开关胶囊与 `[ShapeControl*]` 连续体型滑条，基于 EFF v2.0.19+ 官方控制 API（`EFF_InvokeModBinding` / `EFF_SetModControlValue`）实时生效；默认开启全局物理热键屏蔽，彻底避免多 Mod 快捷键误触。

<table>
<tr>
<td><img src="docs/screenshots/12-switcher-overlay.png" width="590" alt="游戏内 EFF Mod Switcher 悬浮面板"></td>
<td><img src="docs/screenshots/13-switcher-lightbox.png" width="370" alt="游戏内切换器全屏预览灯箱"></td>
</tr>
<tr>
<td align="center"><sub>游戏内 <code>END</code> 悬浮面板——3 列卡片、同角色互斥与内联开关/滑条</sub></td>
<td align="center"><sub>点击封面全屏放大灯箱预览</sub></td>
</tr>
</table>

完整插件说明：**[EFF Mod Switcher 插件文档](plugins/eff-mod-switcher/README.md)**。

---

## 快速开始

### 方式一：下载便携发行包（推荐）

1. 前往 **[GitHub Releases](https://github.com/Arborsm/Endfield-Studio/releases/latest)** 下载 **`Endfield-Studio-v1.1.0-win64-tauri.zip`** 并解压到任意目录（直接覆盖旧版便携目录或保留旧版 `%APPDATA%\Endfield-EFF-Studio` 配置均可自动无缝迁移）。
2. 双击启动 **`Endfield-Studio.exe`**。
3. 打开左侧「**依赖管理**」页，按需一键安装或更新对应生态加载器（`EFF` / `EFMI` / `BEM`）、转换工具链与游戏内切换器。

> **Linux（`x86_64` + Wine）**：构建或解压 `Endfield-Studio-v1.1.0-linux-x64-tauri` 后运行 `./Endfield-Studio.sh`。Tauri 桌面界面与 Python 后端原生运行，`blender.exe`、`AnimeStudio` 与 `texconv.exe` 通过 Wine 自动桥接执行。详见 **[docs/linux.md](docs/linux.md)**。

### 方式二：从源码运行

```powershell
# 1. 克隆仓库（含上游参考子模块）
git clone --recurse-submodules https://github.com/Arborsm/Endfield-Studio.git
cd Endfield-Studio

# 2. 安装 Python（3.12 / 3.13）与桌面前端依赖
pip install -r requirements.txt
pnpm --dir apps/studio-desktop install

# 3. 启动 Tauri 2 桌面端开发模式
pnpm --dir apps/studio-desktop tauri dev
```

### 独立命令行（`efmi2eff-cli` / `studio.cli.*`）

```powershell
# 将单个角色或武器 EFMI/XXMI Mod 转换为 EFF Format 3（含 Blender 离线审计三件套）
python -m studio.cli.convert `
  --mod inputs/efmi-mods/<mod目录> `
  --install "E:\Games\GRYPHLINK\games\Arknights Endfield\plugin\mod_library" `
  --audit --yes --non-interactive

# 纯 Python 秒级将 EFMI/XXMI 角色 Mod 转换为 BEM（.bem 1.0 / 1.1 / 1.3，免 Blender）
python -m studio.cli.convert_bem `
  --mod inputs/efmi-mods/<mod目录> `
  --deploy --auto-enable
```

`studio.cli.convert`（`efmi2eff-cli.exe`）常用参数：

```text
--mod <路径>                 EFMI/XXMI 源模组目录（必填）
--character <id>             目标角色或 wpn_* 武器 ID（省略时按网格/IB 指纹离线自动识别）
--eff <路径>                 官方解包 .eff 源包；缺失时自动按需生成
--out <路径>                 输出包目录（默认 outputs/exports/<名称>）
--install <路径>             直接安装至 mods/ 或 mod_library/（mod_library 自动写为 mod.ini.off）
--lods 0,1,2,3               发布到的官方 LOD 档位（默认 0,1,2,3）
--audit                      导出后运行 Blender 审计三件套 + mod.ini 热键与贴图完整性校验
--max-texture-size <像素>    可选 DDS 显存降采样上限（如 2048 或 1024）
--physics off|inherit        实验性官方物理继承
--no-switches / --no-colors  禁用按键开关 / 颜色变体导出
--no-ttl                     禁用 EFMITTL 半透材质自动处理
--switch-key '$var=KEY'      手动覆盖指定开关热键（可重复）
--switch-label '$var=名称'   手动覆盖指定开关显示名（可重复）
--yes --non-interactive      自动确认依赖下载，全程免交互提示
--lang system|zh-CN|en-US    单次覆盖 CLI 输出与进度语言
```

---

## 仓库结构与构建

- `studio/` — Python 产品运行时：`ecosystems/`（`eff` / `efmi` / `bem` 三生态适配器）、`pipeline/`（`efmi` 语义解析与缓冲解码、`blender` 单会话快速重建/导出/审计、`shared` 骨骼槽位映射）、`viewer/`（包描述、本地 VFS ACL 动作/面部表情/伴生实体离线解码与 Warfarin 回退）、`server/`（物理隔离 `stdout` 的 JSON-RPC sidecar）、`core/`、`deps/`、`cli/` 与 `i18n/`。
- `apps/studio-desktop/` — Tauri 2（Rust）+ React 19 + Fluent UI v9 + Three.js 桌面端（`src/pages/library/` 三生态统一模组库、`src/viewer/` 卡通渲染器与动作播放器、`src/rpc/schema.ts` 覆盖 83 个方法的类型化 RPC 契约、`scripts/capture-readme.mjs` 自动化截图脚本）。
- `plugins/eff-mod-switcher/` — C++17 Win32/GDI+ 游戏内换装面板插件（`eff_mod_switcher.dll`）、桌面离线预览器与 64 项断言核心测试套件。
- `locales/` — Studio、游戏内切换器与 Blender 材质预览插件的 `zh-CN` / `en-US` 双语词表（连同桌面端 `en.json`/`zh-CN.json` 由 `python scripts/check_i18n.py` 统一门禁校验）。
- `packaging/` — PyInstaller 冻结规格（`studio-backend.spec`、`efmi2eff-cli.spec`）与跨平台便携包组装脚本（`build_tauri_release.ps1`、`build_tauri_release.sh`、`linux-launcher.sh`）；`tools/` 仅保留 `convert_mod.py` CLI 冻结入口垫片。

```powershell
# 编译 C++ 游戏内切换器并运行离线核心回归测试
cmd /c plugins\eff-mod-switcher\build.bat

# 组装完整 Windows 便携发行包 ZIP（冻结 sidecar + CLI、构建 Tauri 宿主并执行冻结后端冒烟校验）
powershell -ExecutionPolicy Bypass -File packaging/build_tauri_release.ps1 -Zip
```

- [`.github/workflows/check.yml`](.github/workflows/check.yml) — 每次 push/PR 全栈门禁：C++ 插件编译测试、Python 语法与单元测试、4 套双语词表校验、前端 `typecheck`/`vitest`/`vite build`，以及 Rust `cargo fmt`/`clippy -D warnings`。
- [`.github/workflows/release.yml`](.github/workflows/release.yml) — `v*` 标签自动发布流水线，从 [`CHANGELOG.md`](CHANGELOG.md) 提取对应版本发布说明。
- [`.github/workflows/nightly.yml`](.github/workflows/nightly.yml) — 每日自动构建 `main` 分支滚动 `nightly` 预发布包。

## 文档索引

- [多生态架构说明（`EFF` / `EFMI` / `BEM`）](docs/ecosystem-architecture.md) · [终末地三模组生态调查报告](docs/endfield-studio-ecosystem-survey.md)
- [EFMI/XXMI → EFF Format 3 转换流程](docs/conversion-pipeline.md) · [EFMI/XXMI 输入格式说明](docs/efmi-input-format.md) · [BEM 纯 Python 转换管线](docs/bem-pipeline.md)
- [3D 查看器与艾尔黛拉复刻记录](docs/ardelia-viewer.md) · [Linux 桌面端与 Wine 运行指南](docs/linux.md) · [样例验证状态](docs/sample-status.md)
- [EFF Mod Switcher 游戏内插件说明](plugins/eff-mod-switcher/README.md) · [更新日志（CHANGELOG）](CHANGELOG.md)

## 许可与致谢

本项目基于 **[GNU AGPL-3.0](LICENSE)** 开源发布，站在 [EFF](https://github.com/ssice-a/EFF)、[EFF-blender](https://github.com/ssice-a/EFF-blender)、[AnimeStudio](https://github.com/ssice-a/AnimeStudio)、[Better Endfield](https://github.com/Dr-hydra/Better-Endfield)、[XXMI Launcher](https://github.com/SpectrumQT/XXMI-Launcher)、[EFMI-Package](https://github.com/SpectrumQT/EFMI-Package) 与 [XXMITools](https://github.com/leotorrez/XXMITools) 等优秀上游项目的肩膀上构建。《明日方舟：终末地》相关游戏资产版权归鹰角网络（Hypergryph / GRYPHLINK）所有，本仓库不包含任何游戏资产。
