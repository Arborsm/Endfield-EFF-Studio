# Studio Tauri 重构计划（Tauri 2 + React/TS + three.js）

状态：修订草案 v2（2026-11-29）。目标读者：实施者与评审者。  
关联文档：`docs/conversion-pipeline.md`、`docs/efmi-input-format.md`、
`docs/nahida-parity-plan.md`、`docs/restructure-i18n-plan.md`、
`reference/upstream/EFF-blender/docs/material-effects.md`。

> 本版是对原 v1 的核对与重排：保留“只重写 UI 壳、不重写 Python 转换管线”的核心决策，
> 修正了 EFF `.effres` 结构、材质/贴图关系、`state.ini` 归属、GameBanana 参数、
> Warfarin 动画/骨名匹配、i18n catalog 形态和数据根设计中的错误或过强假设。
> 正文是执行计划；附录只放格式与着色器移植参考资料，避免实施主线被细节淹没。

阅读路径：

- 评审决策：§1–2；
- 实施 P0 GUI 替代：§3–6、§11–12；
- 实施查看器/GameBanana：§7–10 与附录；
- 风险评审/排期取舍：§13–14。

## 1. 决策与范围

### 1.1 决策

重写 Studio 的桌面 UI 层为 **Tauri 2 + React/TypeScript + three.js**；
转换、审计、依赖解析和 Blender/AnimeStudio 编排继续由 **Python** 完成。
目标平台仍是 **Windows x64**；不为 Linux/macOS 做兼容分支或额外验收。

拆分原则：

- **Rust/Tauri**：窗口、单实例、sidecar 生命周期、自定义文件协议、安装器集成；不写业务逻辑。
- **React/TS**：全部页面、交互、three.js 查看器；不直接读写任意文件系统。
- **Python `studio/server/`**：唯一业务后端，薄 RPC 层，复用 `studio/core`、`studio/pipeline`、`studio/deps`。
- **现有 CLI/管线/C++ 插件**：行为不作为本次重写对象；只有为数据根解耦必须做的路径重构例外。

### 1.2 优先级

| 优先级 | 目标 | 说明 |
|---|---|---|
| P0 | 替代现有 PySide GUI | 六页能力、拖拽、批量转换、模组库、依赖、日志、设置、更新提示全部迁移；不能丢功能 |
| P1 | EFF 查看器 | 先静态正确渲染和部件/开关控制，再蒙皮/动画/形状键，最后卡通着色与审计叠加 |
| P2 | GameBanana 集成 | 浏览、下载、EFF/EFMI 自动分流、一键转换；不做登录/点赞 |
| P3 | 安装器/自动升级现代化 | 先保证便携包可用；NSIS 与 updater 在数据根验证后单独收口 |

### 1.3 不做的事

- 不把转换管线移植到 Rust/Go/TypeScript。
- 不修改 `plugins/eff-mod-switcher`、审计三件套、Blender 导出语义或 CLI 参数语义。
- 不把 nahida-desktop 作为运行时依赖或子模块引入；其 GPL-3.0 shader/算法如需移植，按 GPL-3.0 与本项目 AGPL-3.0 的兼容关系复制为本项目源码并保留 copyright/license 出处，格式事实则只作参照。
- 不复制 Warfarin Studio `efmi.ts` 代码；其许可未核清前只作黑盒/效果参照。
- 不做姿态编辑器、模合并、bisect、多窗口/托盘、NTE 游戏支持。

### 1.4 选型判断（简表）

| 选择 | 理由 | 主要备选为何否决 |
|---|---|---|
| Tauri 2 | 安装体小、Windows 10/11 通常已有 WebView2（缺失时安装器可引导）、externalBin/自定义协议/安装器链完整；与既有 Tauri+React 经验可复用 | Electron 体积与内存成本高；pywebview 缺少成熟 sidecar/安装体系；Wails 多一层 Go 胶水且无收益 |
| React/TS | 页面复杂度、生态、测试和招聘/维护成本最均衡；浏览器合成管线适合动画、图片网格与虚拟化 | Qt Widgets/QML 继续受 Python 绘制链或迁移成本限制 |
| three.js | EFF/EFMI 查看器需要自写 loader、蒙皮、morph、定制 shader；生态成熟 | Babylon 更重；`<model-viewer>` 不适合深度定制渲染 |
| Python 后端保留 | 转换管线、审计、Blender 编排和依赖体系已经验证；重写没有正确性收益 | Rust/Go 重写会制造双实现和格式回归风险 |

## 2. 现状核查结论

### 2.1 为什么重写 UI 壳

当前 GUI 是 PySide6 + PySide6-Fluent-Widgets。`work/perf-probe/probe_studio.py` 可复测。
2026-11-29 的原记录与本次复测（offscreen、同一工作机、数值受缓存影响）如下：

| 指标 | 原记录 | 本次复测 | 稳定结论 |
|---|---:|---:|---|
| 窗口构造 | 955 ms | 1410 ms | 冷启动慢，且大量时间耗在 Python import |
| 其中 Python import | ~576 ms | ~905 ms | qfluentwidgets 导入链路占大头 |
| 递归控件数 | 474 | 474 | 六个页面启动时全量实例化 |
| 单次切页 | 14–83 ms | 44–130 ms | 每次切页重复 Python 绘制与 SVG 光栅化 |
| 模组网格 | 同步 `QPixmap` 解码 + 全量卡片 | 同左 | 大库滚动/首屏必然卡顿 |

这些数字不应再被引用为精确基准；可复现结论是：**Qt Widgets + Python 绘制路径已经达到结构天花板**。
浏览器合成线程、原生图片解码、GPU 加速和虚拟列表是更合适的 UI 承载面。

### 2.2 现有 GUI 功能盘点（P0 必须覆盖）

当前 `studio/gui/main_window.py` 六个页面及隐藏能力：

- 主页：环境摘要、缺失依赖入口、EFMI 待转换提示、更新检查、更新日志。
- 转换工作区：EFMI mod 检查、角色识别、LOD/开关/颜色/TTL/physics/audit/纹理上限配置、单任务转换/取消。
- 队列：批量任务、开始/取消、进度。
- 模组库：`plugin/mods` + `plugin/mod_library` 扫描、激活/停用、冲突归档、压缩包/文件夹导入、删除、预览图、键位编辑、纹理优化、EFMI 目录探测与批量转换、拖拽导入。
- 全局智能拖拽：EFF 包直接入库；EFMI 目录/压缩包解压到 `work/dropped-efmi`，依赖齐全时单个自动进工作区并启动转换、多个自动进队列。
- 依赖与下载：探测、单项/全部安装、取消、自定义 Blender/游戏路径、主题/语言。
- 日志：实时输出、转换产物路径、打开目录。

另有一个重要的半成品事实：`studio/gui/pages/mod_profile.py` 的 per-mod profile 编辑器代码存在，
但当前 `main_window.py` 没把它接入导航；`open_profile_requested` 只是跳到模组库。转换时 `core/characters.py`
的 profile 加载已经生效，因此 Tauri 版应明确完成 profile 编辑，而不是把它当作“已上线 parity 功能”照抄。

