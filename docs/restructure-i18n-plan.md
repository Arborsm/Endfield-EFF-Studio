# 目录重组、长文件拆分与多语言改造计划

状态：待评审
范围：Python Studio/CLI/转换管线、Blender 辅助脚本与预览插件、EFF Mod Switcher C++ 插件、打包与 CI。
本文只给实施计划，不代表已经开始重构。

## 1. 目标与非目标

### 目标

1. 结束 `tools/` 下 36+ 个 Python 文件扁平堆叠的状态，把「产品运行时代码」「Blender 管线脚本」「研发/审计脚本」分开。
2. 拆分当前最明显的超长文件：
   - `tools/convert_gui.py`：3860 行
   - `tools/efmi_mod_reconstruct.py`：2046 行，其中 `parse_mod()` 约 1450 行
   - `tools/mod_library_page.py`：1348 行
   - `tools/dependency_manager.py`：1343 行
   - `tools/export_reconstructed_efmi.py`：1041 行
   - `plugins/eff-mod-switcher/src/switcher_core.h` / `switcher_ui.h`：各约 1100 行
3. 建立可扩展到多语言的统一 i18n 架构，首批界面/文案语言为 `zh-CN` 与 `en-US`。
4. 让 Studio GUI、CLI 用户提示、Blender 预览插件、游戏内 EFF Mod Switcher overlay 使用同一套语言命名、语言优先级与角色显示名来源。
5. 保持现有命令兼容：`python tools/convert_gui.py`、`python tools/convert_mod.py` 至少在过渡期内继续可用。

### 非目标

- 不修改 `reference/upstream/*` submodule；上游 EFF runtime 与上游 `EFF_Blender` 的多语言化不在本仓库内硬改。
- 不翻译文件路径、INI section/key、Mod 作者提供的 switch label、hash、日志中的技术性堆栈/诊断。
- 不在本轮改变转换语义、骨骼/buffer/材质规则和导出格式；重组与拆分必须先保持行为不变。
- 不把大型输入资产或游戏解包资产提交进仓库作为测试 fixture。

## 2. 关键约束

1. **Blender 脚本必须继续以真实文件路径存在。** `convert_mod.py` 当前通过 `blender --python <script>` 调用多个脚本；发行包也因此把整个 `tools/` 复制进输出目录。不能只把代码藏进 PyInstaller onefile 内部。
2. **发行包运行布局是外部合同。** frozen 状态下 `app_root()` 会查找 `tools/convert_mod.py`、`tools/build_bone_slot_map.py`；`dependency_manager.py` 也按发行包根下的 `tools/` 判断布局。目录调整必须和 `packaging/build_release.ps1` 一起改。
3. **CI/Release 直接引用扁平路径。** `.github/workflows/check.yml` 里有 py_compile 文件清单和 `sys.path.insert(0, 'tools')`；`release.yml`、`nightly.yml` 也从 `tools/version.py` 读取版本。
4. **当前没有正式 Python test suite。** CI 中的单元测试和 Qt offscreen 冒烟测试嵌在 YAML 里。高风险拆分前必须先建立可重复的安全网。
5. **C++ 插件已有语言注入点。** `AP_SetLanguage(const char*)` 在插件和上游 EFF 里目前都是空实现；本计划会实现插件侧，而不是等待上游。
6. **角色名现在有重复来源。** Python 使用 `config/characters.json` 的中文 `display_name`；C++ 使用 `character_table.h` 内硬编码中文名。两者必须统一，否则 i18n 后会继续漂移。
7. **`config/characters.json`、README、AGENTS、docs 都是公开/维护合同。** 移动文件后要同步更新，不要留下两套互相矛盾的路径。

## 3. 总体决策

1. 新增顶层 Python 包 `studio/`，承载所有产品运行时代码。
2. 新增顶层 `scripts/`，承载研发、批量、审计辅助、历史 prototype。
3. `tools/` 在过渡期只保留极薄兼容入口；完成并验证至少一个发行版后，再决定是否移除。
4. 先做**机械移动 + import 修正**，再做**长文件拆分**，最后做**文案提取与翻译**。不要把三类变化混在一个大提交里。
5. i18n 文案源采用扁平 JSON catalog，而不是 Qt `.ts/.qm` 或 gettext：
   - Qt `.ts` 只适合 Qt GUI，无法覆盖 CLI、Blender 脚本和 C++ 插件；
   - gettext 在 Windows/C++ 插件侧引入额外工具和运行时复杂度；
   - JSON 可同时供 Python 加载、C++ 生成嵌入式表、CI 校验。
6. C++ 插件不在运行时解析 JSON；由生成器把 JSON catalog 和角色表生成成已提交的 C++ include。这样 DLL 不依赖额外 locale 文件，安装逻辑也不变复杂。
7. 首发语言为 `zh-CN` 与 `en-US`。缺译回退顺序建议为：目标语言 → `zh-CN` → `en-US` → 原始 key。原因是当前产品文案和主要用户语境是中文，英文翻译初期可能不完整。
8. 文档与 CHANGELOG 的多语言化放到后段单独决策，不阻塞 UI/插件改造。

## 4. 目标目录结构

