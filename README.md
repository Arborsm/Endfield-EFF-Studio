# Endfield EFF Studio · Linux 移植版

> 基于上游 [Arborsm/Endfield-EFF-Studio](https://github.com/Arborsm/Endfield-EFF-Studio) **v1.0.11** 的 Linux 移植分支，源码仓库：[Eleanor-Mint/Endfield-EFF-Studio](https://github.com/Eleanor-Mint/Endfield-EFF-Studio)。

《明日方舟：终末地》Mod 工作台：把 **EFMI / XXMI（3dmigoto）Mod 转换成 EFF Format 3**，管理 EFF Mod 库、安装运行时依赖，并配合游戏内 END 键换装面板使用。桌面端为 Tauri 2 + React + WebKitGTK，转换编排与报告生成在 Linux 原生运行，Blender / AnimeStudio / `texconv.exe` 通过 Wine 执行。

<img src="docs/screenshots/01-home.png" width="860" alt="Studio 主页">

---

## 下载与运行

1. 从 [Releases](https://github.com/Eleanor-Mint/Endfield-EFF-Studio/releases) 下载
   `Endfield-EFF-Studio-1.0.11-LinuxV1-x86_64.zip` 并解压（便携目录，无需安装）。
2. 运行启动器：

   ```bash
   ./Endfield-EFF-Studio.sh
   ```

   启动器会自动寻找已有的 Windows 工具链（`~/Games/*/dependencies/eff-resources/tools`）、游戏 Wine 前缀，并启用随包分发的 native-tools 离线种子，然后把环境变量传给桌面端。
3. 首次进入 **依赖** 页确认 **Wine 前缀**（见下方注意事项）并安装/复用共享工具；然后在 **转换工作台** 拖入 EFMI Mod 即可。

### 运行环境

| 依赖 | 说明 |
| --- | --- |
| Linux x86_64 | 发布包为便携目录，依赖系统 glibc 与 WebKitGTK |
| WebKitGTK 4.1 + GTK3 | Tauri 桌面端运行库（Debian/Ubuntu：`libwebkit2gtk-4.1-0 libgtk-3-0`） |
| Wine ≥ 9（推荐 10） | 运行 Windows 版 Blender、AnimeStudio 与 `texconv.exe` |
| Wine 前缀中的 **.NET 10 桌面运行时** | AnimeStudio 是 `net10.0-windows`；.NET Framework 4.x / Wine Mono / .NET 6/8 都不够 |
| 显卡驱动 | 游戏与 Blender 渲染所需 |

发布包 **不需要** 安装 Python；从源码运行或构建才需要 Python 3.12/3.13。

## 与上游的主要差异

### 1. Linux 原生编排 + Wine 工具桥

- 新增 `studio/platform_compat.py` 统一宿主/Wine 边界：PE 探测、按前缀解析盘符、`Z:\` 与 POSIX 路径互转、JSON job 文件路径转换、子进程环境变量转换、无显示器时自动 `xvfb-run`。
- 转换流程中 `bone_slots.py`、报告、预览、安装拷贝等原生运行；Blender、AnimeStudio、`texconv.exe` 通过 Wine 执行。
- **原生 Linux Blender 会被明确拒绝**：EFF_Blender 插件通过 `ctypes.WinDLL` 加载 `eff_author_assets.dll` / `eff_author_core.dll`，原生 Blender 无法导出。
- 新增 Linux 路径处理与 `--data-root`、`--game` 等自动探测；游戏目录会扫描 Wine 前缀中的 `drive_c` 布局。

### 2. Linux 桌面端（Tauri 2）

- 文件/目录选择器改用 `tauri-plugin-dialog`（GTK3），不再依赖 PowerShell；文件管理器定位走 `xdg-open` / `FileManager1`。
- WebKitGTK 下的 `studiofs://localhost` 协议 URL（WebView2 仍是 `http://studiofs.localhost`）。
- 冻结 sidecar 按 Linux 目标三元组查找（`studio_backend-x86_64-unknown-linux-gnu`）。
- 新增 `packaging/build_tauri_release.sh`、`packaging/linux-launcher.sh`、跨平台 `studio-backend.spec`。

### 3. 依赖与运行时

- **Wine 前缀可在 GUI 配置**（依赖页「Wine 运行环境」卡片）：浏览/手填/自动检测，显示检测到的 .NET 运行时；以 **.NET 10 桌面运行时**为就绪条件（分别检查 `Microsoft.NETCore.App` / `Microsoft.WindowsDesktop.App` 的 10.x 版本）。设置写入 `wine_prefix` 并导出 `EFMI_WINE_PREFIX`，后续任务即时继承。
- **共享工具改为宿主侧安装**：宿主下载 `EFF_Shared_Native_Tools_*.zip`，支持 HTTP Range 断点续传、失败退避重试、下载百分比、大小 + SHA256 校验、按插件布局解压并写 `tools/current.json`；插件侧下载保留为兜底。
- 支持离线/CI：`EFMI2EFF_NATIVE_TOOLS_ARCHIVE` + `EFMI2EFF_NATIVE_TOOLS_SHA256`，或 `EFMI2EFF_NATIVE_TOOLS_MANIFEST`；发布包可用 `--seed-native-tools` 随包携带工具包。
- 安装可观测/可取消/可复用：轮询 staging 压缩包显示进度；清理过期残留；重复点击复用运行中的 job；取消时按进程组结束 Wine/Blender；检测其它 Studio 数据根已有的 nativepack 直接复用。

### 4. 转换器修复（每个都有回归测试）

- **RabbitFX / EFMITTL 贴图**：较新 EFMI/XXMI 包用 `Resource\RabbitFx\Diffuse = ref …` 命名槽绑定贴图，raw XXMI 解析路径此前完全忽略 → 0 材质 0 贴图。现在命名槽与 `ps-t*` 一并采集。
- **开关键位**：`VK_UP` / `VK_DOWN` / `VK_LEFT` / `VK_PRIOR` 等虚拟键名此前未翻译成 EFF 键名，会回退成 `SHIFT+3/4/5`。新增 `efmi/keymap.py` 统一别名与组合键拆分。
- **颜色变体**：`if $color == 0 / else` 此前只记录 alt 分支，默认分支缺失导致整组颜色切换被跳过、少导出 `DiffuseB.dds`。现在两个分支都记录。
- **透传部件**：`if $mask == 1` 包裹的原版 draw（无作者网格）此前一律当无条件重绘，默认本应隐藏的原版部件会残留叠模。现在按默认值输出 `handling=skip`，无法表达的开关写入报告 `switches_unmapped`。
- **默认状态**：`[Constants]` 中被注释掉的 `global persist`（如 `; global persist $UP = 1`）不再被误当作默认值；未被赋值过的常量变量按默认值折叠。
- **复合开关条件**：`&&` 链、多重括号、`||` 此前只要不是单个简单比较就整条丢弃，导致部件在所有状态可见（JK 的两份右脚鞋一直叠加）。现在按布尔表达式解析为 DNF，互斥备选拆成多个 Part，永远为假的分支不再导出。
- **多值派发别名**：`$draw_a = ($v == 0) || ($v == 1) || ($v == 2)` 这类菜单型别名此前被拆成凭空发明的 `*_alt` 开关，真实按键只能切换子变体，主体部件会在不兼容变体间混用（Arcane/Bunny 的胸部出现裸胸 + 束腰残块）。现在单变量的 `==` 值组保留在真实开关变量上并按值拆 Part，多变量 `&&` / `!=` 组合仍走合成开关。
- **条件拼接优先级**：一个 draw 带多条条件时此前用 `' && '.join()` 直接拼串，`vs == 202 || vs == 203 && $dispatch` 被 EFF 按优先级解析成 OR，运行时不存在的 `vs` 让开关要求失效——所有鞋型同时可见，走路时靴子穿小腿。现在每项先加括号再用 `&&` 连接（`combine_conditions()`）。
- **重复 draw**：`if ps == <shader>` 的自定义着色器分支与普通 draw 使用同一段 IB 时只保留普通分支（EFF 无 shader hash 判定），避免双重渲染 z-fighting。
- **CrossIB 骨骼调色板**：raw XXMI 在其它组件段里借用 IB/VB 绘制时，Blend 权重属于**提供方**骨骼调色板。此前按消费方偏移处理，导致腿部/衣摆绑到头部/手臂骨——Studio 预览正常但游戏内一摆姿势就崩坏。新增 `efmi/bone_offsets.py::resolve_draw_bone_offset()` 按 VB2 资源名解析提供方；合并骨架 mod 不受影响。

### 5. 上游 v1.0.10 / v1.0.11 合并

- 上游新增能力全部保留：形态滑条（`[Control*]` + Part `shape.<通道>` 绑定与查看器 morph）、compute 换色/肤色预烘焙、纯贴图替换 Mod、庄方宜大招与祀首领（`si_boss`）目标、EFMI 面板开关解析重写（整数回绕、`if/elif/else`、复位标志、面板材质 setter 全链路）、法线/切线无损、嵌套 draw、EFMITTL alpha 烘焙免 Pillow、目录式模组选择器与 HiDPI 缩略图、拖放进度/失败反馈。
- 冲突按「两边都保留」处理：`bone_slots` 同时输出本分支的 `pass_through_conditions`/`switch_variables` 与上游的 `texture_only_passthrough`/`vanilla_fallback_conditions`；`parser` 同时执行 shader 变体去重与面板循环域补全；`switches` 采用上游 `effkeys`/`switch_states` 实现（排序、热键分配、标签去重），上游新增的开关语义测试全部通过。
- 条件解析：本分支的 DNF 引擎保留为导出主路径（`switch_condition_alternatives()`），并适配上游新增的 3 元组别名（`[变量, 可见值, 值域]`）与 `joint` / `draw_type` / `shader_pass` 守卫；同时提供上游签名的 `simple_swapkey_condition()` / `draw_switch_conditions()` 供工作台、查看器与上游测试复用。
- RabbitFX / EFMITTL 命名槽与上游新增分支合并为同一条 `_record_texture()` 路径，组件级与逐 draw 贴图引用都会写入。
- 上游 v1.0.11 的「冻结版优先加载磁盘 `studio/` 源码树」修复与本分支的 PyInstaller 打包兼容。

### 6. 发布工程与测试

- 重建便携目录时保留 `dependencies/`、`inputs/`、`outputs/`、`work/`、`cache/` 等用户数据（`--clean-data` 才会清空）。
- 新增 Linux 启动器、native-tools 离线种子、`.deb` 打包能力。
- 测试基线：Python `pytest`（当前 331 passed / 3 skipped）、前端 vitest（`src/**/*.test.ts`）、Tauri 构建；新增条件解析、骨骼调色板、键位、原生工具安装、Wine 设置等回归测试。

---

## 使用方式

### GUI

1. **依赖**：确认 Wine 前缀为游戏前缀（含 .NET 10），安装/复用共享工具与 EFF 框架。
2. **转换工作台**：拖入 EFMI/XXMI Mod 目录，选择角色（通常自动识别），设置输出、LOD、开关/颜色等选项后开始转换。
3. **Mod 库**：启用/停用、批量转换、热键编辑、纹理优化。
4. **查看器**：预览转换结果与官方模型。

### CLI

```bash
export EFMI2EFF_DEPS_DIR="$HOME/Games/EFFStudio/dependencies"
export WINEPREFIX="$HOME/Games/endfield"

python -m studio.cli.convert \
  --mod "/path/to/EFMI/Mod" \
  --character ardelia \
  --non-interactive --yes --audit
```

发布包内也有冻结的 `efmi2eff-cli`：

```bash
./efmi2eff-cli --mod /path/to/EFMI/Mod --non-interactive --yes --audit
```

### 常用环境变量

| 变量 | 作用 |
| --- | --- |
| `EFMI_WINE` | 指定 Wine 可执行文件（默认 `wine`/`wine64`） |
| `EFMI_WINE_PREFIX` | 工具进程使用的 Wine 前缀（优先于 `WINEPREFIX`） |
| `EFMI2EFF_DEPS_DIR` | Windows 工具链目录（`blender/`、`animestudio/`、`addon-scripts/`、`eff-resources/`） |
| `EFMI2EFF_DATA_ROOT` | 可写数据根（`work/`、`outputs/`、`inputs/`） |
| `EFMI_BLENDER` / `EFMI_ANIMESTUDIO` / `EFMI_EFF_ADDON` | 显式工具路径 |
| `EFMI_WINEFSYNC=1` | 保留 Wine fsync/ntsync（默认关闭，部分 .NET/Unity 工具会死锁） |
| `EFMI_WINE_XVFB=0` | 无显示器时关闭自动 `xvfb-run` 包装 |
| `EFMI2EFF_NATIVE_TOOLS_ARCHIVE` / `_SHA256` | 离线安装共享工具包 |

完整说明见 [docs/linux.md](docs/linux.md)。

---

## 注意事项与已知限制

1. **替换 Mod 文件后必须完整重启游戏。** EFF 的 F10 热重载无法完整替换已加载的 prefab/网格；在游戏运行中转换并写入 `plugin/mods/` 后只按 F10，日志会出现 `DEMAND-SHARED-GAP … reason=author resource changed before F10; reload the Mod generation`，模型可能显示旧/混合资源。请退出游戏再启动。
2. **Wine 前缀必须是 .NET 10 桌面运行时。** 只装 .NET Framework 4.x、Wine Mono 或 .NET 6/8 时 AnimeStudio 无法启动；依赖页会标为「缺少 .NET 10」。最省事的是直接使用游戏前缀（通常已带 10.x）。
3. **原生 Linux Blender 不支持导出。** 必须使用 Windows 便携版 Blender（Wine 自动运行）；这是 EFF_Blender 插件加载 Windows DLL 的限制。
4. **`$mask` 这类只能切换原版 renderer 的开关无法在 EFF 表达。** 转换器会按默认值隐藏对应原版部件，并在报告 `switches_unmapped` 中列出；若要真正可切换，需要把官方几何导出成作者 Part（尚未实现）。
5. **以下 EFMI/RabbitFX 特性不会进入 EFF：** cutout、动态换色、RabbitFX 的 Ctrl+K 面板、自定义着色器状态。`ps == <shader>` 分支只保留普通 draw，其 0.6 透明混合状态不会烘进材质，透明件可能比原版更实。
6. **`$stocking = 1` 是裸腿状态。** Ardelia 等 Mod 的默认状态可能显示裸腿，按 Mod 自带键（如 `Ctrl+I`）切换白色裤袜；这不是缺件。
7. **物理/LOD 选项仍是实验性的。** `--physics inherit` 与 LOD 路由建议先在查看器/审计中确认；每个 Mod 转换后跑 `--audit` 更稳妥。
8. **8K 贴图很吃显存。** 可用纹理优化（单包/全库降 2K/1K BC7/BC5，带备份与还原）。
9. **重建便携目录默认保留用户数据。** 只有传 `--clean-data` 才会清空 `dependencies/`、`inputs/`、`outputs/`、`work/` 等目录；升级发布包前请确认。
10. **反作弊/服务条款风险自负。** 本项目不包含任何游戏资源；使用 Mod 可能违反游戏 ToS，风险由使用者承担。

---

## 从源码构建 / 测试

### 前端与 Tauri 运行库（Debian/Ubuntu）

```bash
sudo apt install libwebkit2gtk-4.1-dev libgtk-3-dev libsoup-3.0-dev \
                 librsvg2-dev build-essential curl file zenity
curl --proto '=https' --tlsv1.2 -sSf https://sh.rustup.rs | sh -s -- -y --profile minimal
pnpm install --dir apps/studio-desktop
```

### 开发运行

```bash
export EFMI2EFF_DEPS_DIR="$HOME/Games/EFFStudio/dependencies"
export WINEPREFIX="$HOME/Games/endfield"
pnpm --dir apps/studio-desktop tauri dev
```

### 构建便携发布包

```bash
# 输出 release/Endfield-EFF-Studio-<version>-linux-x64-tauri/ 与同名 .zip
packaging/build_tauri_release.sh --zip --seed-native-tools /path/to/EFF_Shared_Native_Tools_v2.0.22.zip
```

`--seed-native-tools` 会把工具包与 SHA256 放在启动器旁边，首次安装无需联网。重建到已有目录会保留用户数据；`--clean-data` 才清空。

### 测试

```bash
python -m pytest -q
pnpm --dir apps/studio-desktop exec vitest run
```

---

## 目录结构（主要）

```
apps/studio-desktop/        Tauri 2 + React 桌面端
studio/                     产品运行时（CLI、pipeline、server、deps）
packaging/                  Linux 发布脚本与启动器
plugins/eff-mod-switcher/   游戏内 END 键换装插件（Windows DLL）
docs/                       Linux 迁移、转换管线等文档
tests/                      Python 回归测试
CHANGELOG.md                版本变更与发布说明
```

## 文档

- [Linux 运行与构建](docs/linux.md)
- [转换管线说明](docs/conversion-pipeline.md)
- [EFMI 输入格式](docs/efmi-input-format.md)
- [EFF Mod Switcher 插件](plugins/eff-mod-switcher/README.md)
- [更新日志](CHANGELOG.md)

## 许可与致谢

**[GNU AGPL-3.0](LICENSE)**。基于 [EFF](https://github.com/ssice-a/EFF)、[EFF-blender](https://github.com/ssice-a/EFF-blender)、[AnimeStudio](https://github.com/ssice-a/AnimeStudio)、[EFMI-Package](https://github.com/SpectrumQT/EFMI-Package)、[XXMITools](https://github.com/leotorrez/XXMITools) 构建。游戏资源版权归 Hypergryph 所有，本仓库不包含任何游戏资源。
