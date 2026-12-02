# 更新日志

本项目遵循 [Semantic Versioning](https://semver.org/lang/zh-CN/)；正式 GitHub Release 的发布说明从本文件对应版本章节提取。

## [Unreleased]

- **`[Present]` 派生变量被当成独立开关导致部件堆叠/缺块**：Gilberta 的 `$swapvar_shoubi`/`$swapvar_shouwan`/`$gilberta_gloves` 由 `$arm_style`/`$gb_cuff_style_v1` 推导，但 draw 条件只引用派生名，转换器无法把状态映射回真实按键，于是 19 个手套/护腕变体全部 `visible=1`（同时显示、互相遮挡）。现在 `studio/pipeline/efmi/derived_vars.py` 解析 `[Present]` 的单控制器 if/elif/else 映射与布尔别名，把 draw/pass-through 条件重写回控制器变量；导出后会生成 `arm_style`/`gb_cuff_style_v1` 两个 KeySwitch，并只让对应变体可见（Gilberta 重转：13→15 switches、36→16 个 `visible=1`、268→266 parts，`switches_unmapped=[]`）。回归：`tests/test_derived_vars.py`。

- **自定义头发 `_HairBrowMask` 阈值导致刘海/后脑勺二选一**：新导出的头发材质同时绑定 `_HairBrowMask` 与 `_LineMap`，官方默认阈值 `_HairBrowMaskThreshold=0.34` 会保留后脑勺覆盖却裁掉自定义前刘海；去掉 mask 则刘海正确但后脑勺缺片。导出后现在会自动保留 `_HairBrowMask`、删除 `_LineMap`，并把阈值改为 `0.0`（`repair_hair_materials()`，`tests/test_texture_variants.py` 回归）。两版 hair mesh 的三角面与蒙皮权重实际完全一致，问题不在顶点焊接。

- **变体材质克隆未自动修复**：`repair_material_clone_files()` 之前只有手动调用；现在导出结束会自动执行，确保每个克隆 Material 段都有内嵌 id 匹配的独立 `.effres`，避免 `author Material edit metadata differs from mod.ini` 导致整包回退原版。修复函数现在也识别 `mod.ini.off`，可直接修复 `mod_library` 里的禁用包（Florite 的 111 个 Material 曾出现 80 个克隆 id 不匹配、25 个共享文件）；从库中启用旧包时也会先自动修复（`repair_package_materials()`）。

- **贴图变体 section 缺少逻辑来源被 EFF 整包跳过**：纯贴图选择器生成的 `[Texture…]` 只有 `dds=`，而 EFF 清单要求每个 `dds=` 贴图带 `source.path`+`source.asset` 逻辑模板，否则报 `DDS Texture requires a logical source template` 并跳过整个 Mod（Ember 游戏内不注入）。现在从官方包对应 `[Texture…]` 读取来源路径/资产名与采样参数写入变体贴图 section，并补测试断言。

- **`texopt` CLI 汇总 KeyError**：`efmi2eff-cli texopt` 在优化完成后打印结果时访问不存在的 `skipped` 字段而崩溃（纹理其实已经处理完）。改为 `.get()` 兜底。

- **变体 Part/材质重名导致整包注入失败**：纯贴图选择器生成的克隆名此前按固定长度截断，多个长 Part 名截断后可能重名（Ember 有 16 组重复 `[Part…]`），EFF 直接以 `invalid/duplicate section` 跳过整个 Mod——工具内预览正常、游戏内完全不注入。现在克隆名按 60 字符截断并自动追加 `__2` 等后缀去重，并补了长名回归测试。

- **查看器保存的 `state.ini` 格式错误**：`viewer.saveState` 写出的是裸 `$var=value`，缺少 EFF 运行时的 `[Values]` 段；EFF 加载时报 `CONTROL-STATE-GAP … invalid state section/assignment usingDefaults=1`，开关状态不会恢复。现在写 `; EFF runtime preferences` 头 + `[Values]`，已安装的 JK/Ardelia 状态文件也已就地修复。

- **纯贴图切换开关（`this = ResourceX` 选择器）**：Ember/Nude 这类 Mod 用 `[TextureOverride_<hash>]` + `if $acc == N / this = Resource_*` 按开关整体换贴图，开关既不门控 draw 也不在 `CommandListProcessToggles` 里，转换后 `$acc/$nails/$face/$hair` 四个 KeySwitch 直接消失，只能看到一张贴图。现在 `texture_hash.resolve_texture_sections()` 会解析这类选择器并在导出后按值克隆材质与 Part、用 `[KeySwitch]` 门控（默认值留在原 Part，其余值生成 `__<变量><值>` 变体并登记到同一 `[Replace]`），默认值也使用对应的贴图分支而不是固定第一张。

- **`this = null` 形式的 IBSkip**：NeonQos 等新 Mod 用 `TextureOverride_IB_<hash>` + `this = null`（而不是 `handling = skip`）隐藏官方网格——例如陈的官方尾巴 `S_actor_chen_cloth_02`。此前只认 `handling = skip`，官方尾巴一直残留，`$swapkey7` 关掉 Mod 尾巴后仍有一撮毛。现在两种写法都识别，重新转换会生成 `[ReplaceS_actor_chen_cloth_02_lod0] handling=skip`（含 LOD1–3）。

- **Blend 步长 32 的蒙皮解码**：较新的 EFMI 导出（如 ChenQianyu/NeonQos）把 `vb2` 写成「4 个 float32 权重 + 4 个 u32 局部骨骼索引」，`decode_blend` 抛 `unsupported Blend stride 32` 后整个 component 被跳过——NeonQos 的裙子（`Replace S_actor_chen_cloth_03`）因此完全没有导出，游戏里残留的官方裙子看起来位置偏下。现已支持该布局（`float32x4+u32index4`）并补回归测试。

## [1.0.11-LinuxV1] - 2026-12-01

合并上游 **v1.0.10 / v1.0.11** 的 Linux 移植版：桌面端（Tauri + WebKitGTK）与转换 CLI 仍可在 Linux 运行，Blender / AnimeStudio / `texconv.exe` 通过 Wine 调用。

### 新增（随上游 v1.0.10 / v1.0.11）
- **体型/形态滑条**：EFMI 形态变量导出为 Format 3 `[Control*]` 控件声明与 Part 的 `shape.<通道>` 绑定，compute pass 的稀疏 shape 增量按频率图解包为 dense 形变，多帧通道经 `[Parameter*]`/`[Binding*]` 程序绑定；查看器滑条按部件实时驱动 morph。
- **compute 换色/肤色预烘焙**：身体 UV 叠层、投影贴花、染色等 compute 叠层在 Blender 启动前按面板取值组合预烘焙漫反射 DDS。
- **纯贴图替换 Mod**：`TextureOverride`（`this = ref Resource*` / 单层 `$object_detected` 守卫）按 CRC32C 匹配官方 BC7/BC5 纹理并反查材质槽，只换贴图的部件连同原版网格导出。
- **新转换目标**：庄方宜大招形态（`zhuangfangyi_ult`）与祀首领形态（`si_boss`，首个敌人目标，支持 mapped-bone compute pass）。
- **EFMI 面板开关解析重写**：整数加一上限回绕、`if/elif/else` 逐态闭环、复位标志 + 双选择器笛卡尔积、同段显隐覆盖与有效空态；`$pass`/`$lod_level`/`vs` 等内部变量不再泄漏为用户开关；面板材质 setter 全链路追踪（直接采样、自包含采样器、命名空间贴图别名、清空/组件 id 分发）。
- **几何与贴图细节**：法线/切线无损保留（bit 30 八面体打包 + baseline CRC）、嵌套/委托 draw 追踪、EFMITTL alpha 烘焙免 Pillow、直通与条件跳过部件保留原版网格。
- **查看器与桌面端**：目录式模组包选择器、HiDPI 缩略图与 Mod 库卡片重构、全局拖放进度卡片与失败原因、更多 EFMI Mod 识别。
- **上游 v1.0.11**：冻结发行版优先加载磁盘 `studio/` 源码树，修复 `No module named 'studio.pipeline.efmi.boss_palettes'`。

### 修复（Linux 移植保留）
- 此前 Linux 分支的转换修复全部保留并继续通过回归测试：RabbitFX 命名槽贴图、`VK_*` 键位翻译、颜色默认/替代分支、透传 `handling=skip`、复合条件 DNF 解析、CrossIB 提供方骨骼调色板、多值派发别名、draw 条件拼接优先级。
- 条件解析适配上游新增的 3 元组开关别名（`[变量, 可见值, 值域]`）、`joint`/`draw_type`/`shader_pass` 守卫与面板循环域；DNF 入口改为 `switch_condition_alternatives()`，同时保留上游 `simple_swapkey_condition()` / `draw_switch_conditions()` 接口供工作台与查看器复用。
- RabbitFX / EFMITTL 命名槽统一走 `_record_texture()`，同时写入组件级与逐 draw 贴图引用（上游新增的同名分支与本修复合并）。
- 合并冲突处理：`bone_slots` 同时输出 Linux 分支的 `pass_through_conditions`/`switch_variables` 与上游的 `texture_only_passthrough`/`vanilla_fallback_conditions`；`parser` 同时执行 shader 变体去重与面板循环域补全；`switches` 采用上游 `effkeys`/`switch_states` 实现。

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

## [1.0.9-LinuxV1] - 2026-12-01

首个 Linux 移植发布：便携目录 + `.zip`，桌面端与 CLI 均可在 Linux 运行，转换工具链通过 Wine 调用。相比上游 v1.0.9 的完整变更见下。

### 变更
- **合并 upstream v1.0.9**：引入查看器 DDS 贴图/分阶段加载、pythonnet 进程内资产导出、NPC/设施导出与骨骼修复。Linux 侧保留 Wine 边界：`viewer_index` 在 Windows 使用 pythonnet 进程内导出，非 Windows 仍走 Wine 的 AnimeStudio CLI；`viewer_facilities`/`viewer_npcs` 在非 Windows 给出明确「需要 Windows」提示；前端 vitest 仅收集 `src/**/*.test.ts`（上游 `e2e/pathshape.check.test.ts` 依赖本机绝对路径）。

### 新增
- **Linux 导出流程**：EFMI→EFF 转换不再要求 Windows 宿主——CLI 编排、`bone_slots` 与非 Blender 阶段在 Linux 原生运行，Blender 5.2 Windows 便携版、AnimeStudio 与 `texconv.exe` 通过 Wine 执行。新增 `studio/platform_compat.py` 统一宿主/Wine 边界（PE 探测、按前缀解析盘符与 `Z:\` 路径互转、JSON job 文件的路径转换、子进程环境变量转换、无显示器时的 `xvfb-run` 包装）。可用 `EFMI2EFF_DEPS_DIR` 直接复用 Windows 工具链，详情见 `docs/linux.md`。

- **Linux 桌面端**：Tauri 2 桌面应用在 Linux 上可构建运行——新增 GTK3 原生文件/目录选择器（`tauri-plugin-dialog`，替换后端 PowerShell 选择器）、`xdg-open`/`FileManager1` 文件管理器定位、WebKitGTK 的 `studiofs://localhost` 协议 URL、Linux 目标三元组 sidecar 发现与 `.venv/bin/python` 开发启动；新增 `packaging/build_tauri_release.sh` 与跨平台 `studio-backend.spec`，可冻结 `studio_backend`/`efmi2eff-cli` 并打包便携目录或 `.deb`。

### 修复
- **Wine 前缀可配置（按 .NET 10 判定）**：依赖页新增「Wine 运行环境」卡片，可浏览/手填/一键改回自动探测，并显示前缀是否有效、检测到的 .NET 运行时。AnimeStudio 是 `net10.0-windows`，只认 **.NET 10 桌面运行时**，因此卡片以 `.NET 10` 为就绪条件（单独列出 `Microsoft.NETCore.App`/`Microsoft.WindowsDesktop.App` 的 10.x 版本），只有 .NET Framework 4.x / Wine Mono / .NET 6、8 会标为「缺少 .NET 10」并给出安装提示。设为 `wine_prefix`（另支持 `wine_binary`）后立即导出 `EFMI_WINE_PREFIX`/`EFMI_WINE`，后续转换与依赖安装任务直接继承，进程内 Wine 调用（依赖探测、texconv 预览）也即时生效，无需重启。
- **共享工具改为宿主侧安装**：不再依赖 Blender 里插件的单次 `urlopen` 下载——Studio 先在宿主下载 `EFF_Shared_Native_Tools_*.zip`，支持 **HTTP Range 断点续传**、失败退避重试（默认 6 次）、下载期间输出百分比、大小 + SHA256 校验，按插件布局解压并写 `tools/current.json` 收据；插件随后直接认定已安装，不会再下载。插件内下载保留为兜底。另支持离线/CI 安装：`EFMI2EFF_NATIVE_TOOLS_ARCHIVE` + `EFMI2EFF_NATIVE_TOOLS_SHA256`，或用 `EFMI2EFF_NATIVE_TOOLS_MANIFEST` 指向本地/镜像清单；`packaging/build_tauri_release.sh --seed-native-tools <zip>` 可把工具包随发布分发，启动器会自动导出这两个变量，首次安装无需联网。离线且已有可用安装时直接跳过。
- **共享工具安装可观测/可取消/可复用**：`install-shared-tools` 期间轮询插件的 staging 压缩包并输出 `[PROGRESS]` 百分比（此前 92 MB 下载全程无进度，界面像卡死）；启动下载前清理超过 1 小时的 `.eff-native-tools-*` 残留；下载 90 秒无进展时提示改用 `EFMI2EFF_DEPS_DIR`；重复点击安装会复用同一个运行中的 job（不再排队多个 Blender 撞 `install.lock`）；取消/关闭时按进程组结束 Wine/Blender 子进程（此前只杀 CLI，下载继续跑）；若其他 Studio 数据根已有可用的 nativepack，则直接复用并跳过下载（`deps.list` 显示 `reused` 与来源路径）。
- **Linux 便携目录**：新增 `Endfield-EFF-Studio.sh` 启动器（自动填充 `EFMI2EFF_DEPS_DIR`/`WINEPREFIX`）；`packaging/build_tauri_release.sh` 重建到已有目录时保留 `dependencies/`、`inputs/`、`outputs/`、`work/` 等用户数据（`--clean-data` 才清空），此前会连同已下载的工具链一起删除。
- **Linux 桌面端细节**：`viewer_index` 的官方源导出改走 Wine 桥；查看器 texconv 预览改走 Wine；XXMI/EFMI 模组目录会扫描 Wine 前缀里的 `AppData`（含 `importer_folder` 路径换算）；设施（建筑）预览在 Linux 上给出明确不支持提示而不是崩溃。
- **RabbitFX/EFMITTL 贴图丢失**：较新 EFMI/XXMI 包用 `Resource\RabbitFx\Diffuse = ref …` 这类命名槽绑定服装贴图（而非 `ps-t*`），raw XXMI 解析路径此前完全忽略它们，导致此类 mod 转换出 0 材质 0 贴图。现在命名槽与 `ps-t*` 一并采集。
- **EFMI 开关键位、颜色变体与透传部件**：`VK_UP`/`VK_DOWN`/`VK_LEFT` 等虚拟键名此前未翻译成 EFF 键名，校验失败后回退成 `SHIFT+3/4/5`；颜色切换只记录了 `$color == 0` 分支，默认分支（`ResourceDiffuse`）缺失使整组变体被跳过，既没有 KeySwitch 也少导出 `DiffuseB.dds`；`if $mask == 1` 包裹的透传原版 draw 被一律当作无条件重绘，默认本应隐藏的原版部件残留叠模。现在新增 `studio/pipeline/efmi/keymap.py` 统一键名（含 `VK_*` 别名与组合键拆分），颜色解析同时记录默认/替代分支，透传 draw 按默认值输出 `handling=skip`，并新增 `switches_unmapped` 报告字段列出 EFF 无法表达的开关（如只能切换原生 renderer 的 `$mask`）。同时 `[Constants]` 的默认值扫描会跳过 `;` 注释行，作者禁用的 `global persist`（JK 的 `; global persist $UP = 1`）不再把初始状态从 0 改成 1。
- **菜单型多值开关别名**：`$draw_a = ($var == 0) || ($var == 1) || ($var == 2)` 这类按取值分组的派发别名此前被拆成凭空发明的 `*_alt` 开关，真实按键只能切换子变体，主体部件会在多个不兼容变体间混用（Arcane/Bunny 的胸部组出现裸胸+束腰残块）。现在单变量的 `==` 值组保留在真实开关变量上并按值拆分 Part，多变量 `&&`/`!=` 组合仍走合成开关。
- **开关部件可见性（叠模/穿模）**：EFMI 条件里的 `&&` 链、多重括号和 `||` 此前只要不是单个简单比较就整条丢弃，部件于是在所有开关状态都可见——JK 的两份右脚鞋一直叠加在默认鞋上，角色运动时互相穿插。现在条件按布尔表达式解析（含括号、NOT、DNF 拆分），作者从不写入的常量变量（如 `$hb`）按默认值折叠，永远为假的分支不再导出；互斥的 `$a == 0 || $a == 2` 会拆成多个 Part 以保持每个开关状态与原版一致。同时，`if ps == <shader>` 的自定义着色器分支与普通 draw 使用同一段 IB 且其余条件相同时只保留普通分支（EFF 无 shader hash 判定），JK 因此少了 3 份重复几何的 z-fighting。默认可见性判断也改为三值逻辑：运行时变量/未声明变量视为未知，只有确定不成立时才隐藏。
- **多条件拼接的运算优先级（靴腿穿模）**：单个 draw 带多条条件时，`efmi_conditions` 此前用 `' && '.join(...)` 直接拼接，`vs == 202 || vs == 203 && $dispatch` 会被 EFF 解析成 `vs == 202 || (vs == 203 && $dispatch)`，而 `vs`（着色器判定）在 EFF 里并不存在、恒为未知，整条表达式因此对 `$dispatch` 不再有约束——鞋子的两组变体在所有开关状态下一起可见，正常走路时靴子与小腿互相穿插（Arcane/Bunny）。现在导出前用 `combine_conditions()` 给每个条件加括号并统一用 `&&` 连接，别名开关的取值要求不会再被 OR 分支吞掉。
- **CrossIB 骨骼调色板**：raw XXMI/CrossIB mod（如 Ardelia）会在其它组件的 `TextureOverride` 段里借用 IB/VB 绘制（`if vs == 202 || vs == 203`），其 Blend 权重索引属于**提供方**组件的骨骼调色板。此前按消费方的 `bone_index_offset` 处理，导致腿部/衣摆几何被绑到头部/手臂骨——Studio 预览（不做蒙皮）正常，游戏内一摆姿势就崩坏。新增 `studio/pipeline/efmi/bone_offsets.py::resolve_draw_bone_offset()`，按 VB2 资源名（`Component<N>_VB2`、`LOD0.<hash>_`、raw `Resource_<hash>_<count>_Blend`）解析提供方调色板；合并骨架 mod 不受影响。
- **跨平台路径**：data root / launcher 配置 / EFF 资源目录改用 XDG 位置（Windows 仍优先 `%APPDATA%`/`%LOCALAPPDATA%`），插件目录与 AnimStudio/Blender 探测在 Linux 下可用。
- **依赖探测**：Blender 校验改用跨平台执行器，Wine 下自动放宽超时；原生 Linux Blender 会被明确拒绝并给出原因，而不是在导出阶段崩溃。
- **测试基线**：新增根 `conftest.py` 与 `tests/__init__.py`，修复 `tests._bootstrap` 收集失败，`scripts/research` 下的 bpy 专用脚本不再被收集。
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