```text
studio/
  __init__.py
  version.py                  # APP_VERSION / PACKAGE_NAME / SWITCHER_VERSION 单一来源
  paths.py                    # app_root、release layout、runtime resource 定位

  cli/
    __init__.py
    convert.py                # 现 convert_mod.py 的 CLI 入口，后续只保留参数层
    deps.py                   # dependency manager CLI adapter

  core/
    __init__.py
    changelog.py
    update_checker.py
    characters.py             # character registry + localized display names
    texture_optimizer.py
    mod_library/
      __init__.py
      manager.py              # 初期承接现 mod_library_manager.py，后续再拆
      scanner.py
      importer.py
      activation.py
      switches.py
      efmi_scan.py
      drop.py

  pipeline/
    __init__.py
    options.py                # CLI 参数、三层配置合并
    subprocesses.py           # run/run_python_script/run_blender_script/progress polling
    orchestrator.py           # 转换阶段编排，不直接处理 argparse
    efmi/
      __init__.py
      model.py                # IniSection/ResourceDef/DrawRange/ComponentDef/ParsedMod
      ini_parser.py
      expressions.py
      resources.py
      texture_heuristics.py
      command_parser.py
      components.py
      visibility.py
      parser.py               # parse_mod 编排入口
      buffers.py
      summary.py
    blender/
      __init__.py
      runtime.py              # 现 eff_addon_runtime.py
      bone_slots.py
      reconstruct.py
      fast_pipeline.py
      bone_names.py
      official_attach.py
      physics.py
      cloth_weights.py
      prepare_shared_tools.py
      export/
        __init__.py
        entry.py              # blender --python 入口
        materials.py
        textures.py
        bones.py
        switches.py
        conditions.py
        transfer.py
      audits/
        __init__.py
        exported_bone_sources.py
        verify_import.py
        import_geometry.py

  deps/
    __init__.py
    resolver.py
    detection.py
    downloads.py
    blender.py
    addon.py
    animestudio.py
    index.py
    runtime.py
    switcher.py
    cli.py

  gui/
    __init__.py
    main.py                   # QApplication/main()
    main_window.py
    settings.py
    keymap.py
    progress.py
    media.py
    workers.py
    log_format.py
    widgets/
      __init__.py
      cards.py
      buttons.py
      hotkey.py
      character_picker.py
      drop_zone.py
      markdown.py
    pages/
      __init__.py
      home.py
      workspace.py
      queue.py
      mod_profile.py
      deps.py
      logs.py
      mod_library/
        __init__.py
        page.py
        cards.py
        keybind_dialog.py
        texture_dialog.py

  i18n/
    __init__.py
    manager.py                # locale resolution/catalog loading/tr()/plural handling
    qt.py                     # Qt 集成、语言切换通知

blender_addons/
  eff_preview_materials.py    # 独立 Blender 预览插件

locales/
  studio/
    zh-CN.json
    en-US.json
  blender-preview/
    zh-CN.json
    en-US.json
  eff-mod-switcher/
    zh-CN.json
    en-US.json

plugins/eff-mod-switcher/
  src/
    app/
    core/
    hooks/
    hotkey/
    ui/
    i18n/
      generated/              # 由 locales + characters.json 生成并提交

scripts/
  audit/
  batch/
  maintenance/
  research/
  legacy/
  generate_switcher_i18n.py
  check_i18n.py

tests/
  fixtures/
  test_changelog.py
  test_mod_library.py
  test_i18n.py
  test_efmi_parser.py
  test_gui_smoke.py

tools/
  convert_gui.py              # 过渡期兼容 shim
  convert_mod.py              # 过渡期兼容 shim
  dependency_manager.py       # 过渡期兼容 shim
```

### Blender 脚本的 import 规则

`blender --python studio/pipeline/blender/xxx.py` 执行时，`__package__` 通常为空。每个 Blender 入口文件顶部使用统一极简 bootstrap，向上查找包含 `studio/__init__.py` 的仓库/发行包根；不要硬编码 `parents[N]`，因为 `export/entry.py`、`audits/*.py` 与普通脚本的目录深度不同：

```python
if __package__ in (None, ''):
    import sys
    from pathlib import Path
    for parent in Path(__file__).resolve().parents:
        if (parent / 'studio' / '__init__.py').is_file():
            sys.path.insert(0, str(parent))
            break
```

后续可把这些行收敛为生成式入口或共享 runner，但不要把业务逻辑留在不可导入的脚本里。

## 5. 现有文件迁移映射

### 产品运行时代码