计划中的 RPC 必须覆盖这些能力；尤其不要漏掉 **键位编辑**、**纹理优化**、**智能拖拽自动转换** 与 **mod profile 持久化**。

### 2.3 本版修正的关键事实

1. `state.ini` 不是导出包初始内容；它是 EFF 运行时为玩家数值生成/更新的状态文件，eff-mod-switcher 主要读取并同步显示。
2. Format 3 mesh `.effres` 的 payload 不是单纯 `MAGIC_MESH`：外层是 72 字节 `EFF_AUTHOR_FILE3` 信封，
   之后是 metadata、native mesh 字节、author editable snapshot；`MAGIC_MESH` 只位于 author snapshot 起点。
3. 外层 digest 校验的是 metadata；author snapshot 的 SHA256 在 metadata 内。前端不能“跳过头部直接 decode_mesh”。
4. Format 3 材质 `.effres` 的 author payload 是 EFFMAT 文本稀疏覆盖（通常还内嵌完整 `EFF_MATERIAL_IMPORT` 基线），不是二进制材质；贴图是 `[Texture*] dds=` 指向的普通 DDS。
5. `mod.ini` 的核心关系包括 `[Texture*]`、`[Material*]`、`[Mesh_*]`、`[Part*]`、`[Replace*]`、`[KeySwitch*]`/`[ShapeControl*]`；
   只看 Mesh/Part 无法渲染正确目标或材质。
6. EFF 的 `Part.visible` 表达式有自己的运行时语义，权威实现是 `reference/upstream/EFF/src/eiem_expression.h`；
   不能简单复用 EFMI 表达式，也不能只支持 `$var==N`。
7. Warfarin `model.glb` 骨点是叶名（如 `Bip001_Pelvis`），不是 EFF 全路径（如 `Root/Bip001/Bip001_Pelvis`）；
   动画 clips 是扩展名为 `.bin` 的 GLB，需要按 GLB 读取并做叶名/重名映射。
8. 现有 locales 文件是 `{locale, messages}` 包装结构，不是 i18next 可直接当作扁平 object 的原生形态；需要构建期转换或前端 loader 解包。
9. `app_root()` 目前同时代表程序资源根和数据根。把它直接改成 `--data-root` 会破坏 Blender 脚本、locales、config、assets 定位；
   必须拆分 `resource_root()` 与 `data_root()`。
10. GameBanana Subfeed 在 nahida 实现中只使用 `_sSort` 与 `_nPage`；`_nPerpage` 属于 `/Mod/Index` 类查询。
11. 公开 GameBanana 内容可匿名浏览/下载，但登录墙、成人内容或私有内容不能承诺匿名可用。

## 3. 目标架构

```text
┌─ Tauri 2 / Rust host ───────────────────────────────────────────┐
│ 窗口/菜单/单实例 · tauri-plugin-shell sidecar · studiofs 协议    │
│ JSON-RPC stdio 转发 · Tauri event 转发 · 文件根白名单            │
├─────────────────────────────────────────────────────────────────┤
│ React/TypeScript frontend (Vite)                                │
│ Fluent UI React v9 · TanStack Router/Query/Virtual · zustand    │
│ i18next · three.js                                              │
├─────────────────────────────────────────────────────────────────┤
│ Python backend: studio/server/                                  │
│ JSON-RPC 2.0 over stdio · job manager · file root registry       │
│ 复用 studio/core · studio/pipeline · studio/deps · studio/i18n   │
│ 编排 studio/cli/convert.py / frozen CLI / Blender / AnimeStudio │
└─────────────────────────────────────────────────────────────────┘
```

### 3.1 控制面：换行分隔 JSON-RPC 2.0

- Rust 通过 `tauri-plugin-shell` 启动后端：
  - 开发：用 shell command 启动 `python -m studio.server --resource-root <repo> --data-root <dir>`；
  - 发行：用 externalBin sidecar 启动 `studio_backend.exe --resource-root <installed-resources> --data-root <dir>`。
  Tauri `externalBin` 使用逻辑名 `studio_backend`；开发/打包脚本需要按 Tauri 约定把冻结产物放到
  `src-tauri/binaries/studio_backend-<target-triple>.exe`（Windows 当前为 `x86_64-pc-windows-msvc`）。
- 前端不直接接触 stdio。前端调用 Rust command（如 `studio_invoke`），Rust 写入 sidecar stdin；
  sidecar stdout 的 response/notification 由 Rust 转成 Tauri event。
- 一个 JSON-RPC message 一行 UTF-8 JSON，禁止在 stdout 打印非协议内容；后端诊断走 notification 或 stderr。
- 大文件、图片、DDS、`.effres`、GLB 一律不走 JSON/base64。

### 3.2 数据面：`studiofs` 自定义协议

- 注册 Tauri `register_uri_scheme_protocol("studiofs", ...)`。
- URL 形态固定为 `studiofs://localhost/<rootId>/<percent-encoded-relative-path>`；
  relative path 按路径段分别 percent-encode，段间保留 `/`。
  前端必须通过 `studioFileUrl()` helper 生成 URL，因为 Windows/Android 上 Tauri 自定义协议实际源会映射为
  `http(s)://studiofs.localhost/...`；不能在代码里手写 `studiofs://` 字符串假设跨平台一致。
- Rust 只接受已注册 rootId；解析后做规范化、拒绝 `..`、拒绝越界，必要时解析 junction/symlink 后再判定。
- rootId 示例：`data`、`game-plugin`、`character-sources`、`warfarin`、`efmi-<hash>`、`pkg-<hash>`。
  外部目录不是静态白名单，而是由后端 `fs.roots` 报告并经 Rust 注册；未注册路径一律 403。
- 注册闭环必须发生在 Rust 转发层：后端启动后返回/通知 `fs.roots`，sidecar proxy 先更新本地 root registry，
  再把同一事件转给前端。前端不得凭用户输入直接要求 Rust 开放任意根。
- `studiofs` 响应设置正确 MIME、`Accept-Ranges: bytes` 和保守缓存头；V1 至少支持单段 Range，
  避免查看器为读取 author snapshot 而重复下载前面的 native mesh bytes。
- “打开所在目录/打开产物”走 Tauri 的受控 opener command，路径同样必须落在已注册 root 内。

## 4. Python 后端服务层

新增 `studio/server/`，不改动现有管线模块的内部逻辑：

```text
studio/server/
  __main__.py       # stdio 循环、启动参数、stderr 诊断
  rpc.py            # JSON-RPC 帧、错误码、批量请求、cancellation token
  jobs.py           # 子进程任务、输出解析、取消、进程树清理
  fsroots.py        # data/resource/game/外部目录 rootId 注册与越界守卫
  watch.py          # mods/library/efmi 目录变化通知（第二期）
  methods/
    app.py settings.py env.py deps.py chars.py efmi.py queue.py
    library.py logs.py updates.py viewer.py gamebanana.py
```

