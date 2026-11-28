# Endfield EFF Studio v1.0.2

**中文** | [English](README.md)

《明日方舟：终末地》一站式 **EFMI/XXMI → EFF Format 3 转换工作台、EFF Mod 库管理器、EFF 运行时依赖中心与游戏内角色换装插件套件**。

---

## 功能总览

### 1. 桌面工作台（`Endfield-EFF-Studio.exe` / `studio/gui/main.py`）
- **首页（新手引导与更新中心）**：四步环境自检（国服/国际服注册表与 `Player.log` 自动定位游戏、EFF 与 F9 插件就绪态、5 项转换核心依赖、Mod 库健康度与冲突警告），内嵌多模块版本雷达（启动时 + 每 60 分钟自动检测 Studio 自身、EFF 框架、F9 切换器、EFF_Blender 与 AnimeStudio 更新，发现新版自动弹出提醒对话框并支持一键更新或跳过版本）。
- **转换工作台**：单 Mod 拖入自动识别角色（网格索引指纹 + 目录/INI 匹配）、配置 LOD / 材质 / 透明布料 / 开关 / 物理、默认自动运行 Blender 三件套离线审查，并默认直接收录到 `<游戏目录>\plugin\mod_library\`。
- **批量队列**：支持批量拖入多个 EFMI/XXMI Mod 顺序转换，实时展示阶段与进度。
- **Mod 库管理**：
  - 统一管理 `<游戏目录>\plugin\mods\`（生效中）与 `<游戏目录>\plugin\mod_library\`（待命库），带预览缩略图、角色分组、搜索、一键启用（同角色互斥）/停用/删除；
  - **直接拖入 EFF 压缩包（`.zip` / `.7z` / `.rar`）或文件夹**自动校验并收录到 `mod_library`；
  - **启动自动巡检 `plugin\mods\`**：发现已有 EFF 文件夹或同角色冲突时自动提示，一键归纳到 `mod_library`；
  - **EFMI Mods 目录自动探测 & 一键批量转库**：自动扫描 XXMI Launcher / EFMI 的 `Mods` 路径，过滤非角色辅助包与已收录项，一键送入批量队列转化并收录到 `mod_library`；
  - **原地按键与显示名编辑**：直接在 Mod 库中点击任意带开关 Mod 的「**按键**」按钮，支持快捷键录制与自定义中文显示名，直接写回 `mod.ini` / `mod.ini.off`（无需重新转换）；
  - **可选贴图显存优化（VRAM 降压）**：支持在 Mod 库对单套或全库 Mod（以及在转换工作台/CLI 导出时通过 `--max-texture-size 2048|1024`）将 8K/4K 或未压缩 RGBA8 DDS 按 `mod.ini` 的 `linear` 标记安全缩放到 2K/1K BC7/BC5，大幅降低多 Mod 同屏显存占用（防止 Unity 显存超限把其他角色压成低模 LOD），并支持可选备份与一键还原原图。
- **依赖与下载中心**：
  - 一键检测与安装/更新 **Blender 5.2.5 Portable**、**EFF_Blender 插件**、**EFF Shared Native Tools**、**AnimeStudio**、**Endfield 资产索引（云端预建 / 本地增量 / 本地包导入）**；
  - 一键从 GitHub `ssice-a/EFF` 安装/更新/卸载 **EFF 运行时框架 (`eff.dll` + 代理加载器)**（更新自动备份原版 `d3dcompiler_47.dll` 并保留用户 `eff.ini` 与 Mod）；
  - 一键安装/更新/卸载内置的 **EFF Mod Switcher 游戏内角色切换器 (`eff_mod_switcher.dll` + 43 位角色头像)**。
- **任务日志**：实时彩色控制台输出与产物目录直达。
- **中英双语界面与角色显示名**：Studio GUI、CLI 进度、Blender 预览插件与游戏内切换器均内置 `zh-CN` / `en-US` catalog；GUI 语言在「依赖与下载」页偏好设置中切换（重启后完全生效），CLI 可用 `--lang` 或 `EFMI2EFF_LANG` 对单次运行覆盖。

### 2. 转换管线核心能力（CLI：`efmi2eff-cli.exe` / `studio/cli/convert.py`）
- **双输入路线**：完整支持 EFMI object-framework（含 Alpha-7/8、MergedSkeleton LOD0、VELO CrossIB、ShapeKeys）以及 raw XXMI / SSMT CrossIB 直写包。
- **单会话高速管线**：内置官方角色 `.blend` 缓存，重建、骨骼命名、挂接、导出与三件套审查在单次 Blender 会话内完成。
- **自动预览图提取**：导出时自动将源 Mod 的 `preview.*` / `1.*` / `cover.*` 缩放为 `preview.jpg` 写入导出包。
- **传统按键 + UI 驱动开关统一解析**：
  - 支持 `[Key*]` 与无 `[Key*]` 的屏幕菜单/轮盘 UI 变量（如 `$\ns\ui_show_*`、`$zfgui_show_*`、`$draw_component_*` 及 `[CommandListProcessToggles]` 单变量/复合 `&&`/`||`/`!=` 别名折叠）；
  - 自动清理开关名称，按 Mod 哈希偏移分配安全组合键，避开所有 EFF 全局保留键。
- **材质与渲染修复**：自动区分 `_BaseMap` / 纯黑 `_EmissionMap` / 透明表情叠加层（`9750205d`）、自动经 `texconv` 转码 BC1/BC3 为 BC7、自动处理头发 `_DrawUnderBrow`、自动检测 EFMITTL 半透明布料 donor 并分渲染队列。

### 3. 游戏内角色切换器插件（`plugins/eff-mod-switcher/`）
- 游戏内按 **`F9`** 呼出 3 列大图卡片面板，支持点击放大预览、同角色互斥换皮热重载、生效卡片内联部件开关以及默认开启的全局热键冲突屏蔽。
- 完整说明见 **[EFF Mod Switcher 插件文档](plugins/eff-mod-switcher/README.md)**。

---

## 快速开始

### 方式一：下载 Release 发行包（推荐）

从 GitHub Releases 下载当前版本的 `Endfield-EFF-Studio-v<version>-win64.zip`，解压后直接双击 **`Endfield-EFF-Studio.exe`**，在「**依赖与下载**」页一键补全依赖并安装 EFF 框架与游戏内切换器即可使用。

### 方式二：从源码运行

```powershell
# 1. 安装 Python 依赖（Python 3.12 / 3.13）
pip install -r requirements.txt