| 当前文件 | 目标位置 | 说明 |
|---|---|---|
| `tools/version.py` | `studio/version.py` | 保持单一版本来源 |
| `tools/changelog.py` | `studio/core/changelog.py` | 后续支持 localized changelog 决策 |
| `tools/update_checker.py` | `studio/core/update_checker.py` | 保持 release/update 逻辑 |
| `tools/character_registry.py` | `studio/core/characters.py` | 扩展 localized display names |
| `tools/texture_optimizer.py` | `studio/core/texture_optimizer.py` | 产品功能，不是研发脚本 |
| `tools/mod_library_manager.py` | `studio/core/mod_library/manager.py`，后续拆分 | 先机械移动再拆 |
| `tools/convert_mod.py` | `studio/cli/convert.py` + `studio/pipeline/*` | argparse 与编排分离 |
| `tools/convert_gui.py` | `studio/gui/*` | 拆成 main/window/pages/widgets/workers |
| `tools/home_page.py` | `studio/gui/pages/home.py` | 可再拆卡片/对话框 |
| `tools/mod_library_page.py` | `studio/gui/pages/mod_library/*` | UI 与 core 分离 |
| `tools/dependency_manager.py` | `studio/deps/*` | resolver 按依赖类型拆分 |
| `tools/efmi_mod_reconstruct.py` | `studio/pipeline/efmi/*` | 高风险，需 golden tests |
| `tools/eff_addon_runtime.py` | `studio/pipeline/blender/runtime.py` | Blender addon runtime glue |
| `tools/build_bone_slot_map.py` | `studio/pipeline/blender/bone_slots.py` | Blender/Python 双环境入口 |
| `tools/blender_fast_pipeline.py` | `studio/pipeline/blender/fast_pipeline.py` | 保持 `blender --python` 可执行 |
| `tools/blender_reconstruct.py` | `studio/pipeline/blender/reconstruct.py` | 同上 |
| `tools/apply_bone_names.py` | `studio/pipeline/blender/bone_names.py` | 同上 |
| `tools/import_official_and_attach.py` | `studio/pipeline/blender/official_attach.py` | 同上 |
| `tools/attach_native_physics.py` | `studio/pipeline/blender/physics.py` | 同上 |
| `tools/transfer_cloth_weights.py` | `studio/pipeline/blender/cloth_weights.py` | 同上 |
| `tools/export_reconstructed_efmi.py` | `studio/pipeline/blender/export/*` | 先入口移动，后拆 |
| `tools/prepare_eff_shared_tools.py` | `studio/pipeline/blender/prepare_shared_tools.py` | dependency stage 调用 |
| `tools/audit_exported_bone_sources.py` | `studio/pipeline/blender/audits/exported_bone_sources.py` | 产品转换门禁 |
| `tools/verify_eff_import.py` | `studio/pipeline/blender/audits/verify_import.py` | 产品转换门禁 |
| `tools/audit_eff_import_geometry.py` | `studio/pipeline/blender/audits/import_geometry.py` | 产品转换门禁 |
| `tools/blender_addons/eff_preview_materials.py` | `blender_addons/eff_preview_materials.py` | 独立 Blender 插件 |

### 研发/批处理/历史脚本

| 当前文件 | 目标位置 | 说明 |
|---|---|---|
| `tools/batch_reconvert.py` | `scripts/batch/reconvert.py` | 本地批量重转 |
| `tools/batch_export_characters.py` | `scripts/batch/export_characters.py` | 本地批处理 |
| `tools/batch_audit_packages.py` | `scripts/audit/batch_audit_packages.py` | 审计 orchestrator |
| `tools/batch_audit_worker.py` | `scripts/audit/blender_audit_worker.py` | Blender worker |
| `tools/convert_dds_previews.py` | `scripts/maintenance/convert_dds_previews.py` | 资源维护 |
| `tools/decode_eff_controls.py` | `scripts/research/decode_eff_controls.py` | 格式研究 |
| `tools/list_vfs_paths.py` | `scripts/research/list_vfs_paths.py` | 格式研究 |
| `tools/render_check.py` | `scripts/research/render_check.py` | 渲染实验 |
| `tools/inspect_blend_scene.py` | `scripts/research/inspect_blend_scene.py` | 调试工具 |
| `tools/inspect_blend_materials.py` | `scripts/research/inspect_blend_materials.py` | 调试工具 |
| `tools/inspect_named_groups.py` | `scripts/research/inspect_named_groups.py` | 调试工具 |
| `tools/test_attach_official_armature.py` | `scripts/research/test_attach_official_armature.py` | 手动实验，不进自动测试 |
| `tools/test_export_one_reconstructed_mesh.py` | `scripts/research/test_export_one_reconstructed_mesh.py` | 手动实验 |
| `tools/export_reconstructed_zhuangfy.py` | `scripts/legacy/export_reconstructed_zhuangfy.py` | 旧 prototype，明确标记非基线 |

## 6. 长文件拆分方案

### 6.1 `convert_gui.py`（3860 行）

按现有自然边界拆，不改变 signal/slot 连接与页面行为：