### 4.1 RPC 方法面（按域分组）

| 域 | 方法 | 后端落点 / 说明 |
|---|---|---|
| 应用 | `app.info` `app.shutdown` `fs.roots` | 版本、语言、路径根、环境摘要、协议版本 |
| 设置 | `settings.get` `settings.set` | 新增 `core/settings.py`；继承 `<data_root>/work/gui-settings.json` schema；写入必须同目录临时文件 + atomic replace |
| 环境/依赖 | `env.probe` `deps.list` `deps.install` `deps.cancel` | `DependencyResolver` 与 `studio/deps/*`；安装是 job |
| 角色 | `chars.list` `chars.detect` | `core/characters.py`；返回显示名、官方包状态、头像文件引用 |
| EFMI | `efmi.detectDirs` `efmi.scan` `efmi.inspect` `efmi.convert` | EFMI 目录探测、扫描、ModInspectWorker 逻辑下沉、转换 job |
| Mod profile | `profile.get` `profile.save` `profile.scan` | `core/characters.py` 的 `load_mod_profile/save_mod_profile`；补齐当前未接入的编辑器能力 |
| 队列 | `queue.list` `queue.add` `queue.remove` `queue.reorder` `queue.start` `queue.cancel` | 会话级队列；批量转换为 job 组 |
| 拖拽/导入 | `drop.classify` `drop.import` | `core/mod_library/drop.py`；统一分流 EFF 包、EFMI mod、未知压缩包/目录 |
| 模组库 | `library.scan` `library.import` `library.archive` `library.activate` `library.deactivate` `library.delete` | `core/mod_library/*`；`delete` 必须要求显式 `confirmed=true` |
| 模组控制 | `library.switches.get` `library.switches.set` | `mod_library/switches.py`，覆盖键位编辑 |
| 纹理工具 | `library.texture.plan` `library.texture.optimize` | `core/texture_optimizer.py`，覆盖现纹理优化对话框 |
| 日志 | `logs.list` `logs.read` `logs.tail` | 日志枚举/读取；tail 为订阅通知 |
| 更新 | `updates.check` `updates.apply` | `core/update_checker.py`；`apply` 依包形态分期实现 |
| 查看器 | `viewer.describe` `viewer.materials` `viewer.characterSource` | 解析包结构、材质/贴图关系、角色源索引 |
| GameBanana | `gb.feed` `gb.mod` `gb.download` `gb.cancel` | 下载为 job；完成后走 drop 分类 |
| 任务 | `job.status` `job.cancel` | 统一取消/查询；进程树结束复用 `gui/progress.py` 的语义并下沉 |

通知：`job.progress`、`job.log`、`job.done`、`mods.changed`、`efmi.changed`、`env.changed`、`settings.changed`。

约定：

- 控制面路径用绝对路径或后端发行的稳定 ID；前端永远不自行拼接文件系统路径。
- 前端展示二进制资源时使用后端返回的 `{rootId, relativePath}`，再经 `studioFileUrl()` 生成 URL。
- 所有长任务必须 job 化；不得在 RPC handler 内阻塞转换、下载、压缩包导入或大批量扫描。
- 后端必须显式处理并发：同一 `plugin` 目录/同一 mod folder 的 activate、deactivate、archive、delete、import、switches.set
  串行化；扫描返回快照，不保证与正在进行的转换实时一致。进程取消沿用进程树语义并测试孤儿 Blender/AnimeStudio 清理。
- RPC contract 用 `tests/test_rpc_contract.py` 固化方法、字段、错误码。

## 5. 前端工程与页面

### 5.1 工程结构

```text
apps/studio-desktop/
  package.json  pnpm-lock.yaml  vite.config.ts  tsconfig.json
  src-tauri/
    tauri.conf.json  capabilities/  src/main.rs  src/sidecar.rs  src/studiofs.rs
  src/
    main.tsx App.tsx theme.ts router.tsx
    rpc/{client.ts,events.ts,types.ts}
    files/{studioFileUrl.ts,roots.ts}
    pages/{home,workspace,queue,library,deps,logs,viewer,gamebanana}/
    components/{ModCard,StatusBadge,KeyRecorder,Lightbox,LogStream,...}
    viewer/{EffLoader.ts,EffPackage.ts,EffScene.tsx,materials/,shaders/}
    stores/ i18n/ styles/
```

依赖选择保持原判：Fluent UI React v9、TanStack Router/Query/Virtual、zustand、i18next、three.js、vitest、playwright。
拖拽排序可用 dnd-kit；markdown 渲染可用 marked + sanitize。

### 5.2 页面迁移矩阵

| 现页/能力 | 新路由 | 必须保留 | 允许优化 |
|---|---|---|---|
| 主页 | `/` | 环境摘要、更新、EFMI 待处理提醒、依赖快捷入口 | 卡片懒加载 |
| 转换工作区 | `/workspace` | inspect 结果、全部转换选项、角色识别、单转换/取消 | 日志抽屉、表单分节 |
| Mod profile 编辑 | `/workspace/profile` 或抽屉 | 现仓库只有未接入半成品；Tauri 版需正式完成变量/键位/label/物理规则的读写 | 与 inspect 结果联动，不复制旧页面缺陷 |
| 队列 | `/queue` | 批量任务、进度、取消 | 虚拟列表、拖拽排序 |
| 模组库 | `/library` | 网格/列表、预览、激活/停用、归档、导入、删除、键位编辑、纹理优化、EFMI 批量转换 | `react-virtual`、图片懒解码、搜索防抖 |
| 依赖 | `/deps` | 探测/安装/取消/自定义路径/主题/语言 | 状态轮询改通知 |
| 日志 | `/logs` | 实时日志、产物路径、打开目录 | 虚拟化、等级过滤 |
| EFF 查看器 | `/viewer/:pkgId` | 新增，见 §7 | — |
| GameBanana | `/gamebanana` | 新增，见 §9 | — |

交互要求：热键录制、确认删除、拖拽入窗、Toast/InfoBar 与现能力等价；mod profile 编辑按 §4/§11 补齐为正式能力，
不拿当前未接入的半成品页面当验收基线。旧 PySide GUI 在 P0 验收前保留但功能冻结，只修阻断性 bug。

## 6. 数据根、迁移、打包与更新

这是本次计划里风险最高的部分，必须先做，不能拖到安装器阶段。

### 6.1 拆分三类根

| 根 | 内容 | 默认位置 |
|---|---|---|
| `resource_root()` | `studio/` 脚本、`locales/`、`config/`、`assets/`、随包文档和插件文件；只读 | 开发=repo；发行=安装/便携包资源目录 |
| `data_root()` | `dependencies/`、`inputs/`、`outputs/`、`work/` 等大体积/可写/缓存/用户数据 | 便携包=便携根；安装版默认 `%LOCALAPPDATA%/Endfield-EFF-Studio/data`，可改 |
| `game_plugin_dir()` | `plugin/mods`、`plugin/mod_library`、`plugin/disabled_mods` | 由游戏目录探测或用户设置，不属于应用数据根 |