# 2. 启动桌面 Studio
python studio/gui/main.py

# 3. 或使用 CLI 单包转换并开启三件套审查
python studio/cli/convert.py `
  --mod inputs/efmi-mods/<mod目录> `
  --install "E:\Games\GRYPHLINK\games\Arknights Endfield\plugin\mod_library" `
  --audit --yes --non-interactive
```

### CLI 常用参数

```text
--mod <path>                 EFMI/XXMI 源 Mod 目录（必填）
--character <id>             目标角色 ID（缺省时自动按网格指纹/目录识别）
--eff <path>                 官方 .eff 源包；缺省时由 AnimeStudio 自动生成
--out <path>                 输出包目录（默认 outputs/exports/<name>）
--install <path>             转换后复制到指定目录；目标名为 mod_library 时自动置为 mod.ini.off
--lods 0,1,2,3               发布到哪些官方 LOD target
--audit                      导出后运行 Blender 三件套审查 + mod.ini 热键与贴图门禁
--physics off|inherit        实验性官方物理继承
--no-switches / --no-colors  禁用按键开关 / 颜色变体
--no-ttl                     禁用自动 TTL 半透明材质检测
--switch-key '$var=KEY'      覆盖指定变量热键（可重复）
--switch-label '$var=名称'   覆盖指定变量显示名（可重复）
--yes --non-interactive      自动确认依赖下载并不再交互询问
--lang system|zh-CN|en-US    覆盖本次 CLI 进度/提示语言
```