- `settings.py`：`app_root` 发行布局逻辑迁到 `studio/paths.py`；`load_settings` / `save_settings`。
- `keymap.py`：`validate_eff_key`、`format_eff_key_display`、`resolve_default_eff_keys`、`qt_key_event_to_eff`。
- `progress.py`：`parse_progress_line`、`format_index_progress_text`、`kill_process_tree`。
- `media.py`：`make_monogram_pixmap`、`load_avatar`。
- `workers.py`：`ModInspectWorker`、`EnvProbeWorker`、`UpdateCheckWorker`、`ProcessStreamWorker`。
- `widgets/cards.py`：`StudioCard`、`StatusBadge`。
- `widgets/buttons.py`：`GoldCTAButton`。
- `widgets/hotkey.py`：`HotkeyRecorderButton`。
- `widgets/character_picker.py`：`CharacterTile`、`CharacterPickerDialog`。
- `widgets/drop_zone.py`：`DropZoneCard`。
- `log_format.py`：`_log_line_level`、`_MiniLogHighlighter`。
- `pages/workspace.py`：`WorkspacePage`。
- `pages/queue.py`：`QueuePage`。
- `pages/mod_profile.py`：`SwitchRowWidget`、`ModProfilePage`。
- `pages/deps.py`：`DependencyCard`、`DepsPage`。
- `pages/logs.py`：`LogPage`。
- `main_window.py`：`ConverterStudioWindow`。
- `main.py`：QApplication 创建与入口。

拆分后单页仍可能超过 500 行；第一阶段只追求清晰边界，不强制机械压缩到固定行数。

### 6.2 `efmi_mod_reconstruct.py`（2046 行）

这是最高风险文件。`parse_mod()` 是约 1450 行的状态机，不能一次性“重写”。采用两步：

1. **先提取纯函数/纯数据**：
   - `model.py`：dataclasses。
   - `ini_parser.py`：`parse_ini`、section 选择。
   - `expressions.py`：`eval_default_expression`、条件/别名求值。
   - `resources.py`：resource alias、`resource_path`、`read_structured`。
   - `buffers.py`：positions/texcoords/indices/normals/blend decode 与 range compaction。
   - `summary.py`：`parsed_mod_summary`、`write_summary`。
2. **再拆状态机阶段**：
   - `texture_heuristics.py`：DDS header、透明/稀疏 atlas、BaseMap/Emissive/LightMap 分类。
   - `command_parser.py`：CommandList 状态、branch stack、buffer/texture 绑定追踪。
   - `components.py`：component 归并、cross-IB/provider/consumer、slot base、skip override。
   - `visibility.py`：默认可见性、UI toggle、LOD/color conditional 解释。
   - `parser.py`：保留 `parse_mod()` 编排入口，内部调用各阶段。

每一步必须保持 `ParsedMod` 输出字段兼容；已有调用方继续只依赖 `parse_mod()`、数据类和 decode helpers。

### 6.3 `dependency_manager.py`（1343 行）

当前主体是一个巨型 `DependencyResolver`。拆分方向：

- `resolver.py`： facade，保持现有公共方法。
- `detection.py`：游戏目录、Blender、addon、AnimeStudio、native tools 检测。
- `downloads.py`：下载、hash、zip 解压、临时目录、进度回调。
- `blender.py`：Blender portable 安装/更新。
- `addon.py`：EFF_Blender addon 安装/更新。
- `animestudio.py`：AnimeStudio 安装/更新。
- `index.py`：预建索引、增量索引、导入索引进度。
- `runtime.py`：EFF runtime install/uninstall。
- `switcher.py`：EFF Mod Switcher install/uninstall/icons/config。
- `cli.py`：`_cli_main` 和 structured progress 输出。

### 6.4 `mod_library_page.py` / `mod_library_manager.py`

UI 侧：

- `cards.py`：`_ModGridCard`、图片 lightbox。
- `keybind_dialog.py`：`ModKeybindDialog`、`_HotkeyRecorderEdit`。
- `texture_dialog.py`：`TextureOptimizeDialog`、`_TexOptWorker`。
- `page.py`：页面编排、扫描/导入/激活动作。

core 侧：

- `scanner.py`：EFF library/mod scanning。
- `importer.py`：zip/7z/directory import。
- `activation.py`：activate/deactivate/delete。
- `switches.py`：KeySwitch 读写校验。
- `efmi_scan.py`：EFMI/XXMI source mod 扫描。
- `drop.py`：drag-drop 分类。

### 6.5 `export_reconstructed_efmi.py`（1041 行）

先保留一个 `entry.py` 作为 `blender --python` 入口，再拆纯职责：

- `textures.py`：DDS 支持判断、texconv、texture override。
- `materials.py`：材质 slot、material channel transfer。
- `bones.py`：donor、bone source catalog、scope skin binding。
- `switches.py`：swapkey/key switch collection、label/key 分配。
- `conditions.py`：条件表达式转换。
- `transfer.py`：author channels 迁移。
- `entry.py`：参数解析和导出编排。

### 6.6 C++ 插件

`switcher_core.h` 与 `switcher_ui.h` 先机械拆分，不改变算法：

```text
plugins/eff-mod-switcher/src/
  app/plugin_exports.cpp        # 现 eff_mod_switcher.cpp 的导出/生命周期
  core/switcher_types.h         # SwitchEntry/ModEntry/CharacterGroup/FolderInfo
  core/mod_ini_parser.{h,cpp}
  core/mod_state_store.{h,cpp}
  core/manager.{h,cpp}
  core/keyswitch_runtime.{h,cpp}
  hooks/eff_control_hook.{h,cpp}
  hotkey/eff_hotkey_bridge.{h,cpp}
  ui/overlay_window.{h,cpp}
  ui/overlay_layout.{h,cpp}
  ui/overlay_render.{h,cpp}
  ui/avatar_cache.{h,cpp}
  i18n/switcher_i18n.{h,cpp}
```