安装版还需要一个**固定且很小**的 launcher config（建议 `%APPDATA%/Endfield-EFF-Studio/install.json`）记录用户选择的
data root、版本/迁移状态和首启完成标记。它必须独立于 data root；否则把“记录 data root 位置的文件”放进 data root 会形成循环依赖。

禁止把 `app_root()` 直接改义为 data root。实施步骤是新增显式 API，再逐点迁移：

```python
resource_root()  # 程序资源
data_root()      # 可写数据
resource_file(*parts)
data_file(*parts)
```

源码树开发时二者可以相同；冻结/安装时不同。所有 `ROOT / 'dependencies'`、`ROOT / 'work'`、`ROOT / 'outputs'`、`ROOT / 'inputs'`
必须分类迁移；`studio`、`locales`、`config`、`assets` 保持 resource。后端、GUI 启动器和它生成的 CLI 子进程必须解析到同一个
`data_root`，否则会出现 GUI 已装依赖但转换子进程重新下载/找不到依赖的分裂状态。跨进程传递建议统一用 `EFMI2EFF_DATA_ROOT`
环境变量（CLI 同时接受显式 `--data-root` 覆盖），避免每个子命令再发明一套参数。

### 6.2 存量数据继承

| 数据 | 当前位置 | 迁移策略 |
|---|---|---|
| GUI 设置 | `<root>/work/gui-settings.json` | 改为 `<data_root>/work/gui-settings.json`；现有 flat key 不变，前端专属键用 `frontend_*` 前缀 |
| 依赖缓存 | `dependencies/` | 绝不复制 GB 级缓存；首启可指定旧便携根作为 data_root 原样接管 |
| 角色源/EFMI/warfarin | `inputs/` | 视为用户数据；旧 data_root 接管后路径不变 |
| 输出/报告/日志 | `outputs/`、`work/` | 同 data_root 继承 |
| 每模组 profile | `config/mod-profiles`、`<mod>/efmi2eff.json`、`work/mod-profiles` | `config` 是随包默认；用户编辑层放 data_root，加载顺序保持兼容 |
| 游戏侧 mod 库 | `plugin/mod_library`、`plugin/mods` | 不动，仍由游戏目录决定 |
| 转换队列 | 内存态 | 不做持久化，保持会话级语义 |

### 6.3 首启与打包策略

1. **第一阶段仍发布便携 zip**：Tauri exe、`studio_backend.exe`、资源目录和同目录 data 布局可以共存，最大限度继承现有用户习惯。
2. **同时实现 `--data-root`**：为 NSIS/安装版铺路，也便于用户把大型依赖放其他盘。
3. **NSIS 作为后续附加产物**：安装器/首启在固定小配置 `%APPDATA%/Endfield-EFF-Studio/install.json` 中记录 data root；
   首启检测旧便携目录（存在 `studio/` + `dependencies/`）时提供“沿用现有环境”，否则创建默认 data root。
4. 更新机制先保持“检查 GitHub Release + 下载包提示用户升级”；`tauri-plugin-updater`/签名成本在 NSIS 验收后单独评估。
   `ignored_updates`、`changelog_seen_version` 键继续继承。
5. 游戏目录只能从用户设置、运行环境探测或明确的迁移导入获得；禁止把开发机路径（如 `E:/Games/...`）写入新 UI/后端默认值。

### 6.4 当前 release/CI 的接管关系

现有 release 链不可忽略：`.github/workflows/release.yml` 先构建 `plugins/eff-mod-switcher`，
再运行 `packaging/build_release.ps1`。仓库里虽有多个 `.spec`，但当前脚本实际是**直接调用 PyInstaller**：
CLI 入口 `tools/convert_mod.py`，GUI 入口 `tools/convert_gui.py`；发行包同时携带 Python 运行时资源、CLI、Blender 插件、
locales/config/assets、EFF upstream reference、文档和 C++ 插件 DLL。Tauri 迁移时不要假设旧 spec 就是事实来源。

Tauri 迁移后的发行单元必须显式拆成四件：

| 构件 | 来源 | 说明 |
|---|---|---|
| `Endfield-EFF-Studio.exe` | Tauri host | 新桌面壳，替代旧 PySide GUI |
| `studio_backend.exe` | 新增 PyInstaller spec 或等价 freeze | Python RPC sidecar；不复用旧 GUI spec |
| `efmi2eff-cli.exe` / 现有 CLI | 现有 CLI freeze 链 | 保持独立可执行，供高级用户和 backend 调用 |
| 插件/资源/data 占位 | 现有 packaging 脚本改造 | C++ DLL、EFF reference、docs、locales/config/assets 继续随包 |

CI 需新增 Node/pnpm/Rust 工具链、前端 type/lint/test/build、Tauri build、`studio_backend.exe` sidecar smoke test。
在 W6 前允许新旧 GUI 同时打包；W6 验收后旧 GUI 标记 retired，但 CLI 与兼容性 shims 不删除。

## 7. EFF 查看器

查看器是新功能，但必须按格式事实分期，不与 P0 GUI 迁移互相阻塞。

### 7.1 功能分期

| 版本 | 内容 | 验收 |
|---|---|---|
| V1 静态包查看器 | 读取 EFF 包、静态几何、DDS 转码、材质近似、Part/KeySwitch 状态面板（ShapeControl 只读/禁用提示）、OrbitControls、截图 | 梨诺或同级包首渲 <2 s；默认可见性与 `mod.ini` 一致；切换状态网格更新正确 |
| V2 蒙皮/动画/形状 | `.skeleton` 骨架、bindpose 蒙皮、morph targets、ShapeControl 滑条、Warfarin clips 播放 | idle 动画可播放；骨名映射报告 0 未解析关键骨；形状滑条视觉连续 |
| V3 EFMI 卡通着色 | 移植 nahida GPL HLSL 的 EFMI 子集：ramp、面部 SDF、rim、描边、cutout、阴影 | 与 nahida/游戏截图做同姿态对照；差异可解释 |
| V4 源/产物对比与审计 | EFMI 源 mod 预览、转换前后同窗口对比、bone_sources/审计叠加、批量生成 preview.jpg | 同一切换状态源/产物可并排；审计 overlay 能定位问题骨骼 |

### 7.2 前后端分工

- 后端 `viewer.describe(pkg)`：
  - 解析 `mod.ini`、Texture/Material/Mesh/Part/Replace/KeySwitch/ShapeControl/Constants；
  - 解析每个 mesh `.effres` 的 72 字节 envelope 与 metadata，校验 digest/extent/counts，返回
    `authorOffset/authorLength/authorHash`、顶点/索引/shape/bone 摘要；
  - 返回规范化 package model、默认变量、state.ini 当前值（存在时）、资源 `{rootId,relativePath}` 映射；
  - 解析/缓存角色源 `.mat`、`.skeleton` 索引。
