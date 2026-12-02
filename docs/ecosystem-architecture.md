# Endfield Studio 多生态架构说明（EFMI / EFF / BEM）

Endfield Studio（`https://github.com/Arborsm/Endfield-Studio`）采用「**共享内核层 + 三生态适配层 + 分组侧栏与统一总览桌面 UI（Tauri 2 + React 19）**」架构，支持《明日方舟：终末地》三大模组生态（**EFMI**、**EFF**、**BEM**）的统一管理、转换与全离线 3D 预览。

## 分层边界

### 1. 共享内核层

- **EFMI 通用语义解析与缓冲解码前端**：`studio/pipeline/efmi/*`（多 INI 递归合并、大小写无关键值、`BranchTracker` 条件栈与结构化多槽位材质变体、`switch_states.py` 开关状态收敛、顶点/索引/打包八面体 TBN/蒙皮/稀疏与计算着色器 ShapeKey 解码、动态 UV `cutout_refs` 收集）。
- **非 Blender 共享管线**：`studio/pipeline/shared/bone_slots.py`（合并骨架与非合并骨架区间解析、跨组件供体槽位映射及 0-Armature 静态网格识别，不依赖 `bpy`）。
- **基础与查看器服务**：
  - `studio/core/{characters,official_sources,mod_profiles,cache_manager,settings,effmesh_io,update_checker}.py`（其中 `official_sources.py` 统一管理查看器与转换器共用的 `inputs/eff-character-sources/<stem>.eff` 官方角色与武器解包底座）；
  - `studio/core/mod_library/{service,drop}.py`（三格式拖放分类、`.7z`/`.zip`/`.rar` 多后端安全解压与多 Mod 共享 `namespace` 拆分）；
  - `studio/viewer/*`（15 个查看器模块：包描述、本地 VFS ACL v10 动画 `local_anim_glb.py`、菜单状态机 `local_anim_index.py`、94 组骨骼面部表情 `local_face_rig.py`、伴生实体与挂件 `local_companions.py`、动作编排与音效桥接 `local_animations.py`、`warfarin_clips.py` 在线回退、NPC 与基建设施支持）；
  - `studio/deps/*`（工具链与三生态加载器自动探测与 single-flight 下载安装）、`studio/server/*`（物理隔离 `stdout` 的 JSON-RPC sidecar）。
- **桌面前端与冻结打包**：
  - `apps/studio-desktop/`：分组侧栏与三加载器状态矩阵首页（`src/pages/home/`）、统一模组库 `src/pages/library/`（`LibraryPage` + `useLibraryController` + `BemModOptionsDialog` + `LibraryProfileBar`）、集中式 83 方法类型化契约 `src/rpc/schema.ts`、3D 摄影棚查看器 `src/viewer/` + `src/pages/viewer/`，以及自动化 WebView2 CDP 截图工具 `scripts/capture-readme.mjs`；
  - `packaging/{studio-backend,efmi2eff-cli}.spec` 与 `packaging/build_tauri_release.{ps1,sh}`：统一负责 Windows 与 Linux 便携包冻结组装及冒烟校验。

### 2. 三生态适配层（`studio/ecosystems/`）

所有生态均实现 [base.py](../studio/ecosystems/base.py) 中的 `EcosystemAdapter` 协议，无反向 `ecosystems → server` 依赖，并统一通过 `studio/server/methods/ecosystem.py`（`ecosystem.*` RPC）对外暴露：

| 生态 | 路径 | 运行时启停语义 | 转换器 |
|---|---|---|---|
| **EFMI (XXMI)** | `studio/ecosystems/efmi/` | 启动方式选择（原版 vs `XXMI Launcher.exe --nogui --xxmi EFMI`），单模组用 `DISABLED ` 目录前缀 | 无（源生态，提供一键送往 EFF 工作台/队列或 BEM 转换出口） |
| **EFF** | `studio/ecosystems/eff/`（含 `orchestrator,source_gen,blender_runner,post_export,convert_cmd`） | 重命名 `plugin/eff.dll` ↔ `plugin/eff.dll.disabled`（绝不动共享代理 DLL；需重启游戏） | Blender 5.2 + EFF_Blender + AnimeStudio（支持 37+ 可操作角色、特殊/首领形态与全部 87 把官方武器 `wpn_*`） |
| **BEM (BE Next)** | `studio/ecosystems/bem/` | `runtime.ini` `[CustomModel]` + `[Mod.<id>]`（同角色互斥单包、1.1 选项组与 1.5 驱动热键预设）+ `xinput1_4.dll` 归属校验 | 纯 Python 缓冲直通 + `vb2` 重映射 + BEM 1.0/1.1/1.3 打包（`BemConverter.exe` 校验或原生 Zstd 写入，免 Blender） |

### 3. 三格式全离线优先 3D 查看器归一化

`viewer.describe` 自动识别 EFF 目录、`.bem` / BEM-ZIP 文件、EFMI 模组目录以及官方解包预制体（动态发现全部可操作干员、武器、NPC 与基建设施）：
- **EFF 与官方资产**：由 `studio/viewer/package_descriptor.py` 解析，直接接入本地 VFS 离线解码的骨骼动画、UI 菜单状态机、94 组骨骼表情、独立骨架常驻伴生实体（如艾尔黛拉粉羊）与同步多语种音效（缺少本地游戏资产时自动回退 Warfarin 在线源）。
- **BEM / EFMI**：分别由 `bem/viewer.py`、`efmi/viewer.py` 解码紧缩几何、蒙皮（BEM stream 2 / EFMI `vb2` 合并骨架重映射）与形态增量并写入带 LRU 上限的 `work/viewer-cache/<eco>/<md5>/*.mesh`（标准 `EFFMESH\0` 二进制格式）；存在官方源 `inputs/eff-character-sources/<stem>.eff` 时自动借用官方 `.skel`、精确 `bindposes`、Warfarin 卡通材质、伴生实体与未替换 `baseParts`，支持完整的骨骼动画、面部表情、开关/选项切换、滑条形变、「对比原版」与一键裁切写入 4:3 `preview.jpg` 封面。

### 4. GameBanana 多模式部署与失败兜底

`gb.download.start` 接收 `targetEcosystem`（`efmi` / `eff` / `bem` / `none`），下载完成后按 `(源包格式, 目标生态)` 路由执行导入或转换；若格式不匹配或转换失败，保留源文件与暂存目录，并通过 `gb.download.redeploy` 支持一键改部署（如「改部署到 EFMI 原版」或「改转 BEM」）而无需重复下载。