`build.bat` 改为显式编译这些 `.cpp`；`test_core.cpp` 继续覆盖 core 纯逻辑，并新增语言/角色表测试。

## 7. i18n 架构

### 7.1 catalog 格式

每个 namespace 一个目录，每种语言一个 UTF-8 JSON：

```json
{
  "locale": "zh-CN",
  "messages": {
    "app.title": "Endfield EFF Studio",
    "deps.status.ready": "全部就绪",
    "workspace.convert.finished": "转换完成（{count} 个 Mod）"
  }
}
```

规则：

- key 使用小写点分层：`domain.page.feature.meaning`。
- 占位符使用命名参数 `{count}` / `{name}`，禁止顺序拼接和 half-sentence 拼接。
- 英文需要单复数时，首批使用 `key.one` / `key.other`；中文通常只填 `key.other`。
- 所有 catalog 必须 UTF-8、无 BOM 或统一 utf-8-sig 读取；JSON 文件本身用 LF。
- key 的英文含义必须可读，禁止 `text1`、`label2` 这类无语义 key。

### 7.2 Python 运行时

新增 `studio.i18n.manager`：

```python
tr('workspace.convert.finished', count=len(mods))
```

职责：

- 解析 `system|zh-CN|en-US`。
- 加载 `locales/studio/<locale>.json`。
- 缺 key 回退并记录 warning；开发模式可暴露 missing-key 报告。
- 支持最小 plural 规则。
- 暴露 language changed signal/callback 供 GUI 刷新。

语言来源优先级：

1. 当前进程显式 `--lang` 或环境变量 `EFMI2EFF_LANG`。
2. 持久化用户设置 `settings['language']`（`system` 表示不覆盖，继续向下检测）。
3. 系统 locale。
4. `zh-CN` 兜底。

GUI 启动 CLI/dependency subprocess 时根据当前设置传递 `EFMI2EFF_LANG`；用户显式传给子进程的 `--lang` 永远优先于持久化设置。

### 7.3 进程边界与 structured progress

现有 `[PROGRESS]` JSON 事件不能直接只发已翻译文本，否则 GUI 无法按当前语言重译。协议升级为兼容格式：

```json
{
  "stage": "index",
  "name_key": "deps.index.build",
  "params": {"done": 12, "total": 100},
  "percent": 12,
  "name": "构建 Endfield 资产索引"
}
```

- `name_key` + `params` 是新消费者优先使用的字段。
- `name` 保留为旧 GUI/旧 CLI 兼容 fallback。
- 用户可见错误在边界处转换为 `(key, params)`；内部 exception/log 不强行包装。

### 7.4 翻译边界

需要翻译：

- Studio GUI 标题、菜单、按钮、状态、对话框、空状态、错误提示。
- CLI 面向用户的进度、交互确认、最终错误。
- dependency install/update 的结构化进度。
- Blender 预览插件 panel/operator/report。
- EFF Mod Switcher 游戏内 overlay 的标题、按钮、状态、分组名、提示。
- 角色显示名。

不翻译：

- INI section/key、变量名、路径、hash、component id。
- Mod 作者自己的 switch label；只翻译“未命名开关”等 fallback。
- Blender/Python/C++ 技术日志、stack trace、debug dump。
- `PROGRESS` stage 名等机器字段。

### 7.5 GUI 语言切换

分两步：

1. **首版**：设置页新增语言选择，保存后提示重启生效；所有新字符串已经走 `tr()`。
2. **增强版**：页面实现 `retranslate()`，`LanguageManager` 发变更通知，主窗口/导航/页面即时刷新。转换任务运行中或模态流程中可延迟刷新，避免破坏状态。

### 7.6 角色名统一来源

`config/characters.json` 升级到 version 3，兼容保留旧字段：

```json
{
  "id": "perlica",
  "display_name": "佩丽卡",
  "display_names": {
    "zh-CN": "佩丽卡",
    "en-US": "Perlica"
  },
  "internal": "chr_0004_pelica",
  "aliases": ["pelica", "perlica", "佩丽卡"]
}
```

- `display_name` 作为旧版兼容 fallback，至少保留一个发布周期。
- Python registry 按当前语言返回 localized display name。
- C++ `character_table.h` 不再手工维护显示名；由 `config/characters.json` 生成。
- 生成前必须先做一次 token/alias 对照审计，把 `character_table.h` 中已有但 JSON 缺失的 token（包括最长前缀匹配所需的特殊别名）合并进 JSON；生成器按 token 长度/特异性排序，保持当前 C++ 匹配语义。
- 英文角色名必须优先使用官方英文名/游戏内英文资产命名；无法确认时暂用 canonical token，并在表中标注待审，不擅自音译。

### 7.7 C++ 插件 i18n

实现方式：

1. `locales/eff-mod-switcher/<locale>.json` 是文案源。
2. `scripts/generate_switcher_i18n.py` 生成并提交：
   - `src/i18n/generated/switcher_catalog.inc`
   - `src/i18n/generated/character_table.inc`
