# 更新日志

本项目遵循 [Semantic Versioning](https://semver.org/lang/zh-CN/)；正式 GitHub Release 的发布说明从本文件对应版本章节提取。

## [Unreleased]

### 新增
- **三加载器多生态统一管理（EFF / EFMI / BEM）**：品牌更名为 **Endfield Studio**（保留旧版 `%APPDATA%/Endfield-EFF-Studio` 数据目录自动兼容），新增 `studio/ecosystems/` 统一后端抽象与 `ecosystem.*` RPC，支持 EFF、EFMI（XXMI Launcher）、BEM（Better Endfield Next）三套 Mod 生态共存、独立启停与同界面管理。
- **BEM 1.1 / 1.3 纯 Python 转换管线**：支持 `EFMI → BEM` 与 `EFF → BEM` 一键转换，按官方源与 BEM 打包规范输出骨骼权重、贴图与配置。
- **3D 查看器多生态直览**：查看器支持直接加载 **EFMI** 与 **BEM** 模组包，补齐骨骼动画回放、开关/变体切换与形变滑条；模组包选择器新增 BEM / EFMI 生态分区与徽章。
- **XXMI Launcher 与 Better Endfield Next 一键安装接入**：依赖页与后台任务新增 XXMI Launcher（EFMI）与 Better Endfield Next（BEM）自动探测、版本更新检测与一键安装/卸载流程。
- **GameBanana 模组站多生态下载路由**：下载中心与详情页根据识别结果（EFF / EFMI / BEM）自动分流至对应生态库或转换队列。
- **缓存与存储管理面板**：新增 `studio/core/cache_manager.py` 与 `app.cacheSummary` / `app.clearCache` RPC，依赖页新增「缓存与存储管理」卡片，按类别展示暂存解压、导出副本、AnimeStudio 原始 `.ab` 缓存、贴图缓存等磁盘占用，支持一键安全清理或单项清理。
- **3D 查看器全离线本地动作与面部表情系统**：新增 `studio/viewer/` 下的 `local_anim_index.py`、`local_anim_glb.py`、`local_face_rig.py` 与 `local_animations.py`（`studio/core/` 保留同名兼容转发垫片），直接从本地游戏包（`endfield_assets.eidx` + `.ab` + `Json/SkeletalMorph` + `USPC` StringPool）直解全角色 ACL v10 骨骼动画为标准 GLB（与参考 GLB 误差 `< 1e-5`）、解析本地 UI `AnimatorController` 菜单切页状态机（含总览/武器/装备/技能/升级/编队与战斗/移动分组）及骨骼面部表情系统（94 组情绪、眨眼/眼球微动与角色战斗表情曲线，与参考曲线零误差），查看器默认离线优先、免外网下载（仅在未配置本地游戏或缺少本地运行时自动回退 Warfarin）；动作面板底部新增 `本地离线` / `Warfarin 在线` 来源徽章，回退时在日志页输出明确告警。
- **3D 查看器「设为封面」与「对比原版」**：新增 `viewer.savePreview` RPC，在查看 Mod 时可一键将当前 3D 镜头居中裁切为 4:3 高清 `preview.jpg` 写入模组目录并刷新库缩略图；查看 Mod 时顶部栏支持一键「对比原版 / 返回模组」切换。
- **模组冲突检测、同角色互斥与方案预设（Profiles）**：新增 `studio/core/mod_profiles.py` 与 `library.profiles.{list,save,apply,delete}` RPC 及共享工具栏 `LibraryProfileBar`——EFF / EFMI / BEM 三个模组库均支持同角色多启用冲突提醒、持久化「同角色互斥」开关、以及一键保存/应用整套启用方案（EFF 同步保存/恢复 `state.ini` 开关状态）；EFF 卡片菜单新增「转换为 BEM」快捷入口。
- **转换结果健康摘要与干员指纹同步工具**：`convert.py` 导出完成输出结构化 `HEALTH` 摘要（网格/贴图/开关/滑条/物理/退化三角修复计数）并在工作台展示状态胶囊；新增 `scripts/build_character_fingerprints.py` 支持从本地解包官方源增量更新 `config/character_fingerprints.json`。
- **打包安全加固与前端路由懒加载**：`packaging/studio-backend.spec` 与 `packaging/efmi2eff-cli.spec` 补齐 `pythonnet`/`clr_loader` 及本地离线动画与 `studio.*` 子包自动收集，新增 `scripts/smoke_frozen_backend.py` 并在 `packaging/build_tauri_release.ps1` 自动执行冻结后端冒烟校验；`router.tsx` 与 `vite.config.ts` 启用路由级 `React.lazy` 懒加载与 `vendor-three`/`vendor-fluent`/`vendor-react` 分包，主入口 JS 体积大幅下降；移除废弃占位 `App.tsx`。
- **前端类型化 JSON-RPC 契约与全栈 CI 门禁**：桌面前端新增集中式协议契约表 `src/rpc/schema.ts`（`RpcMethodMap` 完整覆盖全部 83 个后端 JSON-RPC 方法的参数与返回类型）并补齐 `@tanstack/react-router` 全局路由类型注册与类型安全导航；仓库根目录新增 `pyproject.toml`（统一配置 `pytest` 与 `ruff` Google 风格规则）、`.editorconfig` 与 `.clang-format`；扩展 `scripts/check_i18n.py` 同步校验桌面前端 `en.json` / `zh-CN.json` 全部 813 个键名及 `{{placeholder}}` 占位符一致性；`.github/workflows/check.yml` 新增前端 `typecheck` / `vitest` / `vite build`、Tauri Rust `cargo fmt --check` / `clippy -D warnings` 及切换器与 Blender 预览插件 i18n 生成器 `--check` 全栈门禁。
- **全目录武器目标（`wpn_*`）自动识别与无骨骼静态网格转换管线**：`config/characters.json` 与 `config/character_fingerprints.json` 收录全部 87 把官方武器目标（中英双语本地化名称、R16/R32 CRC32C IB 哈希与 LOD0 索引计数指纹），支持离线/在线自动识别武器 EFMI Mod（如 `楔子替换艺术暴君` → `wpn_pistol_0008`）、未手动配置 `game_dir` 时自动探测游戏目录解包官方武器/角色 `.eff` 源、支持 `bones_count == 0`（无 `vb2` / 0 `ARMATURE`）纯静态 `MeshS_*` 重建与导出、`$mesh_lod` 层级过滤、同范围 `CustomShader_*Emissive*` 发光叠加折叠，以及副件 `ib_skip_only` 隐藏替换。
- **UV 遮罩动态裁切（`cutout_refs`）、开关联动形变绑定与多后端 `.rar` / 多子包共享命名空间入库**：新增 `studio/pipeline/blender/export/cutouts.py`（在 DirectX UV 空间按像素采样 `ps-t61`/`ps-t116` `FXMap`/`Cutout` 遮罩，按开关状态做末次写入优先分区、合并等价三角面掩码并紧缩导出无穿模/无叠模子网格，兼容 Blender 5.2 Mesh 绑定顶点组权重保留）与 `shape_bindings.py`（将 `[Present]` 中由服装开关驱动的防穿模形变自动编译为 Format 3 `[Parameter*]`/`[Binding*]` 表达式，并保留 `max > 1.0` 滑条上限）；`safe_extract_archive` 新增 `7z.exe` / Windows 内置 `System32\tar.exe`（bsdtar RAR5）/ `UnRAR.exe` 多后端隔离解压与穿越/重解析点安全校验，多 Mod 压缩包拆分时自动保留祖先/兄弟共享 `namespace` 控制器与跨命名空间形变（`$\Ns\var`）。

### 变更
- **官方角色解包资产统一收口**：新增 `studio/core/official_sources.py` 作为唯一权威路径解析器——官方模型查看器与转换器现在共用 `inputs/eff-character-sources/<stem>.eff`（不再把角色解包到互不相通的 `work/viewer-official/<hash>/`），并自动兼容迁移旧版散落解包，彻底消除双份解包与 Mod 预览缺失原版头/发/贴图的问题。
- **转换与暂存去重**：`convert.py` 使用 `--install` 且未显式指定 `--out` 时直接移入目标模组库，不再在 `outputs/exports/` 留下永久双份副本；拖入压缩包直接解压进暂存区后原子重命名（免二次全盘拷贝），批量队列转换完成或移除/清空时自动回收对应 `work/dropped-efmi/` 暂存目录；`work/viewer-tex-v2` 增加 512 MiB LRU 上限并清理废弃的 v1 `viewer-tex` 目录。
- **首页与侧栏导航重构**：首页改为面向三加载器的统一总览，状态矩阵一目了然；侧栏采用按三加载器分组（EFF / EFMI / BEM）+ 通用工具区（3D 查看器、模组站、依赖管理、日志、设置）的导航结构，取代顶部 Tab 切换。
- **依赖页按三加载器分栏展示**：依赖页拆分为 EFF / EFMI / BEM 三个清晰分区，直接显示各组件当前版本与最新可更新状态。
- **EFF / EFMI / BEM 三生态模组库架构统一**：收拢为统一的 `src/pages/library/` 模块化架构（`LibraryPage` + `useLibraryController`，`UnifiedLibraryView` 保留兼容重导出），让 EFMI 与 BEM 模组库拥有与 EFF 模组库一致的角色筛选侧栏、4:3 卡片网格/列表双视图、启停控制与工具栏体验。
- **EFF Mod Switcher 默认热键统一为 `END`**：将 `eff_mod_switcher.ini` 配置模板及界面全部提示文案从 `F9` 统一更新为 `END`（与插件默认实现及文档一致），并支持自动读取已有 `eff_mod_switcher.ini` 中的实际 `toggle_key`。
- **后端分层解耦、前端大组件拆解与打包/全栈 Google 代码规范对齐**：抽离 `studio/viewer/` 独立子包（收拢 15 个查看器与本地动画模块）及 `studio/core/mod_library/service.py`、`studio/ecosystems/eff/{orchestrator,source_gen,blender_runner,post_export,convert_cmd}.py`，彻底消除 `ecosystems → server` 与 `server → cli` 反向依赖并保留旧路径兼容重导出；合并收敛 EFMI 开关状态计算至 `studio/pipeline/efmi/switch_states.py`，并为 `studio/pipeline/blender/` 全部脚本补齐可安全导入的 `main()` 入口守卫；统一 EFF / EFMI / BEM 模组库页面实现，将 `ViewerPage.tsx`、`ViewerPanels.tsx`、`DepsPage.tsx`、`WorkspacePage.tsx`、`GbDetailPage.tsx` 拆解为独立自定义 Hooks 与职责清晰的子组件；PyInstaller 冻结配置统一收口至 `packaging/`（通过 `collect_submodules` 自动收集子包），清理 `locales/studio/` 遗留的 494 个废弃 PySide6 翻译键、从 Git 索引移除本地 `CNKeys.json`、分离 `apps/studio-desktop/e2e/` 测试与 `scripts/` 截图工具，并将全仓 Python、TypeScript/CSS/HTML、Rust、C++ 与 Shell 代码对齐 Google Style Guides。

### 修复
- **后端连接变慢与启动探测风暴**：`find_eff_native_tools()` 本地命中后立即返回，不再无条件扫描 `~/Games` 与 `%LOCALAPPDATA%`；`_blender_unicodedata_file()` 在 Windows 下短路返回，跳过 Linux `.so` glob；服务端为轻量握手/元数据 RPC 分配独立快车道，并通过 4 秒短 TTL 单飞缓存合并并发 `probe_all()`；首页 `HomePage` / `UpdatesCard` / `MigrationBanner` 等待 `backendState === 'ready'` 后再发起探测，消除握手排队卡顿。
- **角色自动识别漏判与 CrossIB 误判为洛茜**：内置 37 个角色（含 `zhuangfangyi_ult`）的静态 EFMI IB 哈希与 LOD0 网格索引指纹表（`config/character_fingerprints.json`），无需预先解包即可精准识别无名/外文 Mod（如 `Velvet Reverie`、`管理员 基石`、`NEUROLINKFANGYI`、`티폰_스쿨미즈`、`Zhuang Fangyi Ultimate`）；别名匹配改为词边界 + 去空格规范化并跳过 `CrossIBClassifier.ini` 等辅助脚本，彻底修复 `CrossIBClassifier` 误匹配 `rossi` 导致莱万汀 Mod 被错当洛茜转换的问题。
- **3D 查看器官方干员目录缺失头像与中文名**：修复 `viewer.listPackages` 遍历 `prefab_catalog` 时漏掉 `category == 'operator'` 的 `roster` 查表分支，全部 36 位官方干员均正常显示头像与本地化名称；`prefab_catalog` 扫描结果持久化缓存到 `work/cache/prefab-catalog.json`（按 `eidx` mtime+size 失效），冷启动列表耗时由 ~3.3s 降至 ~0.47s。
- **转换解包与导出前耗时优化**：`generate_eff_source()` 按 `Endfield.exe` 与 `endfield_assets.eidx` 指纹复用 24 小时内的索引校验时间戳跳过重复 `--update-eff-index`（实测冷转换免去 ~25s 索引扫描）、Windows 下优先使用进程内 `endfield_exporter` 并在完成后清理 staging；`texture_hash.py` 改用 4096 路 NumPy GF(2) 并行分条 CRC32C（较纯 Python 快约 8 倍）并持久化 `source/.texture-hashes.json` 缓存；`bone_slots.py` 按偏移跳读 `.mesh` 头部免全量解码顶点/蒙皮数组；`materials.py::transfer_author_channels()` 与 `entry.py` 材质槽赋值改用 `foreach_get`/`foreach_set` + NumPy 向量化，`reconstruct.py` 对相同绘制范围改为浅拷贝复用，导出前开销由 4.73s 降至 0.69s；`repair_degenerate_triangles()` 全面 NumPy 向量化，消除数万退化三角的纯 Python 循环开销。
- **3D 查看器动作冷加载与烘焙提速**：`warfarin_clips.py` 启用线程安全 HTTPS Keep-Alive 连接池 + `gzip` 压缩，`list_character_clips()` 的 8 路角色动作/特效/音效清单与 `motion_textures()` 外部道具贴图改为 `ThreadPoolExecutor` 并发拉取（实测无缓存动作后端总等待由 10.05s 降至 2.65s，提速 3.8×）；前端 `ClipCache` 改用 2 实例常驻 `BakeWorkerPool` 并按 `rigKey` 缓存骨骼骨架，`bakeClipForSkeleton()` 预分配 `Float32Array` 轨道缓冲并缓存每帧父级逆矩阵，减少冷加载卡顿。
- **模组包选择器与依赖页 Tab 记忆**：3D 查看器「选择模组包」弹窗（`官方/模组`、`EFMI/EFF/BEM` 与官方分类）及依赖管理页（`EFMI/EFF/BEM`）的当前分页持久化至 `localStorage`，下次打开自动恢复上次位置。
- **3D 查看器切换资源卡加载与动作列表空白**：`studio.server` 启动时通过 `os.dup`/`os.dup2` 将 JSON-RPC 协议通道与标准输出彻底物理隔离（任何 Python `print` / 原生库 / `.NET Console.WriteLine` 全部重定向至 `stderr`，杜绝 `[deps] game directory ...` 等输出污染或截断 JSON-RPC 响应）；`EndfieldExporter` 增加可重入锁防止多路并发 RPC 竞争 C# `EndfieldVfsArchive`；`viewer_index.export_package` 对已解包资产先无锁快返不再被后台解包阻塞；`list_local_character_clips` 改为按需惰性初始化 `.NET`/VFS 并缓存面部动画索引、仅预扫多段串联动作，已缓存角色毫秒级返回；前端 `rpc/client.ts` 监听 `studio-backend-exit` 立即拒绝悬挂请求，`ViewerPage` 补齐动作加载态 Spinner、加载浮层「取消」按钮与 `ddsTexture` 几何体释放，避免切包假死或误报空列表；`config/characters.json` 为莱万汀补充 `史尔特尔` / `surtr` 别名。
- **3D 查看器官方干员/武器动态发现（补全米米诺）& 模型面板统一化**：将 `viewer.listPackages` 对干员与武器的静态白名单过滤（`OPERATOR_ORDER` / `WEAPON_ORDER`）改为直接从本地 `endfield_assets.eidx` 动态发现（`is_playable_operator` / `is_catalog_weapon`，自动排除 `memory_shell`/`_ult`/`_refined` 变体，旧表仅作优先排序提示），后续游戏新增干员与武器无需手改代码即可自动出现；同步补齐 **米米诺**（`chr_0039_mimino`，含本地 747 条动作与骨骼表情）128×128 头像 `assets/character_icons/mimino.png`（官方干员目录现为 37 位）；重构 3D 查看器右侧「模型」面板为与动画/选择器一致的单色 `wf` 摄影棚玻璃风格（按键开关 / 部件双页签、单色墨黑激活胶囊、精简预设输入条、固定底部重置/保存栏、自定义细滚动条并移除违和蓝底 Fluent 控件）。
- **全链路无缓存基准脚本**：新增 `scripts/bench_cold_pipeline.py`，可在隔离临时目录中测量 3D 查看器动作冷加载与 EFMI→EFF 冷转换的逐阶段耗时。
- **依赖安装并发竞态导致 Blender/压缩包损坏**：`deps.install` 新增按资源锁组的 single-flight 互斥去重（含 `shared-tools` 对 `blender`/`eff_addon`、`index` 对 `animestudio` 的跨依赖锁）；`component='all'` 与前端一键补全改为单进程顺序执行 `install-all`；下载改写唯一 `.part` 临时文件并在 SHA-256 校验通过后原子 `os.replace`，解压改用唯一 `.extracting` staging 目录。
- **EFMI 3D 查看器缓存暴涨**：通过 `compact_indexed_mesh` 顶点紧缩、相同几何 `.mesh` 去重与 512 MB LRU 缓存清理，修复大型多绘制 EFMI Mod 查看器缓存膨胀问题（实测样本由 40.2 GB 降至 ~17.7 MB）。
- **EFF 运行时禁用态误报为未安装**：当游戏目录下存在 `eff.dll.disabled` 时，探测结果正确识别为“已安装（已禁用）”而非“未安装”，并在安装/卸载时同步清理残留文件。
- **诊断包未打包自动探测的游戏日志**：`write_diagnostic_zip` 在 `settings.game_dir` 未手填时回退使用 `env_info.game_dir.path` 的自动探测路径，确保正常收录 `plugin/eff_log.txt` 与 `plugin/eff_mod_switcher_log.txt`。
- **EFMI 材质分支组合爆炸**：修复 `studio/pipeline/efmi/material_setters.py::_merge_material_branches()` 未消去同守卫 `SuperSet` + `SuperRestore` 导致的 `G && !G` 逻辑矛盾，消除多层嵌套着色器条件引发的指数级绘制膨胀（实测 `xiaoyang-campus-jk` 由 118,780 条 draw / 6.28s 降至 102 条 draw / 0.43s）。
- **EFMI 框架内部守卫变量泄漏为可切换开关**：导出条件过滤 `$\EFMIv1\merged_skeleton_connected`、`$\EFMIv1\merged_skeleton_initialized` 等未绑定 `[Key*]` 的框架守卫变量，不再生成误导用户的 `[KeySwitch*]`，同时完整保留与其相与的真实 `$swapkey*` 开关。
- **跨平台 Shell 换行符与 Win32 DLL 卸载期析构安全**：更新 `.gitattributes` 并将 `packaging/*.sh` 统一转为 LF（`\n`）换行，修复 Windows 检出打包时 CRLF 导致 Linux 便携版/发布脚本 shebang 执行报错的问题；移除 `switcher_ui.h` 头文件级 `using namespace Gdiplus;`，并将 `eff_mod_switcher` 中非平凡析构的 Win32 DLL 全局/函数静态对象替换为 `NoDestructor<T>`，规避游戏退出 `DLL_PROCESS_DETACH` 阶段 Loader Lock 下的静态析构死锁与崩溃隐患；清理 `animestudio_runtime.py` 与 `endfield_exporter.py` 的 UTF-8 BOM，并修复 `DepsPage` 对不存在的 `ecosystem.runtime.probe` RPC 的无效调用。
- **3D 查看器本地离线模式播放无声与音频解锁失效**：`resolve_local_motion_audio()` 按动作 `m_Name` 将本地缓存/按需拉取的 Warfarin `sounds` / `tracks` / `moves` 音轨与多语种语音事件桥接至本地 `.glb` 动作，并将 `_build_local_moves()` 行键对齐标准命名（修复战斗技能覆盖菜单 `@skill` 与音轨映射漏配），同时缓存 `FALLBACK_VERSION` 并在 `motion_asset()` 遇到 403/404 时自动刷新版本重试；前端 `MotionAudio` 在已有用户交互激活态下挂载或默认配置时即刻解锁 `AudioContext`、补充 `pointerup` / `click` 解锁监听、提前预取原始音频字节、按倍速自适应漂移阈值并在切换动作时及时 `stop()`；Tauri `studiofs.rs` 补齐 `.m4a` / `.ogg` / `.opus` / `.mp3` / `.wav` 等 `audio/*` MIME 映射。
- **3D 查看器本地离线模式缺失艾尔黛拉粉羊等伴生实体、挂件与镜头**：新增 `studio/viewer/local_companions.py`，扩展本地动画索引（`abilityEntities`、`decoPrefabs`、`propClips`）与伴生骨架独立解码缓存，按菜单 `decoControllers` 状态与动作后缀自动配对合成伴生 `.glb` 动作（过滤 `disappear` / `display_off` 隐藏态，离线直解 `viewer.decoClip`）并桥接菜单武器挂件、`camera` 镜头与潜能特效元数据；`viewer.describe`（含官方/EFF/EFMI/BEM）按需解包并挂载常驻伴生实体 `.eff` 包（排除 `_low_postmodel` 与 `_ult_*` 投射物克隆）；前端 `EffScene` 按 `MotionPlayer.hasActiveProp` 门控伴生网格显隐并在停止播放时恢复 `effRest` 初始姿态。
- **EFMI/3DMigoto 语义引擎与 Blender Format-3 导出系统性根因修复（15 个复杂样本全量通过三件套审计）**：
  - **有限域布尔可见性求解与零叠模保证**：`command_parser.py` / `raw_crossib.py` 严格累积 `if/elif/else` 前序分支取反（`!(A) && B`），排除 `persist` 常量与面板开关误入 `dynamic_variables`；`export/conditions.py` 升级为完整 3DMigoto 布尔/关系/算术 AST 与四值不相交盒覆盖求解器（支持 `!(A || B)`、`< <= > >=`、浮点循环开关 `float_key_swaps` 与未映射 `persist` 默认值求值），彻底消除 `CONDITION_OR_OVERLAP` 退化 `visible=1` 导致的多躯干/多丝袜 Z-fighting 叠模。
  - **结构化多槽位/复合条件材质变体、作用域 `ps-t*` 备份恢复与自发光激活**：移除硬编码颜色变量名正则，改为对无绘制的开关分支结构化提取全槽位 `color_bindings`（支持 `$a == X && $b == Y` 复合条件、`else` 补集及 `; Draw Component` 注释后保留），严格在 `endif` 与 `Resource*Backup*`/`null` 处恢复槽位且禁止绘制局部贴图污染 `comp.texture_refs`（消除原版头发/尾巴被身体贴图覆盖与非默认分支贴图串色）；`raw_crossib.py` 补齐分支独立贴图栈、`EFMITTL\Draw`（保留预饱和 `opacity > 1.0` 乘数）、单臂条件 `ib` 切分与 `LOD[1-9]` 过滤；全面支持 `res`/`reference` 语法、`GlowMap -> _EmissionMap`（自动开启 `float._UseEmission=1`、`_EMISSION` 关键字与非零 `_EmissionColor`，忽略纯黑原版占位图）、`HighLightMap` 优先于 `LightMap`、仅在非透明像素（`alpha > 16`）统计 sRGB 亮度及官方哈希槽位优先保护（修复稀疏/镂空 UV 漫反射被误判为自发光或被 `_ParallaxTex` 覆盖）、`$slot_active == 1` 等运行时守卫及按开关切换的官方哈希贴图替换（`conditional_texture_overrides`）。
  - **INI 大小写无关、`condition = 0` 占位键抑制、OEM 标点热键与导出健康度计数**：非 `$` 键名统一大小写折叠（识别 `Key = 9` 等）、抑制 `condition = 0` 的 GUI 占位 `[Key*]` 抢占实体键 `1`/`2`、补齐 `-`/`=`/`.`/`` ` ``/`/` 等 Win32 OEM 热键映射、跳过无入口孤立 `CommandList_Draw_ComponentN` 与识别 `_LOD1` 组件别名、`exported_bone_sources.py` 忽略 `__ctex_*` 透传克隆，并修复 `summarize_export_health()` 统计 Format 3 `meshes/*.effres` 与 `[ParameterEfmiShape_*]` 滑条计数。

## [1.0.11] - 2026-12-01

### 修复
- **发行版转换再次在 bone_slots 阶段缺模块**：v1.0.10 新增的 `studio.pipeline.efmi.boss_palettes` 只被松散 pipeline 脚本引用，PyInstaller 未收进冻结包，而部分 `studio.pipeline*` 包又会优先由冻结包接管，导致发行版报 `No module named 'studio.pipeline.efmi.boss_palettes'`；冻结进程现在让磁盘上的完整 `studio/` 源码树在嵌套包解析中优先于冻结包中的部分模块。

## [1.0.10] - 2026-12-01

### 新增
- **体型/形态滑条端到端打通**：EFMI 形态变量导出为 Format 3 `[Control*]` 控件声明与各 Part 的 `shape.<通道>` 绑定（EFF 运行时原生格式）；compute pass 产出的索引化稀疏 shape 增量按频率图解包为 dense 形变，多帧插值通道经 `[Parameter*]`/`[Binding*]` 程序绑定挂接；3D 查看器滑条按部件实时驱动 morph（切换为相对形变模式）——庄方宜样本 8 组形变缓冲汇为 7 个滑条。
- **计算着色器换色/肤色烘焙**：可识别的 compute 叠层（身体 UV 叠层、投影贴花、染色）在 Blender 启动前按面板取值组合预烘焙漫反射 DDS（叠层 alpha×透明度混合线性 RGB、保留底图 alpha）；庄方宜已验证 4 种肤色 × 6 种服装组合。
- **纯贴图替换 Mod 转换**：`TextureOverride`（含 `this = ref Resource*` 与单层 `$object_detected` 守卫）的贴图哈希按 CRC32C 匹配官方 BC7/BC5 纹理并反查使用它的材质槽，仅换贴图的部件连同原版网格一并导出，逐绘制绑定优先于全局静态替换；伊冯样本 10 个纹理目标命中 9 个，脸部漫反射/高光与虹膜漫反射正确绑定 `_BaseMap`/`_HighlightMap`。
- **新转换目标**：庄方宜大招形态（`zhuangfangyi_ult` 战斗 prefab）与祀首领形态（`si_boss`，首个敌人目标）——支持 SiBoss mapped-bone compute pass：匹配敌人 LOD0 索引流、应用完整映射表与作者缩放、每顶点烘焙 4 条归一化原生骨骼影响；游戏内切换器角色表同步收录。
- **拖放进度与失败反馈**：桌面端全局拖入显示进度卡片（解压/暂存阶段标签、逐文件计数与字节进度条）；无法识别的拖入项在失败提示中逐项列出名称与本地化原因；显式拖入 `DISABLED` 禁用目录里的 Mod 不再被过滤，可直接转换/入库。
- **更多 EFMI Mod 可识别**：单 INI 的 rabbitfx 类 Mod（如 SERENAGILBERTA）经两段式回退评分正确分类为 EFMI；目录名含跳过词但主 INI 评分达标的 Mod（如 GUI_Animation 类）不再被扫描漏过。

### 修复
- **EFMI 面板开关解析重写**：支持整数加一上限回绕循环、`if/elif/else` 逐态闭环、复位标志+双选择器的笛卡尔积交集、同命令后段显隐覆盖与无可见部件的有效空态；开关排序、热键分配与值域计算在工作台检视和 Blender 导出间统一，`!=` 补集在完整值域内求解，逐状态可见部件集合按名称精确计算。
- **内部变量不再泄漏为开关**：`$pass`、`$lod_level`、`vs` 等渲染状态变量与仅作组件分发作用域的变量（如 `$texture_scope`）不再生成用户开关；开关变量比较忽略大小写但沿用源 INI 拼写，避免同一变量形成重复开关。
- **面板材质 setter 全链路追踪**：覆盖直接采样命令（`CommandListSetTextures*`、`CommandListSkinSlots/ClothSlots` 的同段采样即清零）、自包含采样器（`CommandListBind_*` 内联多色选择且在辅助命令间保持生效）、跨命名空间别名 `Resource\<ns>\CurrentD/L/N` 与 `Choose*` 选择辅助、`component_id` 分发的静态贴图与多色变体回收；动态编号 `[TextureOverride<N>]` 同一组件多个 LOD 入口时保留高模指纹，避免 LOD1 覆盖 LOD0。
- **法线/切线无损保留**：bit 30 打包标志 VB0 解码八面体法线与切线手性（Gram-Schmidt 正交归一化，平行退化切线清零交由上游按 UV0 重算），按上游同布局记录的 `eiem_normal_baseline_crc` 使 EFF_Blender 命中 `preserve_normals=True`，避免角点法线重编码与细长三角缩放触发 `tangent_error` 精度超限——庄方宜 Component 4 修复前 8275 个角点零切线的问题消除。
- **嵌套/委托 draw 追踪**：仅声明 hash + `match_index_count` 的手写 `TextureOverride` 跟踪到多级 CommandList 末端绘制实际的 IB/VB 绑定；if/else 两侧索引数量、起始索引与基础顶点完全一致的实例化绘制去重为一份网格（几何范围不同则保留分支）；KatFXMatcap 的 `Clear/Set` 材质命令可定义在独立命令列表并在调用后对连续绘制生效。
- **EFMITTL alpha 烘焙免 Pillow**：在 Blender 内嵌 Python（无 PIL）环境下直读未压缩 RGBA8 DDS，或经 `texconv.exe` 按源 DXGI sRGB 标记无损解码、再以 NumPy 双线性缩放合成遮罩，`saturate(mask×opacity)` 写入直通 Alpha 并保持源 sRGB/线性标记。
- **直通与条件跳过部件不再被误删**：纯 `$object_detected = 1` 探测入口与 `RabbitFX` 纯贴图直通入口（不含 `handling = skip` / 几何替换）正确保留原版网格并自动应用直通贴图（修复 Gilberta 黑脸、LastRite 缺脸缺发）；Raw CrossIB 中写在条件分支内的 `handling = skip`（如 `if $gui03_ears == 0` / `if $swapkey3 == 0`）自动为补集开关态补齐原版网格副本（含 `else` 分支贴图），并穿透解析 `[CommandList*Init*]` 中性默认资源别名（如 `ResourceColorAtlasActive`/`ResourceColorCapeActive`），修复洛茜死库水光头、缺贴图与默认残留披风问题。
- **3D 查看器替换技能/特效部件继承默认隐藏态**：Mod 通过 `[Replace*]` 替换 `_skill_`、`vfx`、`toppotential`、`s_wpn_` 等官方默认隐藏目标时，查看器同步继承 `defaultVisible = false`（并在开关表达式求值中尊重默认隐藏态），修复梨诺 Mod 在查看器站姿中重叠显示战斗技能机甲靴的问题（不影响游戏内技能触发）。

### 变更
- **3D 查看器模组包选择器统一为目录式界面**：初始界面与查看器内（dock「模型」按钮/左上角包名）使用同一套目录布局——官方/模组分区、角色侧栏筛选、预览卡片网格（名称/角色/体积）、排序与底部分页，取代原底部托盘式横向滚动选择器；查看器内以全屏模态打开，点击背板空白或 Escape 关闭。
- **Mod 库卡片重构**：封面卡片改为 4:3 比例按宽度自适应列数（ResizeObserver 驱动虚拟化）；缩略图升级为 720px Lanczos HiDPI 版本——高分屏更清晰且滚动解码更快；封面点击可打开全尺寸原图灯箱，新增角色侧栏收纳开关、行内搜索清除与筛选重置。
- **开关默认热键扩容**：源热键缺失或冲突时的回退序列从裸 F4–F24 扩为修饰键组合优先（CTRL+SHIFT/CTRL+ALT/SHIFT+ALT + 数字/字母、CTRL/SHIFT+F 键），裸 F 键殿后；F9–F12、Insert、Home、End、Esc、PrintScreen、Alt+F4 列为系统保留键不再自动分配，热键耗尽时明确报错而非重复占用 F4。
- **开关标签自动清理**：`ui_show_`/`zfgui_show_`/`draw_component*`/`swapvar_` 等机器前缀自动剥离，标签按 58 UTF-8 字节截断并去重；工作台检视面板同时显示清理后标签与原始变量名。

## [1.0.9] - 2026-12-01

### 新增
- **查看器支持 DDS 压缩贴图**：BC1–BC7 压缩格式直接解码渲染，模组包里带 .dds 贴图的材质不再丢图。
- **查看器分阶段加载提示**：加载模组包时按"读取信息 / 解码网格 / 加载贴图材质"三个阶段显示实时进度，替代单一转圈。
- **NPC/资产导出进程化**：官方资产导出改由 pythonnet 进程内执行，不再中转 PowerShell 脚本桥，导出更快且报错可见。

### 修复
- **已入库的禁用模组包可在查看器打开**：模组库存档包（`mod.ini.off`）此前无法加载；部件现在携带源资产标识，角色包可正确挂接随从/武器骨骼。
- **查看器骨骼修复**：重建 skeleton rest world 矩阵、装饰物按 hide 窗口门控、道具材质装配修正。
- **EFMI 大 INI 检测漏判**：模组扫描不再截断 16 KiB——超大 mod.ini 的 mod 此前会被判成非 EFMI 而跳过。
- **资产索引扫描**：prefab 目录前缀单次正则匹配+去重，索引扫描更快且不重复。

### 移除
- 旧版 PySide 桌面 GUI（`studio/gui`）及其打包管线——界面已完全由 Tauri 桌面端承载；nightly 构建同步切换到 Tauri 打包脚本。

## [1.0.8] - 2026-11-30

### 修复
- **发行版转换必崩**：修复冻结后端内所有转换 job 在 bone_slots 阶段报 `No module named 'studio.pipeline'`——PyInstaller 冻结的 `studio` 包 `__path__` 不含磁盘上的 `pipeline/` 子模块，进程内脚本无法解析；现自动把安装目录的 `studio/` 追加进包的搜索路径。
- **导出日志带元信息**：`logs.export` 生成的会话日志文件头部现在包含版本号、导出时间戳、平台、Python 版本、后端形态与数据根目录，方便定位问题报告对应的环境。

## [1.0.7] - 2026-11-30

### 新增
- **模组站微端**：模组详情页改为桌面端分栏布局——毛玻璃 Hero + 图集切换，右侧常驻作者卡片与文件下载面板；概览/文件/更新日志/评论区四个标签页，评论支持楼中楼回复（自动加载，含"作者"标记与置顶标识），正文与评论富文本经本地清洗器渲染；模组卡片点击直接跳转详情路由。
- **下载管理器**：模组站下载改为后台异步任务——TitleBar 下载中心实时显示进度，支持取消、失败重试与完成后自动分类入库（EFF 直接入模组库、EFMI 进转换暂存），下载记录跨重启持久化。
- **7z 解压**：`.7z` 模组包（GameBanana 主流格式）内置 py7zr 直接解压，不再要求用户系统安装 7-Zip；`.rar` 保留外部 7-Zip 兜底；全格式沿用路径穿越防护。
- 界面右上角新增语言切换按钮。

### 修复
- **依赖探测速度**：Blender 验证结果持久化到磁盘缓存，跨后端重启免重复验证——首页冷启动"环境摘要一直加载"问题修复；进程内重复探测零开销；瞬时超时结果永不入缓存。
- **"就绪变未就绪"抖动**：并发探测不再同时拉起多个 blender/python 进程风暴，Release 版不再闪控制台窗口；验证失败时依赖卡片直接显示具体原因（超时/版本不符/缺文件）。
- **缺源角色转换必崩**：修复 `name 'DATA' is not defined`——需要 AnimeStudio 现场生成官方 EFF 源的 mod（如诀/lizhiyan）此前 100% 崩溃。
- 旧版 PySide 界面构造开关控件时，对设置文件中的非布尔值（如 `'off'` 字符串）做类型归一，避免崩溃。
- 品牌栏去重：顶部栏/侧栏/首页三处重复的产品名+图标精简为统一布局。

## [1.0.6] - 2026-11-30

### 修复
- 修复 v1.0.5 依赖探测性能回退：Blender 内嵌 Python 完整性烟测改为直接运行 `5.2/python/bin/python.exe`，不再每次启动完整 Blender 后台运行时；首页、工作台、队列页与依赖页切换时的后端探测延迟由数秒降至亚秒级，同时保留 `unicodedata.pyd` 等关键支持文件校验。

## [1.0.5] - 2026-11-30

### 修复
- 修复便携版 Blender 半解压/半拷贝后被误判为可用，进而在转换阶段因缺少 `unicodedata` 等内嵌 Python 组件而失败的问题：依赖探测现在会校验 Blender 5.2 关键支持文件并执行内嵌 Python 烟测，不完整的安装会被视为缺失并重新安装。
- 修复依赖安装中断可能留下残缺 Blender 目录的问题：解包后的依赖现在先放置于同级 staging 目录，再通过同卷 rename 原子切换正式目录，失败时尽量恢复原安装。
- 恢复 Tauri 桌面端日志页的「导出日志」与「导出诊断包」能力：日志导出使用当前会话完整未过滤日志；诊断包包含控制台日志、环境摘要、最近转换日志、审查报告、游戏侧 EFF 日志与缺失数据源说明，并恢复原生保存文件选择器。

## [1.0.4] - 2026-11-29

### 新增
- 桌面端默认跟随系统语言（`system`）：前端基于 `navigator.language` 自动解析默认界面语言，偏好设置下拉框新增「跟随系统」选项，标题栏新增中/英快捷切换按钮，并在启动与切换时通过 `app.setLanguage` 实时同步 Python 后端语言。
- 恢复工作台与批量队列的完整交互：支持指定 EFMI 模组目录/压缩包与自定义输出路径，支持全局 Tauri 原生拖放导入（单个 EFMI 模组进入工作台、多个加入队列、EFF 安装包直达 3D 查看器）。

### 变更
- 桌面端界面全面打磨：所有页面改为铺满视口与独立滚动区域；重构 Mod 库卡片/列表双视图与 GameBanana 模组站（固定工具栏与可折叠分类/干员侧栏）；全站原生下拉框统一替换为 Fluent v9 风格 `StudioSelect` 组件；移除侧栏左下角冗余主题切换入口。
- Mod 库激活/停用响应大幅提速：后端改用 `os.scandir`、元数据缓存与目标目录互斥锁，前端配合乐观状态更新，减少大库下的启停卡顿。

### 修复
- 修复 3D 查看器伴生实体（companion）骨架与动画回放错位：独立化伴生实体骨架以避免细节点骨骼重名抢占绑定，应用 `mirror-X` 网格/逆绑定转换并补全省略的静止轨道。
- 修复桌面端启动时因等待后端配置导致暗色主题向亮色主题闪屏的问题（在首帧渲染前同步读取本地主题偏好）。
- 修复队列页与 Mod 库列表状态列 i18n 键误用（`deps.status` 返回对象导致文本显示异常）。
- 修复后端 `app.setLanguage` 切回 `system` 时因残留 `EFMI2EFF_LANG` 环境变量导致无法重新解析系统语言的问题。

## [1.0.3] - 2026-11-29

### 新增
- 依赖路径可自定义：Blender（已有）、AnimeStudio、EFF_Blender 插件卡片均支持「浏览…/自定义路径」，设置项 `animestudio_path`/`eff_addon_path`/`blender_path` 贯穿探测、安装动作与转换命令；`EFMI2EFF_DEPS_DIR`/`dependencies_dir` 可整体重定向依赖目录。依赖卡片按游戏环境→转换工具链重排，按钮排布统一。
- 官方解包 source 与转换产物的全链路版本追踪：
  - AnimeStudio 导出的每个 `.eff` source 包写入 `.eff-source-info.json`（导出工具版本/时间/prefab），`inputs/eff-character-sources/.sources-manifest.json` 汇总批次状态；`scripts/batch/export_characters.py` 默认只重建缺失或版本过期的包（`--force` 强制全量），并覆盖羊驼等伴生实体。
  - 转换时自动检测 source 版本：落后于当前要求的最低版本时 CLI 交互式询问、GUI/非交互模式自动重新导出，保证 source 与当前工具链数据格式一致。
  - 转换产物写入 `.eff-studio-export.json`（Studio 版本/导出格式版本/source 版本/工具链版本）；Mod 库扫描自动评估每个包，桌面端 Mod 库以「需重建/建议重建」徽标提示关键更新后未重建的包。注：v1.9.9 的面部 morphMapping 由独立的 `--export-eff-animations` 命令导出为 `.eanim`（动画制作链路），不属于 prefab source 包。
  - 依赖探测新增 `eff_sources` 条目汇总 source 新鲜度；Blender 官方 `.blend` 缓存在 source 重建后自动清理过期副本。

### 变更
- 上游适配：EFF runtime/Shared Native Tools v2.0.20、AnimeStudio v1.9.9、EFF_Blender continuous v0.50.39（revision 91eddf29）；EFF_Blender 更新链路改用上游 continuous feed（按 revision 比较，不再被滞后的 formal release 误导）。
- 兼容 EFF_Blender v0.50.39 的 `export_skin_binding(independent=...)` 新签名，新旧版本均可运行。

### 修复
- 3D 查看器 EFFSKEL 解析重写为 AnimeStudio 权威布局（magic/version/coordinate/节点表），修正坐标转换（rest skeleton 已是 Y-up，仅需 mirror-X，误差从米级降至约 0.05mm），并合并包内全部 `[Skeleton*]` section 而非只取第一个。

### 新增
- Studio Tauri 桌面端（`apps/studio-desktop/`）完整界面对齐与功能补齐：无边框自定义标题栏（侧栏收起与窗口控制）、Rust 原生 DDS 解码（`src-tauri/src/dds.rs`）与本地工具命令（`native.rs`）、首页/工作台/批量队列/Mod 库（含一键跳转查看器）/依赖管理/日志页全量对齐，以及 GameBanana 模组站自适应布局、角色/分类筛选与成人内容（NSFW）开关。
- 3D 模型查看器深度对齐 `studio.warfarin.wiki` 与官方解包 `.eff` 资产：
  - 支持在模型选择器中直接浏览并加载官方解包 `.eff` 角色包（raw `EFFMESH\0`、明文 `format=EFFMAT`、LOD0 合成与直读 PNG 贴图），重构部件开关/热键/`state.ini` 保存与悬浮工具栏 HUD。
  - 渲染管线补齐 `1024×32` 3D `_ShadowLutTex`、ACES 色调映射（默认曝光 `1.08`）与饱和度提升、头发双带各向异性高光（`_LineMap` + `_SpecRampMap`）、虹膜 `_MatcapTex`/散射与透发眼部叠加、`_UseGrayAsAlpha=1` 正片叠底阴影层、`_Cull` 裁剪与严格 `_UseEmission` 门控（修复白色 `_EmissionMap` 导致面部过曝）。
  - 接入默认/精选/全部动画（`menu.json` / `clips.json`，自动播放默认总览待机 `ui_overview_loop_01` 并展示体积）与基于逐骨 Rest Adapter（`glbRestWorld^-1 * effRestWorld`）的精确世界空间烘焙重定向（修复旧 `rotY(-90°)` 侧身偏差）。
  - 接入骨骼驱动面部表情系统（`viewer.faceRig` / `face.json` / `FaceExpressionRig`）：精选与全部表情切换、0.18s 平滑过渡、跟随动画自带表情轨、自动眨眼与无逆绑定父节点（`face_Head` / `eyeRtJoint` / `eyeLfJoint`）变换补偿。
- EFMI Mod 的 GIMI 风格 shape key（体型滑条）端到端转换：解析 `AdvShapeKey`/`position_shape_linear` 顶点对插值（KatTheDev/KatModular 框架），dense delta 经 Blender shape keys 由上游导出为 EFF ShapeControl 通道。
- EFF Mod Switcher 面板新增体型滑条：激活 Mod 的抽屉内渲染 `[ShapeControl*]` 连续滑条（点击/拖动即时生效），无需打开 EFF F10 面板；值域/默认值取自 mod.ini 明文声明与 state.ini。
- 贴图分类器升级为三层体系：官方后缀权威映射（`_RD/_RS/_HN/_hl_M` 等复合后缀优先）+ XXMI 语义名 + 线性容器内像素投票仲裁（法线圆盘/灰度/DiffRamp 形状检测，纯哈希文件名贴图不再一律误判 LightMap）。
- EFMI pose（t112 双四元数帧缓冲）与原生稀疏 shape key 增量的解析层实现（测试集暂无真实样本，待样本接入导出链路）。
- 新增 `scripts/research/validate_texture_classifier.py`：以解包 `.mat` 槽位为 ground truth 验证贴图分类（基线 92.7%）。

### 修复
- 修复 KatTheDev/EFMIv1 框架 Mod 解析几乎全空的问题：跨 namespace `run = CommandList\<ns>\<name>` 引用归一化、入口点发现覆盖全部次级 INI、`*_Morphed` 无文件名 RW 缓冲回退组件基础 VB0——以 Fangyi 为例可解析 draw 数从 1 提升至 45，惠及所有该框架 Mod。
- Studio GUI/CLI、Blender 材质预览插件与 EFF Mod Switcher 增加 `zh-CN` / `en-US` 双语 catalog；CLI 支持 `--lang` / `EFMI2EFF_LANG` 单次覆盖，Switcher 支持 `language=auto|zh-CN|en-US` 与宿主 `AP_SetLanguage()`。
- `config/characters.json` 升级为 v3，统一维护角色的中英文显示名，并同步生成游戏内切换器角色表。

### 变更
- 移除已完成的阶段性规划文档（`docs/nahida-parity-plan.md`、`docs/restructure-i18n-plan.md`、`docs/studio-tauri-rewrite-plan.md`）。
- EFF Mod Switcher 的部件切换与体型滑条全面迁移至 EFF v2.0.19 官方控制 API（`EFF_InvokeModBinding` / `EFF_SetModControlValue`，随上游统一动画运行时发布）：移除全部 MinHook 逆向注入与虚拟按键脉冲机制（`eff_control_hook.h` 删除，运行时包捕获/ABI 布局假设/游戏线程注入泵一并废除），热键屏蔽功能保留。**部件切换与滑条功能需要 EFF v2.0.19 或更新版本**。
- 根 `README.md` 改为英文默认版并附主要界面截图，中文版迁移到 `README.zh-CN.md` 且双向互链；`AGENTS.md` 翻译为英文；发行包同时附带中英文 README。
- 产品运行时代码重组到 `studio/`，研发/批量/审计/历史脚本迁移到 `scripts/`；`tools/` 仅保留三个过渡期兼容入口。
- 拆分 GUI、EFMI parser、依赖管理、Mod 库、Blender export、Switcher core 与 overlay 的长文件实现，保持入口兼容并补充行为基线。
- Release 包包含运行时 `studio/`、`locales/` 与 `blender_addons/`；`eff_preview_materials_addon.zip` 改为打包时从源码现场生成，不再跟踪二进制副本。

### 修复
- 修复依赖安装/更新 mixin 拆分后缺少 `emit_progress` 导入，实际安装流程可能触发 `NameError` 的问题。

## [1.0.2] - 2026-11-28

### 新增
- 新增集中式版本更新日志，正式 Release 发布页复用对应版本章节。
- 更新提醒对话框以 Markdown 形式展示发布说明；版本变更后的首次启动会显示本地更新日志。
- 发行包附带 `CHANGELOG.md`，CI 会校验当前版本必须存在对应更新日志章节。

### 修复
- 临时修复 KeySwitch 串键：EFF 运行时通过 MinHook 拦截包实例更新提交，合成按键脉冲期间仅放行目标包与目标绑定，抑制其他包相同按键的误触发；包实例 ID 按安装路径 SHA256 计算。

### 变更
- 统一任务日志的 warning/error 识别逻辑，减少日志导出与问题过滤中的误判。

## [1.0.1] - 2026-11-27

### 新增
- 首页新手引导与多模块版本雷达：自动检测 Studio、EFF 运行时、F9 切换器、EFF_Blender 与 AnimeStudio 更新。
- 自动定位国服/国际服 Endfield 游戏目录，支持 `Player.log`、Windows 注册表与 Epic manifest 探测。
- AnimeStudio 与 EFF_Blender 支持应用内一键更新，安装后自动刷新版本雷达。
- Mod 库、工作台与 CLI 新增可选 DDS 显存纹理优化档位。
- 支持直接拖入 EFMI 文件夹或压缩包，按依赖状态自动转换或引导补全环境。
- 全新 Studio UI、应用图标、5 档纹理优化、`.eff_managed` 纳管标记与 EFMI ALPHA-14 CrossIB 支持。
- 日志页新增完整日志导出、诊断 ZIP 打包与 warning 过滤。

### 修复
- 从已安装的 EFF_Blender 插件解析 `eiem_format`，避免依赖源码目录布局。
- CI 检出子模块，修复正式发布流水线缺少上游参考源码的问题。

### 其他
- 添加 GNU AGPL-3.0 许可证。

## [1.0.0] - 2026-11-27

### 新增
- Endfield EFF Studio 首个正式版本，提供图形界面与命令行两种 EFMI/XXMI → EFF 转换入口。
- 完整转换管线：官方源生成、槽位映射、网格重建、骨骼挂接、物理继承、Format 3 导出与安装。
- 支持 EFMI/XXMI 按键开关、颜色变体、辅助 INI、状态化绘制命令、裸 XXMI Mod 与 LOD 发布。
- 新增游戏内 EFF Mod Switcher 插件，支持 F9 角色切换、热重载与 Mod 启停管理。
- 新增 Mod 库管理、同角色冲突检测、预览图、内联 KeySwitch 控制与按键绑定编辑器。
- 新增 Blender/AnimeStudio/EFF 相关依赖自动解析、下载与安装流程。
- 新增 CI 检查、正式发布与 Nightly 构建流水线。

### 修复
- 修复新版 XXMI 简写格式声明导致 index buffer 宽度误读的问题。
- 修复刚性 blend 丢失与 CPU-posed 部件误隐藏问题。
- 修复 shape-keyed Mod 池化位置缓冲解析问题。