---

## 多语言与仓库结构

- Studio GUI/CLI catalog 位于 `locales/studio/`；游戏内切换器 catalog 位于 `locales/eff-mod-switcher/`；Blender 材质预览插件 catalog 位于 `locales/blender-preview/`。
- 新增或修改用户可见文案时，使用小写点分层 key 和 `{name}` 形式的命名参数；必须写完整句子并按英文单复数需要拆成 `key.one` / `key.other`，不要拼接半句。
- 同一 key 必须同步更新 `zh-CN` 与 `en-US`；提交前运行 `python scripts/check_i18n.py`。C++ 与 Blender 生成块的 freshness 由单元测试覆盖，也可手动运行 `python scripts/generate_switcher_i18n.py --check` 和 `python scripts/generate_blender_preview_i18n.py --check`。
- `studio/` 是产品运行时代码；`scripts/` 是研发、批量、审计和历史 prototype；`blender_addons/` 是独立 Blender 预览插件；`plugins/eff-mod-switcher/` 是 C++ 游戏内插件。
- `tools/convert_gui.py`、`tools/convert_mod.py`、`tools/dependency_manager.py` 只是过渡期兼容 shim，至少保留一个正式版本；新功能不得写回 `tools/`。

---

## 本地构建与 CI 发布

### 编译游戏内插件（需 Visual Studio 2022/2026 C++ 工具链）

```powershell
cmd /c plugins\eff-mod-switcher\build.bat
```

### 打包完整 Windows 发行版 ZIP

```powershell
powershell -ExecutionPolicy Bypass -File packaging/build_release.ps1 -Zip
```

产物输出至 `release/Endfield-EFF-Studio-v<version>-win64.zip`；打包脚本会从 `blender_addons/eff_preview_materials.py` 现场生成 `eff_preview_materials_addon.zip`，不再提交该二进制 zip。

### GitHub Actions CI

工作流分为三条职责清晰的流水线：
- **日常检查**（[`.github/workflows/check.yml`](.github/workflows/check.yml)）：每次推送 `main` 或 PR 自动执行（不打包 PyInstaller 发行包，极速完成）—— 编译 `eff_mod_switcher` 并运行 C++ 离线单元测试 + Python 语法/单元测试 + i18n catalog 校验 + Qt 无头 GUI 冒烟测试；
- **正式发布**（[`.github/workflows/release.yml`](.github/workflows/release.yml)）：仅在推送 `v*` 标签（如 `v1.0.0`）或手动触发时打包 Studio 完整发行包与独立插件包并发布 GitHub Release；发布说明自动提取 [`CHANGELOG.md`](CHANGELOG.md) 中对应版本的章节，因此每次升版本前需要同步更新该文件；
- **每日 Nightly 构建**（[`.github/workflows/nightly.yml`](.github/workflows/nightly.yml)）：每日 02:00（UTC+8）检查 `main` 是否有新提交，自动打包并滚动更新 `nightly` Pre-release。

---

## 文档导航

- [EFF Mod Switcher 游戏内插件使用与开发文档](plugins/eff-mod-switcher/README.md)
- [EFMI/XXMI → EFF 转换管线技术说明](docs/conversion-pipeline.md)
- [EFMI/XXMI 输入格式解析事实表](docs/efmi-input-format.md)
- [样例实机验证与批次审查状态](docs/sample-status.md)

---

## 开源协议与致谢

本项目基于 **[GNU Affero General Public License v3.0 (AGPL-3.0)](LICENSE)** 开源发布。

本项目依赖并参考了上游开源工具生态：[EFF](https://github.com/ssice-a/EFF)、[EFF-blender](https://github.com/ssice-a/EFF-blender)、[AnimeStudio](https://github.com/ssice-a/AnimeStudio)、[EFMI-Package](https://github.com/SpectrumQT/EFMI-Package)、[XXMITools](https://github.com/leotorrez/XXMITools)。游戏资产版权归鹰角网络所有，本仓库不包含任何游戏本体资产。