3. `switcher_i18n` 提供 `tr(key)`、命名参数替换、语言规范化、线程安全 current locale。
4. 实现 `AP_SetLanguage(const char*)`。
5. `eff_mod_switcher.ini` 增加：

```ini
[gui]
language=auto   ; auto / zh-CN / en-US
```

语言优先级：INI 显式语言 > 宿主调用 `AP_SetLanguage` > 系统 UI locale > `zh-CN`。

这样无需在 plugin 目录复制 locale JSON，也不改变安装 DLL 的数量。CI 重新运行生成器并检查生成文件无 diff，防止源表与生成表漂移。

### 7.8 Blender 预览插件

`blender_addons/eff_preview_materials.py` 只有约 22 条中文 UI/report 文案。两种可选：

1. 使用 Blender 自带 `bpy.app.translations` 注册翻译，跟随 Blender UI 语言。
2. 使用与 Studio 相同的 JSON catalog + 轻量 `tr()`。

建议选择方案 1，因为它是独立 Blender 插件且字符串少；catalog 仍放在 `locales/blender-preview/`，由 CI 校验 key 完整性。若 Blender API 在 5.2 对注册格式有兼容问题，再退回方案 2。

### 7.9 CHANGELOG / Release notes

当前 `CHANGELOG.md` 是中文。多语言后有两个方案：

- A：单文件双语段落，Release 页面直接复用；维护简单但内容冗长。
- B：`CHANGELOG.zh-CN.md` / `CHANGELOG.en-US.md`，根 `CHANGELOG.md` 只做索引；发布页可拼接双语或默认中文。

建议先保持当前的中文单文件现状，i18n 主体落地后再在 A/B 中单独决策。实施时不要阻塞 GUI/插件改造。

## 8. 打包、CI 与兼容调整

需要同步修改的触点：

1. `packaging/build_release.ps1`
   - PyInstaller 入口改为 `tools/convert_mod.py` / `tools/convert_gui.py` shim 或直接 `studio/cli` 入口；
   - `--paths` 从 `tools` 改为仓库根或显式 package path；
   - 复制 `studio/`、`locales/`、`blender_addons/`；
   - 过渡期可继续复制薄 `tools/` shim，最终停止复制整个旧 tools 树。
2. `studio/paths.py`
   - 替代 scattered `app_root()`；
   - frozen 检测改为查找 `studio/pipeline/blender/bone_slots.py` 或 manifest。
3. `convert/deps` 子进程调用
   - 全部改为新脚本路径；
   - 环境变量传 `EFMI2EFF_LANG`。
4. `.github/workflows/check.yml`
   - py_compile 改成递归编译 `studio/`、`scripts/`、`tests/`；
   - 把 inline Python 测试迁到 `tests/`；
   - 增加 i18n key parity/placeholder 校验；
   - 增加 C++ generated include up-to-date 校验。
5. `.github/workflows/release.yml` / `nightly.yml`
   - 版本读取改为 `studio.version` 或 `python -m studio.version`。
6. `README.md`、`AGENTS.md`、`docs/conversion-pipeline.md`、`docs/efmi-input-format.md`
   - 更新命令、路径、验证三件套位置。
7. `.gitignore` / packaging规则
   - 避免把 `__pycache__`、生成 zip、临时 log 当作源码复制。
   - `blender_addons/eff_preview_materials_addon.zip` 曾作为源码副本的二进制 zip 被跟踪；Wave 5 的决策是 release build 时从 `eff_preview_materials.py` 现场生成，不再提交该 zip。

## 9. 分阶段执行计划

### Wave 0 — 安全网与基线（串行门禁）

**WP0.1 Python 测试骨架**
所有权：`tests/`、`.github/workflows/check.yml`

- 新建 `tests/`，把 CI inline 单元测试迁入文件。
- 增加 Qt offscreen GUI smoke test 文件。
- 增加 i18n 测试骨架位置。
- 不改产品代码。

**WP0.2 转换行为基线**
所有权：`tests/fixtures/`、`scripts/`，本地输入不提交

- 为 `parse_ini`、表达式求值、buffer decode、switch/key 解析建立小型合成 fixture。
- 本地用现有样例 Mod 记录 `parsed_mod_summary()` golden JSON；复杂资产只放本地 `work/`，不提交。
- 记录当前 CLI `--help`、GUI offscreen 启动、C++ `test_core` 基线。

**Wave gate**：当前 main 上测试骨架可运行，CI 绿色；不开始移动文件直到安全网存在。

### Wave 1 — 机械目录重组（基本串行）

**WP1.1 路径层前置抽象**
所有权：`tools/convert_mod.py`、`tools/convert_gui.py`、`tools/dependency_manager.py`、`packaging/build_release.ps1`

- 先引入统一 runtime path helper，集中发行包布局判断。
- 不改变目录，只减少后续移动时的散点修改。

**WP1.2 创建 `studio/` 并机械移动产品 Python 文件**
所有权：`studio/**`、薄 `tools/` shim

- 使用 `git mv` 保留历史。
- 初始尽量不拆文件，只改 import。
- `tools/convert_gui.py`、`tools/convert_mod.py`、`tools/dependency_manager.py` 变成兼容 shim。
- 内部导入全部改为 `studio.xxx` 绝对导入。