- 前端 `EffLoader.ts`：
  - 通过 `studiofs` Range 读取 `[authorOffset, authorOffset+authorLength)`，再严格按附录 A 解码 author `EFFMESH`；
  - 构造 `BufferGeometry`、submesh/group、skin attributes、morph attributes；
  - 加载 DDS 转码后的 PNG/WebP（后端缓存到 `<data_root>/work/viewer-tex/`）；
  - 实现 EFF 表达式求值器（附录 B）驱动 Part 可见性。
- 查看器里的 KeySwitch/ShapeControl 默认只改本地预览变量；`state.ini` 只读展示，不写运行时状态。
  `library.switches.set` 编辑的是包内 `mod.ini` 的作者键位/控制声明，二者不能混为一谈。
- DDS 解码在 Python 后端/依赖链完成；前端不直接解 BCn。BC7 兜底继续使用 texconv 路线。
  转码缓存必须保留 `linear`、alpha 用法、尺寸/mip 是否被压缩等元数据；`[Texture*] linear=false` 的 albedo 才能走 sRGB，normal/light/ramp/SDF 等数据图不能错误地做 sRGB 解码。

### 7.3 坐标、骨架与动画注意点

- EFF mesh/skeleton 标记为 `unity-y-up-left-handed`，three.js 不是同一坐标约定。上游 Blender importer 的实证线索是：
  mesh vertex/normal/tangent 只做 `(-x, y, z)` 并反转 winding，因为 Endfield serialized Mesh buffer 实际处于 Z-up model space；
  prefab Transform TRS 才按 Unity Y-up 矩阵做基变换。由此 direct-to-three 的候选是 `(-x, z, -y)` + 反转 winding，
  但这仍是待验证假设。必须在 V1 用官方 mesh + Warfarin GLB + 游戏截图三点对照确定唯一转换函数
  （位置、法线、切线、四元数、winding 只能在一个地方处理），禁止分散在各 loader 中试错。
- `.skeleton` 可直接解析，格式见附录 A；V2 不依赖 Warfarin 骨架。骨架 TRS、mesh bindpose 和 clip TRS 必须转换到同一个
  three.js 基系后再组合；不能把 raw skeleton matrix 与 raw bindpose 直接相乘。验收先看 T-pose 绑定，再看动画。
- Warfarin clip 文件虽然扩展名是 `.bin`，实际是 GLB；GLTFLoader 可消费 ArrayBuffer。
  骨骼节点名是叶名，需用 EFF `bone_paths` 叶名映射并对重名做路径消歧。
- `model.glb` 本身不一定包含动画；动画列表来自 `clips.json` 与单独 GLB clip。

### 7.4 材质策略

V1 不追求游戏 Shader 完全等效。材质基底按以下顺序构造：

1. 优先读取 Material `.effres` 内嵌的 `;EFF_MATERIAL_IMPORT` 完整导出基线；这是包自包含、与导出时游戏材质一致的快照；
2. 若基线缺失/损坏，再回退到当前角色源 `.mat`（权威游戏数据，但代表当前游戏版本，不应静默覆盖包内快照）；
3. 应用同一 EFFMAT 中的稀疏覆盖；
4. 应用 `mod.ini` `[Material*]` 中的 `texture.*` 覆盖和 `[Texture*]` DDS；
5. three.js 先用 MeshStandardMaterial/MeshPhysicalMaterial + 环境贴图，透明/裁剪/渲染队列按材质字段近似。

V3 才移植卡通着色。材质语义细节以 `reference/upstream/EFF-blender/docs/material-effects.md`、官方 `.mat` 和包内
`EFF_MATERIAL_IMPORT` 为准，不要从贴图名字重新猜。

## 8. EFMI 源预览与审计叠加（V4）

`studio/pipeline/efmi` 已能解码 EFMI 几何，但它不是免费完成的查看器输入：

- 需要新增一个稳定的“已解码网格交换格式”或直接序列化为类 `EFFMESH` 的 packed layout；
- EFMI 变量/CommandList 状态与 EFF `Part.visible` 不是同一套运行时，不能把 EFF 求值器直接套到 EFMI；
- 源/产物对比的价值在于同部件、同变量状态、同相机下比较几何/材质/贴图，因此状态模型必须由后端统一计算后下发。

审计叠加可显示：`efmi_vertex_group_bone_slots_json`、`efmi_vertex_group_bone_components_json`、
`exported_bone_sources` 报告的 mismatch/slot collision、异常权重或超长边。它是调试工具，不阻塞 V1。

## 9. GameBanana 集成

### 9.1 已核实的 API 事实（以 nahida 源码为参照）

- Base URL：`https://gamebanana.com/apiv13`。
- 终末地 GameID：`21842`。
- 游戏 subfeed：`GET /Game/21842/Subfeed`，nahida 当前实现参数为 `_sSort`、`_nPage`。
- 分类/索引：`GET /Mod/Index`，使用 `_nPerpage`、`_aFilters[Generic_Category]`、`_nPage`、`_sSort`。
- 详情：`GET /{ModelName}/{id}/ProfilePage`；mod 文件在 `_aFiles[]`，关键字段包括
  `_idRow`、`_sDownloadUrl`、`_sFile`、`_sMd5Checksum`、`_sVersion`。
- 公开内容可匿名访问；登录墙/成人/私有内容不能承诺匿名下载。`_sDownloadUrl` 也可能指向登录页，必须检测。

### 9.2 功能设计

- 后端 `server/gamebanana.py`：feed/search/detail 代理、预览图代取、文件流式下载、MD5 校验（响应提供时）、速率限制/退避、大小上限和明文 User-Agent。
- 下载落 `<data_root>/work/gb-downloads/`；完成后直接调用现有 `classify_and_prepare_drop`（压缩包必须继续走安全解压/越界拒绝）：
  - EFF 包 → `import_eff_source` 收录进 `plugin/mod_library`；
  - EFMI 包 → 解压/暂存后进入 EFMI 转换队列，可用 `auto_detect_character` 预选角色。
- UI：热门/最新/搜索/分页、mod 卡片、详情抽屉、下载进度、“下载并转换”跳队列。
- 默认开启成人内容过滤；不做登录、点赞、评论。

## 10. i18n 与主题

- 现有 `locales/studio/zh-CN.json` 与 `locales/studio/en-US.json` 是 `{ "locale": ..., "messages": {key: text} }`。
  前端 loader 读取 `messages`，或构建期生成 i18next 原生扁平 JSON；二选一，不要双份手维护。
- 还不能假设文本模板原样兼容：Python 端使用 `{name}` 格式化与 `.one/.other` 键，i18next 默认使用 `{{name}}` 插值
  和自己的复数后缀。无论选 loader 还是构建转换，都必须在一个地方适配插值/复数，并加 golden tests。
- 后端继续用 Python `tr()`；前端新增 UI 文案进入同一 catalog。`scripts/check_i18n.py` 需要扩展为检查前端 key 消费。
- 语言优先级保持当前行为：显式 `--lang`/`EFMI2EFF_LANG` > 用户设置 > 系统 > zh-CN。
- 主题用 Fluent `webDarkTheme/webLightTheme` + 现有品牌色/卡片圆角令牌；不追求像素级复刻，但视觉必须同族。

