# EFMI to EFF Analysis

把 EFMI/XXMI 角色 mod 转换、重建并导出为 Arknights: Endfield EFF mod 的研究仓库。

当前目标是先把角色 mesh、UV、材质引用和骨骼绑定做成可验证的静态 LOD0 包，再逐步恢复开关、换装、颜色变体和 physics。所有结果都必须先通过离线审计/回读，再进游戏验证。

## 当前状态

- 梨诺 静态 LOD0 材质测试包：`outputs/exports/梨诺-efmi-static-test-v5-xfix`
  - 已安装为 `E:\Games\GRYPHLINK\games\Arknights Endfield\plugin\mods\梨诺-efmi-static-test`。
  - 已修复 Format 3 `bone_sources` 跨 Component 混用导致的运行时拉丝候选根因。
  - 已接上第一版 EFMI 材质链路：按官方 submesh/material slot 导出，并覆盖 `Diffuse/NormalMap/LightMap` DDS。
  - 离线验证：官方 EFF importer 回读成功；几何审计 0 个坏顶点/坏权重；骨骼来源审计 0 mismatch；EFMI DDS 原样 passthrough。
- 庄方宜静态 LOD0 材质测试包：`outputs/exports/zhuangfangyi-efmi-static-test-v5-xfix`
  - 已安装为 `plugin\mods\zhuangfangyi-efmi-static-test`。
  - 使用同一通用管线重建：隐藏变体不导出，C2/C8 输出隐藏替换，TTL 布料写透明材质近似。
  - 离线验证：17 个 mesh resource 回读成功；bone_sources 371 组 0 mismatch；几何审计 0 个坏顶点/坏权重。
- 已知错误的旧 physics/audit 包已移动到 `plugin\disabled_mods\`，不会再被 `plugin\mods` 扫描。

详细测试状态见 `docs/sample-status.md`。

## 目录

- `docs/`：正式项目文档。
- `tools/`：解析、重建、骨骼映射、导出和审计脚本。
- `inputs/efmi-mods/`：EFMI/XXMI 输入 mod。
- `inputs/eff-source/`、`inputs/eff-character-sources/`：官方 EFF 参考包。
- `reference/upstream/`：上游研究仓库，使用 git submodule 固定版本。
- `reference/AnimeStudio_v1.9.7_net10.0-windows/`、`reference/efmittl-0.5.7/`：第三方工具，本地保留。
- `work/`：Blender 工程、VFS 缓存、贴图预览和临时探针。
- `outputs/exports/`：导出的 `.eff` 测试包，不提交。
- `outputs/reports/`：小型 JSON/log/PNG 审计报告，作为可复现证据提交。

大型输入、贴图、`.blend`、导出包和缓存默认不进入 git；`.gitignore` 已覆盖。

## 一键转换 CLI

当前推荐入口是 `tools/convert_mod.py`：

```powershell
python tools/convert_mod.py `
  --mod inputs/efmi-mods/zhuangfangyi-summer-1.1 `
  --character zhuangfangyi
```

CLI 会按顺序自动解析依赖：

1. Blender 5.2：优先使用 `--blender`、`EFMI_BLENDER`、`dependencies/blender/blender.exe`，再查本机安装；找不到时会先提示，确认后下载 Blender 5.2.5 portable zip 并校验 SHA256。
2. EFF_Blender addon：优先使用 `--eff-addon`、`EFMI_EFF_ADDON`、发行目录/依赖目录和本机 Blender addon；找不到时确认后下载 v0.50.38。
3. EFF shared native tools：复用 addon 自己的 `ensure_native_tools()` 和共享缓存；缺少时先提示再准备。
4. AnimeStudio：仅在需要生成官方 `.eff` source 时解析；找不到时确认后下载 v1.9.7。
5. 游戏目录：优先 `--game`/`EFMI_GAME`，然后扫描常见 `Games/GRYPHLINK/games/Arknights Endfield` 路径；仍找不到会提示输入。

如果角色配置里的官方 source 不存在，CLI 会用 AnimeStudio 自动生成。它先尝试下载最近的预建 Endfield index；若与当前游戏内容不匹配就丢弃并回退本地增量索引构建。首次本地构建可能很慢并产生数百 MB 缓存，之后会在 `dependencies/animestudio-workspace` 复用。

常用参数：

```powershell
# 非交互自动确认下载
python tools/convert_mod.py --mod <mod> --character zhuangfangyi --yes --non-interactive

# 指定便携 Blender、游戏目录和中间文件目录
python tools/convert_mod.py --mod <mod> --character zhuangfangyi `
  --blender D:/tools/blender-5.2.5-windows-x64/blender.exe `
  --game "E:/Games/GRYPHLINK/games/Arknights Endfield" `
  --work work/my-conversion --reports outputs/my-reports

# 强制重新生成官方 source
python tools/convert_mod.py --mod <mod> --character zhuangfangyi --regenerate-source
```

`--work` 目录会保留各阶段 `.blend`、贴图预览和日志；`--reports` 保存 slot map、attach、cloth weight 和导出 JSON。结束时会打印 `DONE/WORK/LOGS/REPORTS`。

## 转换管线入口

静态 LOD0 管线的当前顺序：

1. `tools/efmi_mod_reconstruct.py`：解析 EFMI INI/buffer，生成重建 mesh。
2. `tools/build_bone_slot_map.py`：把 EFMI merged-skeleton 全局槽位映射到官方 EFF mesh palette。
3. `tools/apply_bone_names.py`：把 `vg_<slot>` vertex group 改名成真实骨骼叶名，并记录全局 slot → Component donor 元数据。
4. `tools/import_official_and_attach.py`：导入官方 EFF package，挂官方骨架并验证缺骨/静止位移。
5. `tools/export_reconstructed_efmi.py`：按对象限定 bone-source catalog，调用官方 exporter 写 Format 3 包。
6. `tools/audit_exported_bone_sources.py`：审计导出的 `bone_sources` 是否仍指向每个 merged slot 的正确 Component donor。
7. `tools/verify_eff_import.py` + `tools/audit_eff_import_geometry.py`：用官方 importer 回读包，并检查 NaN、离群顶点和权重。

完整命令示例和每步产物见 `docs/conversion-pipeline.md`。

## 文档索引

- `docs/efmi-input-format.md`：EFMI/XXMI 输入格式、buffer、条件表达式和 merged-skeleton 语义。
- `docs/conversion-pipeline.md`：当前静态转换流程、验证命令和已知坑。
- `docs/sample-status.md`：庄方宜/梨诺 样例、当前安装包、测试重点和已知问题。
- `docs/zhuangfangyi-efmi-to-eff-conversion-status.md`：庄方宜样例的详细状态页。

## 克隆后恢复

```powershell
git submodule update --init --recursive
```

大型输入目录需按本仓库约定放回 `inputs/`；默认不会由 git 提供。

## 当前关键样例

- 庄方宜 EFMI：`inputs/efmi-mods/zhuangfangyi-summer-1.1`
- 梨诺 EFMI：`inputs/efmi-mods/梨诺 Moonlit Violet Ver Zenkashiki`
- 庄方宜官方 EFF：`inputs/eff-character-sources/chr_0030_zhuangfy_postmodel.eff`
- 梨诺 官方 EFF：`inputs/eff-character-sources/chr_0035_梨诺_postmodel.eff`