**WP1.3 研发脚本迁移**
所有权：`scripts/**`、文档

- batch/audit/research/legacy 移到 `scripts/`。
- 更新文档中的手动命令。

**WP1.4 打包与 CI 路径迁移**
所有权：`packaging/`、`.github/workflows/`

- release output 复制 `studio/` 而不是整个旧 `tools/`。
- CI 递归编译新树。
- PyInstaller onefile + offscreen GUI smoke 验证。

**Wave gate**：

- `python tools/convert_gui.py` / `python tools/convert_mod.py --help` 仍可用。
- 新入口也可用。
- release build 产物中 frozen CLI/GUI 能找到 Blender 阶段脚本。
- 未做任何有意行为变更。

### Wave 2 — Python 长文件拆分（可部分并行）

> 代码文件所有权彼此 disjoint，但本地 Blender 转换验证共用输入/输出资源，验证需要串行排队。

**WP2.A GUI 拆分**（可并行）
所有权：`studio/gui/**`

- 按第 6.1 节拆分 `convert_gui.py` 遗留逻辑。
- 不改变样式、页面顺序、signal/slot 行为。

**WP2.B EFMI parser 拆分**（高风险，独立推进）
所有权：`studio/pipeline/efmi/**`

- 先纯函数，后状态机阶段。
- 每次提取后跑 synthetic fixtures + 本地样例 golden summary。

**WP2.C dependency manager 拆分**（可并行）
所有权：`studio/deps/**`

- 保持 CLI action 和 progress JSON 兼容。

**WP2.D Mod library core/UI 拆分**（可并行）
所有权：`studio/core/mod_library/**`、`studio/gui/pages/mod_library/**`

- UI 不直接操作 INI/zip 细节，统一走 core API。

**WP2.E Blender export/pipeline 拆分**（依赖 WP2.B 的接口稳定后）
所有权：`studio/pipeline/blender/**`

- 保持 `blender --python` 文件入口兼容。
- 拆 export 前先记录导出包文件清单和关键 INI byte-level diff 基线。

**Wave gate**：

- Python 编译、单元测试、GUI smoke 全绿。
- 本地至少一个已验证样例 Mod 完整转换成功。
- 输出包的 `mod.ini`、文件清单、bone source/import/geometry 三件套审计与基线一致或差异可解释。

### Wave 3 — Python/Blender i18n 落地（基础设施串行，提取可并行）

**WP3.A i18n 基础设施**（串行前置）
所有权：`studio/i18n/**`、`locales/studio/**`、`scripts/check_i18n.py`、`tests/test_i18n.py`

- JSON schema、加载、fallback、plural、missing-key 报告。
- 设置项 `language`。
- CLI `--lang` / env 传递。
- structured progress 增加 `name_key/params` 兼容字段。

**WP3.B GUI 文案提取**（可并行，按页面拆 ownership）
所有权：`studio/gui/pages/home.py`、`workspace.py`、`queue.py` 等

- 中文原文先进入 `zh-CN.json`。
- 英文翻译随 key 同步补齐，不允许长期留空。
- 控件构造方式必要时微调，避免句子碎片拼接。

**WP3.C CLI/pipeline/deps 文案提取**（可并行）
所有权：`studio/cli/**`、`studio/pipeline/**`、`studio/deps/**`

- 用户可见 progress/error 走 key。
- 技术 log 不翻译。

**WP3.D 角色数据本地化**（可与 B/C 并行）
所有权：`config/characters.json`、`studio/core/characters.py`

- version 3 schema。
- 英文名来源审核表。
- 旧 `display_name` fallback。

**WP3.E Blender 预览插件**（可并行）
所有权：`blender_addons/eff_preview_materials.py`、`locales/blender-preview/**`

**Wave gate**：

- `zh-CN` 与 `en-US` key 集合一致，占位符一致。
- GUI offscreen 可用两种语言启动。
- CLI 两种语言输出关键进度/错误。
- 不允许出现“半个中文句子和半个英文句子拼接”的混合 UI。

### Wave 4 — C++ 插件拆分与 i18n（可与 Wave 3 部分并行）

**WP4.A C++ 机械拆分**（可提前并行）
所有权：`plugins/eff-mod-switcher/src/**` 除 i18n generated 外

- 拆 core/UI/hook/hotkey。
- `build.bat` 支持多 `.cpp`。
- 不改变 overlay 行为。

**WP4.B catalog/character 生成器**（依赖 WP3.D schema）
所有权：`scripts/generate_switcher_i18n.py`、`locales/eff-mod-switcher/**`、`src/i18n/generated/**`

- 生成 embedded catalog 和角色表。
- CI 验证生成物 up-to-date。

**WP4.C 插件运行时语言**
所有权：`plugins/eff-mod-switcher/src/i18n/**`、`app/plugin_exports.cpp`、`ui/**`、`core/**`

- 实现 `AP_SetLanguage`。
- 读取 INI `language`。
- overlay 所有硬编码文案改为 key。
- “其他 / 未分组”等动态分组名本地化。

**WP4.D 插件测试**
所有权：`plugins/eff-mod-switcher/src/test_core.cpp`、`build.bat`