## 11. 实施波次

| 波次 | 内容 | 出口判据 | 依赖 |
|---|---|---|---|
| W0 技术脚手架与 spike | Tauri 工程、Vite、shell sidecar、单行 JSON-RPC echo、`studiofs` 读一张测试图、Windows origin helper | `pnpm tauri dev` 起窗；echo 双向通；studiofs 越界测试 403 | — |
| W1 数据根拆分 | `resource_root/data_root` API、路径迁移、`--data-root`、回归测试 | 现有 CLI/GUI 在源码树与冻结便携布局均不回归；依赖不重下 | W0 |
| W2 后端 RPC 层 | `studio/server/`、jobs、settings、fsroots、contract tests | 无头脚本完成 env.probe + 一次干跑转换参数生成 | W1 |
| W3 应用壳与基础页 | Nav/主题/Toast/日志流；home/deps/logs 三页可用 | 依赖探测/安装/取消全流程可用 | W2 |
| W4 转换核心流 | workspace + queue：inspect→配置→profile 编辑→转换→取消→日志 | 梨诺样本端到端转换成功，audit 结果可见；profile 保存后能影响下一次转换参数 | W3 |
| W5 模组库 parity | 虚拟化网格/列表、导入、激活/停用/归档/删除、键位编辑、纹理优化、EFMI 批量转换、拖拽 | 500 卡滚动 60 fps；现 GUI 模组库功能逐项核对无缺失 | W4 |
| W6 便携发行与迁移 | Tauri 便携 zip、backend spec、旧数据接管、首启 data root 选择/继承向导、首启诊断、更新检查 | 从旧 release 目录启动不丢 dependencies/work/settings；旧 GUI 可进入退役候选 | W5 |
| V1 查看器静态 | `viewer.describe`、EffLoader、DDS 转码、Part/KeySwitch/ShapeControl UI、截图 | §7.1 V1 验收 | W2，能与 W4/W5 并行 |
| V2 查看器动态 | skeleton/skin/morph/warfarin clips/形状滑条 | §7.1 V2 验收 | V1 |
| V3 卡通着色 | 附录 C 的 EFMI 子集移植 | §7.1 V3 验收 | V2 |
| G1 GameBanana | gb.*、浏览页、下载分流、一键转换 | GB 下载→EFF 收录或 EFMI 转换全链路 | W2/W4，可与 W5/V1 并行 |
| V4 对比/审计 | EFMI 源预览、对比视图、审计 overlay、批量 preview | §7.1 V4 验收 | V3 + 管线元数据稳定 |

规则：P0 波次（W0–W6）优先于 V/G 扩展；V/G 可以并行，但不能挤占 P0 的验收时间。每波次交付可演示增量并单独提交。

## 12. 验证门

### 12.1 仓库既有门禁（每次提交至少执行）

```powershell
python -m compileall -q studio scripts tests tools
python -m unittest discover -s tests -v
python scripts/check_i18n.py
python scripts/generate_switcher_i18n.py --check
python scripts/generate_blender_preview_i18n.py --check
git diff --check
```

只有改 C++ 插件时执行 `cmd /c plugins\eff-mod-switcher\build.bat`。

### 12.2 新增门禁

| 层 | 验证 |
|---|---|
| 前端 | `pnpm exec tsc --noEmit`、`pnpm exec eslint`、`pnpm exec vitest run` |
| e2e | Playwright + mock backend JSON-RPC fixture，覆盖转换流、模组库、查看器、GB 下载四条主路径 |
| RPC | `tests/test_rpc_contract.py`：方法/字段/错误码快照；通知顺序与取消语义 |
| 数据根 | 源码树、便携布局、显式 `--data-root`、缺少写权限四种布局测试 |
| studiofs | rootId 白名单、UNC/中文路径、空格、`..` 越界、junction/symlink 越界、单段 Range/非法 Range |
| 查看器 | golden mesh decode（顶点/索引/skin/morph 计数与 hash）、表达式求值单测、材质合并快照 |
| 发行 | 便携 zip 解包后冷启动、旧 data_root 接管、backend 崩溃重启提示、无网络降级 |

### 12.3 性能目标

| 指标 | 旧 GUI 现象 | 目标 |
|---|---|---|
| 窗口可交互 | 约 1–1.4 s 构造+import | <800 ms（backend 可后台继续 warming） |
| 后端就绪 | 同进程阻塞 | <2 s 显示 ready/degraded 状态 |
| 切页 | 44–130 ms Python 绘制 | JS 侧单帧内（<16 ms，不含首次数据加载） |
| 模组库 500 卡 | 同步解码卡顿 | 稳定 60 fps 滚动，图片懒解码 |
| 查看器首渲 | — | 已缓存纹理的典型角色包 <2 s |

## 13. 主要风险与对策

| 风险 | 等级 | 对策 |
|---|---|---|
| data root 拆分漏路径导致依赖重下或写错位置 | 高 | W1 单独成波；路径引用审计；四种布局测试；便携 zip 先行 |
| Windows 自定义协议 origin/URL 形态踩坑 | 高 | W0 spike；唯一 `studioFileUrl()`；禁止手写 URL |
| `.effres` 解析按错误简化实现 | 高 | 附录 A 为准；用上游 `eiem_format.py` 生成 golden fixture；先校验 digest/offset |
| 材质关系遗漏 Texture/Material/Replace | 高 | 后端统一 normalize package model；材质合并快照测试 |
| Unity→three 坐标转换错误 | 高 | 单一转换模块；官方 mesh/Warfarin/游戏截图三方对照；winding 单测 |
| PyInstaller backend 冷启动与体积 | 中 | 复用现有 excludes；后台 warm-up；必要时 onedir sidecar |
| stdio 大消息/日志洪峰阻塞 | 中 | 行大小上限、批量 notification、日志采样/环形缓冲；二进制走 studiofs |
| Warfarin 许可与数据权威 | 中 | 不复制 efmi.ts；灯光/材质以解包 `.mat` 与 nahida GPL 实现为准 |
| GameBanana 速率/登录墙 | 中 | 客户端节流、错误可解释、登录内容明确标记 |
| 范围失控 | 高 | P0/P1/P2 分层；W6 未完成前不把 V/G 当 release blocker |

## 14. 开放问题（实施前必须关闭）

1. 第一阶段是否只发便携 zip，还是同步发布 NSIS？建议：先便携 zip，NSIS 在 W6 后单独验收。
2. Unity→three 的最终坐标映射与 winding 规则：用官方 mesh + Warfarin GLB + 游戏截图实证后写入 viewer 文档。
3. `tauri-plugin-updater` 是否采用：取决于 NSIS、签名与现有 GitHub zip 更新链路的兼容成本。
4. texconv 的再分发清单和 license 文件是否需要随包补齐（沿用 DirectXTex 许可核对结果）。
5. Warfarin clip 的播放列表/分类元数据是否足以支撑默认 idle 选择；不足时手工映射表放哪里。

