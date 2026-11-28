# Agent Notes

## 工作原则

- 本项目是 EFMI/XXMI → EFF 转换研究仓库；所有推断都要用输入文件、上游源码或离线审计报告验证。
- 不把历史导出结果当成可信基线。渲染异常必须逐层拆分：INI 语义、index/vertex buffer、vertex group、merged skeleton、EFF `bone_sources`、材质/贴图、physics。
- 不删除历史 baseline；需要换包时优先移动到 `plugin\disabled_mods\`，不要放在 `plugin\mods` 的子目录里。

## 环境

- Python：3.13.x。
- 首选 Blender：`C:/Program Files/Blender Foundation/Blender 5.2/blender.exe`（5.2.5 LTS）。
- 备选 Blender：`E:/Software/Blender/blender.exe`（3.6.20），不作为当前验证基准。
- 上游 EFF Blender addon 参考源码：`reference/upstream/EFF-blender/eiem_blender_addon.py`；实际运行/验证使用 Blender 已安装的 `C:\Users\26537\AppData\Roaming\Blender Foundation\Blender\5.2\scripts\addons\EFF_Blender\`，二者版本可能不同，行为以安装版实测为准。
- AnimeStudio：`reference/AnimeStudio_v1.9.7_net10.0-windows/AnimeStudio.GUI.exe`。
- CLI 现在可自动解析/下载 Blender 5.2.5 portable、EFF_Blender addon、AnimeStudio 和 EFF shared native tools；下载缓存和索引在 `dependencies/`，不提交。
- `bpy-module` backend 已在项目 `.venv` 中验证可完整导出；发行 CLI 默认仍用外部 `blender.exe`。

## Git 和内容边界

- `inputs/`、`outputs/`、`work/` 都是本地资料/生成物，不提交；取消跟踪时只动 git index，不删除本地文件。
- `reference/upstream/*` 是 submodule；除非任务明确要改上游，否则只读。
- `studio/` 是产品运行时代码；`tools/` 只保留 `convert_gui.py`、`convert_mod.py`、`dependency_manager.py` 三个兼容 shim，新功能不要写回 `tools/`。

## 当前可信结论

- `studio/pipeline/efmi/parser.py` 支持 `mod.ini`/角色专用 INI、`ref Resource_*` 绑定，以及 `R16_UINT`/`R32_UINT` index buffer。
- EFMI merged skeleton 是全局槽位表；顶点组可能引用其他 Component palette 段的骨骼，导出 donor 必须按原始 slot 所属 Component 限定。
- EFF exporter 默认会把共享骨架上所有 Mesh 的 `bone_source_candidates` 合并；这是 梨诺 运行时拉丝的已定位候选根因。`studio/pipeline/blender/export/entry.py` 已按对象 scope catalog 并清理 skin cache。
- `studio/pipeline/blender/bone_names.py` 会写 `efmi_vertex_group_bone_slots_json` 和 `efmi_vertex_group_bone_components_json`；这组元数据是后续审计所必需。
- `plugin\mods\_disabled` 不是可靠禁用目录；EFF 仍会扫描。禁用包应移到 `plugin\disabled_mods\`。
- Blender 5.2 已移除 `mesh.create_normals_split()`；EFMI custom normals 必须用 `normals_split_custom_set_from_vertices()` 写入。写入失败会导致 exporter 按 corner 全部拆点，游戏里表现为硬边/低模四边形。

## 样例状态

- 梨诺：当前测试包 `plugin\mods\梨诺-efmi-static-test` 已从 `outputs/exports/梨诺-efmi-static-test-v6-normals` 安装。离线 bone_sources/importer/geometry/INI 审计通过，材质实机已被用户确认可用。
- 庄方宜：当前测试包 `plugin\mods\zhuangfangyi-efmi-static-test` 已从 `outputs/exports/zhuangfangyi-efmi-lod-debug2` 安装，包含静态材质、`$swapkey*`、颜色变体和 LOD0-for-all-LOD。详细状态以 `docs/sample-status.md` 为准。
- `scripts/legacy/export_reconstructed_zhuangfy.py` 是庄方宜旧 prototype，包含 switch/material 实验；新工作优先用通用链路，不要把它当成格式事实来源。

## 验证要求

常规 Python/i18n 重构的最小门禁：

```powershell
python -m compileall -q studio scripts tests tools
python -m unittest discover -s tests -v
python scripts/check_i18n.py
python scripts/generate_switcher_i18n.py --check
python scripts/generate_blender_preview_i18n.py --check
```

修改 C++ 插件时运行 `cmd /c plugins\eff-mod-switcher\build.bat`；该脚本会编译 DLL/preview/test_core 并执行离线核心回归。普通参数/编排迭代不强制每次跑完整三件套；但修改骨骼、vertex group、buffer 解码、坐标转换、mesh/bone_sources 结构，或新角色首次接入时，应按需运行：

```powershell
blender -b -noaudio --python studio/pipeline/blender/audits/exported_bone_sources.py -- <slot_map> <package_dir> <report_json>
blender -b -noaudio --python studio/pipeline/blender/audits/verify_import.py -- <package_dir> <report_json>
blender -b -noaudio --python studio/pipeline/blender/audits/import_geometry.py -- <package_dir> <report_json>
```

注意：`audit_exported_bone_sources.py` 需要在已导入官方包并挂骨架的 conversion `.blend` 场景里运行；另外两个脚本用普通 `blender -b` 空场景启动。不要加 `--factory-startup`，它会卸掉 EFF importer operator。

## 文档维护

- 改管线行为时同步更新 `docs/conversion-pipeline.md`。
- 改输入解析假设时同步更新 `docs/efmi-input-format.md`。
- 游戏内测试结果同步更新 `docs/sample-status.md`。