- 增加语言规范化、fallback、placeholder、角色显示名、INI language priority 测试。
- 保持现有核心断言不回归；首轮基线为 45 条，补齐语言/角色测试后的验收基线为 57 条。

**Wave gate**：

- `build.bat` 编译并运行全部 C++ 测试。
- preview executable 能显示两种语言的关键界面。
- DLL 安装仍只复制 DLL/icons，不新增运行时 locale 文件依赖。

### Wave 5 — 集成、文档与清理（串行收尾）

**WP5.1 发布包验收**
所有权：`packaging/`、`.github/workflows/release.yml`、`nightly.yml`

- 完整 build release。
- 在 clean temp 目录运行 frozen Studio/CLI smoke。
- 验证 release zip 中包含必要 runtime scripts/locales，且不包含旧扁平 tools 全量源码。

**WP5.2 文档同步**
所有权：`README.md`、`AGENTS.md`、`docs/conversion-pipeline.md`、`docs/efmi-input-format.md`

- 更新所有入口命令。
- 更新验证三件套路径。
- 记录 i18n 贡献规则和 key 命名规则。

**WP5.3 兼容 shim 退役决策**
所有权：`tools/`

- 至少保留一个正式版本。
- 下次 major/minor 版本再决定是否删除 shim。
- 删除前单独确认，因为用户可能已有脚本依赖旧命令。

**WP5.4 杂项清理**
所有权：根目录、binary artifacts

- `blender_addons/eff_preview_materials_addon.zip` 改为 release build 现场生成；已跟踪副本经确认后移除。
- 根目录误生成构建日志 `pluginseff-mod-switcherbuild_output.log` 经确认后移除。
- 后续删除任何历史文件仍需单独确认，不在重构中顺手删除。

## 10. 每阶段验证命令基线

具体路径会随 Wave 1 更新，但验证类型保持不变：

```powershell
python -m compileall studio scripts tests
python -m unittest discover -s tests
python tools/convert_mod.py --help
python tools/convert_gui.py  # 或 CI 中 Qt offscreen smoke
plugins\eff-mod-switcher\build.bat
python scripts/check_i18n.py
python scripts/generate_switcher_i18n.py --check
```

涉及骨骼、vertex group、buffer、坐标转换、bone_sources 的拆分或无意行为漂移时，继续跑现有三件套：

```powershell
blender -b -noaudio --python <exported_bone_sources_audit> -- <slot_map> <package_dir> <report_json>
blender -b -noaudio --python <verify_import> -- <package_dir> <report_json>
blender -b -noaudio --python <import_geometry_audit> -- <package_dir> <report_json>
```

## 11. 风险与缓解

1. **`parse_mod()` 拆分导致隐形语义回归**
   缓解：先纯函数提取；合成 fixture + 本地 golden summary；每次只移动一个阶段。

2. **Blender 脚本路径/发行包路径漏改**
   缓解：Wave 1 集中处理；release build 后在 clean temp 目录做 frozen smoke。

3. **i18n 提取造成句子碎片化**
   缓解：按完整语义 key 提取；允许为不同语言调整语序，禁用字符串拼接翻译。

4. **角色英文名不准确**
   缓解：只采用官方/游戏资产可验证名称；无法确认的标为待审，不伪造翻译。

5. **C++ overlay 字体/截断问题**
   缓解：preview executable 加两种语言的布局 smoke；长英文按宽度截断/换行规则单独测试。

6. **上游 `AP_SetLanguage` 语义将来变化**
   缓解：插件侧按 API contract 实现，宿主不调用时仍有 INI/system fallback；不修改上游 submodule。

7. **兼容 shim 长期残留**
   缓解：明确只保留一个发布周期，并在 release notes 中公告迁移。

## 12. 需要评审确认的开放问题

1. 首发语言是否确认只做 `zh-CN` + `en-US`？
   计划默认：是。

2. 语言切换是否必须立即生效？
   计划默认：首版重启生效，随后增强为即时刷新。

3. 英文角色名来源：是否接受先用官方英文/资产 canonical token，逐个审核？
   计划默认：接受，不擅自音译。

4. CHANGELOG/发布页是否要多语言？
   计划默认：本轮保持中文 `CHANGELOG.md`，后续单独决策。

5. 旧 `tools/` shim 的退役节奏：下一个版本删除，还是长期保留？
   计划默认：至少保留一个正式版本，之后单独公告。

## 13. 建议的执行顺序摘要

```text
Wave 0  测试安全网（串行）
  ↓
Wave 1  机械目录重组 + 打包/CI 路径迁移（串行）
  ↓
Wave 2  Python 长文件拆分（A/C/D 可并行，B 高风险独立，E 在 B 后）
  ↓
Wave 3  Python/Blender i18n（基础设施串行，页面/管线提取并行）
  ↺ Wave 4  C++ 插件拆分与 i18n 可与 Wave 3 部分并行
  ↓
Wave 5  发布包验收、文档同步、shim/artifact 清理
```

关键原则：先移动、再拆分、再翻译；每一步都能独立回滚，不让“目录重组”和“行为修复/翻译改写”混在同一个不可审查的大 diff 里。