---

## 附录 A. Format 3 包与 `.effres` 准确结构

### A.1 包级 INI

典型 Format 3 包：

- `[Mod] format=3`、`id`、`controls=ini`、`key_switch_enabled`。
- `[Constants]`：变量默认值；`persist $var=value` 表示运行时持久化变量。
- `[Texture*]`：`dds=textures/*.dds`、`source.path`、`source.asset`、`linear/filter/wrap/aniso/mip_bias`。
- `[Material*]`：`path=materials/*.effres`、源材质身份、`texture.<slot>=Texture*` 覆盖。
- `[Mesh_*]`：`path=meshes/*.effres`。
- `[Part*]`：`mesh=Mesh_*`、`visible=<EFF 表达式>`、`material_slot=<index>`，还可能有 shape binding。
- `[Replace*]`：目标游戏 mesh 身份、`parts=PartA,PartB` 或 `handling=skip`、LOD 目标。
- `[KeySwitch*]` / `[ShapeControl*]`：变量控制声明。
- `state.ini`：运行时状态，可能在安装后的包目录出现；不是导出包必需文件。
- `preview.jpg`：可选预览图。

### A.2 外层信封

`reference/upstream/EFF-blender/eiem_format.py` 使用：

```text
header = struct.Struct("<16sIIQQ32s")  # 72 bytes
magic  = b"EFF_AUTHOR_FILE3"
version = 3
kind: 1=Mesh, 2=Material, 4=Physics, 7=Effect（后两者本查看器暂不需要）
metadata_bytes, payload_bytes, digest32
```

约束：

- 文件总长度必须等于 `72 + metadata_bytes + payload_bytes`。
- `digest32` 是 metadata 的 SHA256 原始 32 字节，不是 hex 字符串。
- Format 3 metadata 的 integer 是 little-endian u64；string 是 u64 字节长度 + UTF-8 bytes。
  这与 `EFFMESH` 内部的 varint string 编码不同，不能复用同一种 reader。
- kind 不能凭扩展名猜，必须读 header。

### A.3 Mesh `.effres`（kind=1）

metadata 是 `EFF_AUTHOR_RESOURCE_METADATA/3`，其中包括 part、native hash、材质、顶点/索引数、
骨骼路径、形状名、native_bytes、author_bytes、author_hash 等。

payload 布局：

```text
[native mesh bytes: native_bytes][author editable snapshot: author_bytes]
```

author snapshot 从 `72 + metadata_bytes + native_bytes` 开始，必须满足：
`sha256(author_data).hexdigest() == author_hash`。author_data 本身才是 `decode_mesh` 的 `EFFMESH\0` 数据。

注意：native bytes 是运行时序列化 Mesh 载荷，`EFFMESH` 是工具侧可编辑快照。查看器 V1 渲染 `EFFMESH`；
它与 native metadata 的顶点/索引计数有交叉校验，但不声称与 native bytes 逐字节等价。若后续出现“游戏内正确、查看器错误”，
需要把 native serialized mesh 解析列为单独审计任务，而不是怀疑 INI。

`EFFMESH\0` 解码顺序（上游 `decode_mesh` 为权威）：

```text
version, coordinate, source, name, vertex_count,
vertices, normals, tangents, colors, uvs[8],
index_count, indices,
submeshes(<i5I),
skin(<4f4I),
bindposes(16f),
bone_hashes, bone_paths, bone_index_paths,
bone_sources,
bone_source_candidates,
blend_vertices(<I9f), blend_frames, blend_channels, blend_weights,
additional(<3f)
```

`blend_vertices` 记录的是 vertex index + position/normal/tangent **delta**，不是绝对顶点坐标；three.js 侧应对应
`morphTargetsRelative=true` 的语义，或在上传前显式转成绝对 morph target，二选一但不能混用。

### A.4 Material `.effres`（kind=2）

metadata 是 `EFF_AUTHOR_MATERIAL_EDITS/1`；payload 是 UTF-8 EFFMAT 文本稀疏覆盖，通常含：

```text
format=EFFMAT
version=1
overrides=true
source=<game material logical path>
name=<material asset>
...
```

渲染材质合并顺序：EFFMAT 内嵌 `EFF_MATERIAL_IMPORT` 完整基线（缺失时回退角色源 `.mat`）→ EFFMAT sparse overrides →
`mod.ini` `[Material*]` 声明中的 texture bindings。Texture 像素文件是普通 DDS，不再有同名 `.effres`。

### A.5 Skeleton `.skeleton`

`EFFSKEL\0` 后为 version、coordinate（当前权威值 `unity-y-up-left-handed`）、node count。
字符串使用 varint 长度。每个 node：

```text
path:string, parent:i32, position:3f32, rotation quat:4f32, scale:3f32
```

随后是 bone palette、root bone、source-node provenance flags。路径父子关系必须与索引顺序一致。

## 附录 B. EFF 表达式求值器

权威实现：`reference/upstream/EFF/src/eiem_expression.h`。需要移植的语义很小：

- 变量名：`$` 开头；`$` 后首字符必须是字母或 `_`，后续可用字母/数字/下划线；所有变量必须在 Constants/defaults 中声明。
- 字面量：浮点数、`true`、`false`。
- 一元：`!`、`-`、`+`；二元：`|| && == != <= >= < > + - * / %`。
- 优先级：`||` < `&&` < 等值 < 比较 < 加减 < 乘除模 < 一元。
- `&&`/`||` 短路；除零/模零和非有限结果是错误。
- `Part.visible` 最终以数值 truthy 判定。

这部分应写成 TS 纯函数并配 golden tests；不要从 EFMI 表达式系统复制状态机。

## 附录 C. EFMI 卡通着色移植参考

许可证与权威来源：

- 策略分界：转换管线里的算法继续按格式事实重写；查看器 V3 的 shader 属于本项目新增 GPL/AGPL 兼容代码，可以直接移植 nahida HLSL。
- nahida-desktop 是 GPL-3.0；本项目 AGPL-3.0，可移植其 HLSL 实现，但必须保留出处/许可注释。
- Warfarin Studio 是 nahida EFMI 效果的原始参照，但其 `efmi.ts` 许可未核清；不得直接复制。
- 官方解包 `.mat`、贴图和 `inputs/eff-character-sources` 是参数与贴图权威；nahida 的
  `efmi_lighting.json`、`efmi_materials.json`、`efmi_cutouts.png` 只能作缺省兜底或对照。

### C.1 Pass 拓扑

