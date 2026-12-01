# Endfield Studio 多生态架构说明（EFMI / EFF / BEM）

Endfield Studio 采用「**共享内核层 + 三生态适配层 + 3-Tab 非对称桌面 UI**」架构，支持《明日方舟：终末地》三大模组生态的统一管理、转换与 3D 预览。

## 分层边界

### 1. 共享内核层

- **EFMI 解析与缓冲解码前端**：`studio/pipeline/efmi/*`（INI 状态机、命令解析、顶点/索引/打包 TBN/蒙皮/ShapeKey 解码）。
- **非 Blender 共享管线**：`studio/pipeline/shared/bone_slots.py`（合并骨架区间解析与 catalog/EFF 骨骼槽位映射，不依赖 `bpy`）。
- **基础服务**：`studio/core/{characters,settings,effmesh_io,update_checker}.py`、`studio/core/mod_library/drop.py`（三格式分类）、`studio/deps/*`（依赖自动下载）、`studio/server/{jobs,downloads}.py`、`studio/server/methods/{gamebanana,viewer,queue}.py`。

### 2. 三生态适配层（`studio/ecosystems/`）

所有生态均实现 [base.py](file:///e:/Arbor/efmi-to-eff-analysis/studio/ecosystems/base.py) 中的 `EcosystemAdapter` 协议，并统一通过 `studio/server/methods/ecosystem.py`（`ecosystem.*` RPC）对外暴露：

| 生态 | 路径 | 运行时启停语义 | 转换器 |
|---|---|---|---|
| **EFMI (XXMI)** | `studio/ecosystems/efmi/` | 启动方式选择（原版 vs `XXMI Launcher.exe --nogui --xxmi EFMI`），单模组用 `DISABLED ` 目录前缀 | 无（源生态，提供一键转 EFF / BEM 出口） |
| **EFF** | `studio/ecosystems/eff/` | 重命名 `plugin/eff.dll` ↔ `plugin/eff.dll.disabled`（绝不动共享代理 DLL；需重启游戏） | Blender 5.2 + EFF_Blender + AnimeStudio |
| **BEM (BE Next)** | `studio/ecosystems/bem/` | `runtime.ini` `[CustomModel]` + `[Mod.<id>]`（同角色互斥单包）+ `xinput1_4.dll` 归属校验 | 纯 Python 缓冲直通 + `vb2` 重映射 + `BemConverter.exe`（免 Blender） |

### 3. 三格式 3D 查看器归一化

`viewer.describe` 自动识别 EFF 目录、`.bem` / BEM-ZIP 文件与 EFMI 模组目录：
- **EFF**：直接走既有 `describe_package`（完整骨骼动画、表情、开关、形态）。
- **BEM / EFMI**：分别由 `bem/viewer.py`、`efmi/viewer.py` 解码几何、蒙皮（BEM stream 2 / EFMI `vb2` 合并骨架重映射）与 BEM 1.3 稀疏形态增量并写入 `work/viewer-cache/<eco>/<md5>/*.mesh`（完整标准 `EFFMESH\0` 二进制格式，含 `skinWeights`/`skinBones`/`bindposes`/`bonePaths`/`blendFrames`）；存在官方角色源 `inputs/eff-character-sources/<chr>_postmodel.eff` 时自动借用官方 `.skel`、精确 `bindposes`、Warfarin 卡通材质与未替换 `baseParts`，支持完整的骨骼动画、面部表情、BEM 1.1 选项开关与 BEM 1.3 滑条形变实时预览。

### 4. GameBanana 多模式部署与失败兜底

`gb.download.start` 接收 `targetEcosystem`（`efmi` / `eff` / `bem` / `none`），下载完成后按 `(源包格式, 目标生态)` 路由执行导入或转换；若格式不匹配或转换失败，保留源文件与暂存目录，并通过 `gb.download.redeploy` 支持一键改部署（如「改部署到 EFMI 原版」）而无需重复下载。