| Pass | nahida HLSL | three.js 落点 |
|---|---|---|
| 场景深度 | `vs_efmi_depth` / `ps_efmi_depth` | depth pre-pass → `THREE.DepthTexture`，供 screen-space rim |
| 阴影 | `vs_shadow` + PCF | three shadow map 或自管深度 pass |
| 主色 | `vs_main` / `ps_main` | `EffToonMaterial` ShaderMaterial |
| 描边 | `vs_outline` / `ps_outline` | BackSide 外扩 hull mesh，逐像素 lit outline |
| 半透明/乘算 | `FLAG_TRANSLUCENT` / `FLAG_MULTIPLY` | three transparent/blending 组合 |
| overlay/ring | 工具渲染 | 后续审计 overlay 再移植 |

### C.2 EFMI 需要的贴图槽

| 槽 | 内容 | 备注 |
|---|---|---|
| t0 diffuseMap | albedo | `FLAG_DIFFUSE_SRGB` 控制线性化 |
| t1 normalMap | 切线空间法线 | 注意游戏 mesh tangent 可能是 outline normal |
| t2 cutoutMap | cutout/图集 | 官方 stock cutout 为 4096×3072、8×6 个 512² tile；`efmiCutout` 给 cutoff/tile/uv1 |
| t4 lightMap | packed 参数图 | `b` lit 覆盖率；`roughness = 1 - a`；`g/r` 参与 reflectance |
| t5 rampMap | ramp | x 为 cosine 重映射，alpha 为 lit 覆盖 |
| t10 materialMap | 面部 `_SDFMask` | g=SDF/普通光照 edge blend、b=occlusion 权重、r=edge tint、a=face rim mask |
| t12 highlightMap | 面部高光 | UV 随视线偏移 |
| t16 efmiSDFMap | 面部 SDF 阈值图 | `efmiFaceLighting` |
| t17 efmiSceneDepth | 屏幕深度 | `efmiSceneRim` |
| t13 outlineWidthMap | 描边宽度 mask | V3 按需 |

### C.3 常量与 flags

EFMI uniform 槽位：

```text
EFMI_BRIGHTNESS=toonParams[0].x
EFMI_SHADOW_BRIGHTNESS=toonParams[0].y
EFMI_SOFTNESS=toonParams[0].z
EFMI_RANGE_BIAS=-toonParams[0].w
EFMI_SPECULAR=toonParams[1].x
EFMI_RIM_STRENGTH=toonParams[1].y
EFMI_OUTLINE_WIDTH=toonParams[1].z
EFMI_OUTLINE_BRIGHTNESS=toonParams[1].w
EFMI_FACE_OUTLINE_DEPTH_OFFSET=0.0236
```

移植所需 flags 子集（十进制容易错，直接按位移写）：

```text
FACE=1<<9 VERTEX_COLOR=1<<10 EMISSION=1<<11 LIGHT_MAP=1<<12
HAIR=1<<14 EYE=1<<15 UV1=1<<16 MATERIAL_MAP=1<<17 HIGHLIGHT_MAP=1<<19
RAMP_MAP=1<<20 OUTLINE_MASK=1<<24 MULTIPLY=1<<26 TRANSLUCENT=1<<27
EFMI_SDF=1<<28 EFMI_SKIN=1<<30 EFMI_STOCK_CUTOUT=1<<31
```

rim 灯每盏 4×float4：`position.xyz+1/range`、`color.rgb+falloff`、
`direction.xyz+width`、`cone.x/cosOuter + cone.y/invCone + cone.z/albedo`。

### C.4 函数移植清单

| 函数 | 作用 |
|---|---|
| `efmiToon` | 主链：occlusion/ramp/cameraFacing、面部 SDF/皮肤分支、surface 双色、irradiance、高光、finish |
| `efmiRamp` + `efmiRampTint` | ramp 采样与保 luma 染色 |
| `efmiTones` | shadow/deep tone |
| `efmiIrradiance` | lit/shadow irradiance 混合 |
| `efmiFaceLighting` | 面部局部 2D 光 + SDF 镜像采样 |
| `efmiSceneRim` | 屏幕深度 rim |
| `efmiFinish` | vivid、rim 灯循环、皮肤/毛发特判 |
| `efmiShadow` + kernel | PCF 阴影 |
| `efmiOutlineColor` | 描边逐像素 lit |
| `cutout` | cutout 图集采样 |
| `toonFaceLight` | 面部光投影 |
| `perturbNormal*` / `sampleNormal` | 法线贴图 |
| `srgbToLinear/linearToSrgb`、tone mapping | 色彩管线 |

总量约 400 行 GLSL，集中在 `viewer/shaders/efmiToon.glsl.ts` 与 `EffToonMaterial`。
V3 验收必须包含同 mod、同姿态、同相机截图 diff；不允许只凭“看起来像”。


## 附录 D. 实施状态（2026-03 会话记录）

| 波次 | 状态 | 关键提交 |
|---|---|---|
| W0–W6 P0 主线 | 完成 | `7a19385`…`a4871f2` |
| V1 静态查看器 | 完成并验收 | `321c79b`（梨诺纹理渲染 869ms 首渲、KeySwitch 切换正确） |
| V2 蒙皮/动画 | 核心验收达成 | `cca9c92`（858/858 骨骼恒等）、`54b9e39`（烘焙重定向 idle 播放） |
| V2 形状滑条 | 管线就绪、无样本验收 | morph pipeline 已实现（morphTargetsRelative），但梨诺 blend frames=0 且无其他含 ShapeControl 的导出包；需先用管线转换一个带 shape 的角色（如庄方宜）再验收 |
| V3 卡通着色 | 未开始 | 数据链缺口：包内只有 diffuse/normal/lightmap，ramp/SDF/cutout 在官方 `.mat` 与 `inputs/eff-character-sources`，需先解析 `.mat` 格式 |
| V4 对比/审计 | 未开始 | 依赖 V3 |
| G1 GameBanana | 完成并验收 | `5c04119`（feed 1320 mods、15/15 缩略图、下载→MD5→drop 分类 staging 实测） |

### V2 实证事实（调查成本高，勿再重蹈）

- EFFMESH `bindposes` 是 **inverse bind matrices**，行向量布局（平移在末行）；按列主序重解读即完成转置，不得二次转置。
- inverse bind 是 **mesh 私有绑定**，跨 mesh 不得合并（上游注释实锤）。
- three.js `skeleton.bones[0]` 可能是 palette 叶骨而非骨架根；骨架必须显式挂进 scene graph，否则 `matrixWorld` 永为 identity。
- Warfarin GLB 动画轨道的局部 TRS **不可直接移植**（源/目标骨架 rest 分配与局部轴向不同）。实证转换是**世界空间** `world_eff = rotY(-90°) · world_glb`（跨骨骼偏差 <0.03）；正确管线是逐帧烘焙：源骨架采样→世界矩阵→转换→EFF 父链反解 local TRS→烘焙目标 clip。
- clip 中 94 条 driven bones 里 59 条是 Nub/Twist/Finger 辅助骨、12 条是 IK/武器骨；关键骨（骨盆/脊柱/四肢/头）0 未解析。
- GameBanana apiv13 **不支持匿名文本搜索**（Mod/Index 需要分类过滤，`_sName` 自由文本返回 400）—— 与 nahida parity 一致。
