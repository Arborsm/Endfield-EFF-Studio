# 样例当前状态

本文只记录当前有效包和已验证结果。历史 prototype、中间实验和已删除导出不再作为状态依据。

## 梨诺

### 当前包

```text
outputs/exports/梨诺-efmi-static-test-v6-normals
plugin\mods\梨诺-efmi-static-test
```

### 已验证

- 坐标手性修复后，严重手腿/脸部变形和枝条状物理链已消失；
- custom normals 修复后，腿部/皮肤硬边低模感已消失；
- face 主 draw 导出顶点数与 EFMI compact 顶点数一致；
- 材质贴图链路已恢复到可接受状态，用户实机确认“另外一个已经好了”。

### 尚未接入/未验证

- `$swapkey*` / 颜色变体；
- physics；
- LOD0 强制发布到全部 LOD；通用导出器已支持，但梨诺配置尚未接入。

## 庄方宜 Summer Collection 1.1

### 当前包

```text
outputs/exports/zhuangfangyi-efmi-lod-debug2
plugin\mods\zhuangfangyi-efmi-static-test
```

当前安装包是 full-feature 实验包：静态材质、`$swapkey*` 部件切换、`$clothcolor`/`$underwearcolor` 颜色切换，以及 LOD0 几何发布到 lod0/1/2/3。

### 当前导出内容

- 21 个基础/部件替换 mesh Part；
- 26 个颜色变体 mesh Part，总计 47 个 authored mesh；
- 14 个 Texture resource，包括 clothcolor 3 档和 underwearcolor 6 档 diffuse；
- C2 hairshadow、C8 cloth_02 输出隐藏替换；
- `.005/.013` 透明上衣共享 `render_queue=3001`、`_characterRenderQueue=2001`；
- `.007` 纱裙使用 `render_queue=3002`、`_characterRenderQueue=2002`；
- Format 3 lod0 replacement 内写入 `lod.1/2/3` target。

### 已验证

- 坐标手性修复后，严重变形消失；
- custom normals 修复后，硬边低模感消失；
- 透明泳衣外套 v6e 实机效果已被用户确认可用；
- v8b 离线导出验证：颜色 Part 同时受原 `$swapkey*` 与颜色 switch 控制，例如 `($switch_7 == 0) && ($switch_11 == 1)`；
- full-lod 导出离线验证：`lod.1/2/3.path/asset/bundle` 已写入；
- `bpy-module` backend 已能完整导出同结构包；
- `--physics inherit` 离线链路已跑通，能写出 `[ResourcePhysics]`；`.007` 纱裙部分权重可转移到官方 `clothes_base_*` 链，roundtrip 能实例化 `MC_ClothL/R`。该 physics 实验不在当前 full-lod 安装包内。

### 按键映射

| 功能 | 键 |
|---|---|
| swapkey0 | Ctrl+5 |
| swapkey1 | Ctrl+6 |
| swapkey2 | Ctrl+7 |
| swapkey3，3 状态 | Alt+7 |
| swapkey4 | Ctrl+8 |
| swapkey5，3 状态 | Alt+5 |
| swapkey6，3 状态 | Alt+6 |
| swapkey7，3 状态 | Alt+8 |
| swapkey8 | Ctrl+9 |
| swapkey9，原 Ctrl+] | F4 |
| swapkey10，原 Ctrl+[ | F5 |
| clothcolor | Ctrl+I |
| underwearcolor | Ctrl+L |

`Ctrl+[` / `Ctrl+]` 不在当前 EFF key 词表中，因此落到 F4/F5。

### 尚未完成/限制

- Format 3 没有独立 OutfitMenu section；当前只能提供 key switch label，不能做 EFMI 那种完整菜单分组/文案结构。
- 新衣服布料链的碰撞体和复杂布料 authoring 仍是高级手工调优项；默认 `physics` 关闭。
- full-feature 包的实机按键/颜色/LOD/物理表现尚未由用户逐项确认。

## Last Rite Curtain Bikini v2

### 当前离线验证包

```text
outputs/exports/lastrite-curtain-bikini-test
```

### 已验证

- 角色：`chr_0026_lastrite`；官方 source 可由 AnimeStudio 生成；
- 几何重建 22 个 draw object / 64054 triangles，无 warning；
- component4 借用 component0 body buffer 的跨组件 draw 已支持；
- `CustomShaderTransparency*` 外部 command list 的几何已提取；
- EFF 导出 22 个 mesh，约 60.3MB；
- `$part_*` 生成 4 组 key switch；原符号键不被 EFF key 词表接受，映射为 F4–F7；
- 官方 importer roundtrip 通过；bone_sources 491 个 checked group 0 mismatch；几何/权重审计 0 异常。

### 限制

- `CustomShaderTransparency` 的 blend factor/半透明 render 语义未完整复刻；当前几何保留，但材质仍接近普通 donor 材质；
- component4 迁移 body draw 的 LightMap 因 donor material 没有 `_MetallicGlossMap` 被跳过一次；
- 未做实机目视确认；physics 关闭。

## Xaihi Snowflower Bikini EFMITTL

### 当前离线验证包

```text
outputs/exports/xaihi-snowflower-bikini-test
```

### 已验证

- 角色：`chr_0011_seraph`；官方 source 可由 AnimeStudio 生成；
- EFMI 1.46 `$\EFMITTL\first/count + run CommandList\EFMITTL\Draw` 已支持；
- 几何重建 23 个 draw object / 86107 triangles；
- EFF 导出 23 个 mesh，约 59.7MB；
- `$part_0`/`$part_11` 生成 2 组 key switch；原符号键映射为 F4/F5；
- 3 个 TTL draw 使用透明材质近似导出；
- 官方 importer roundtrip 通过；bone_sources 340 个 checked group 0 mismatch；几何/权重审计 0 异常。

### 限制

- TTL alpha、mask channel、lit/unlit 双 pass 和精确 render queue 未完整复刻；报告保留 `TTL transparent material approximation applied`；
- 1 个 Mask 没有已证明的 EFF 槽位，跳过；
- 未做实机目视确认；physics 关闭。

## Ardelia 小羊-校园 JK

### 当前离线验证包

```text
outputs/exports/ardelia-campus-jk-test
```

### 已验证

- 角色：`chr_0025_ardelia`；官方 source 可由 AnimeStudio 生成；
- 高质量 fur official mesh `S_actor_ardelia_fur_01_lod0_20.mesh` 已纳入 slot 匹配，component12/13 正确识别为其两个 submesh；
- `count=3` 退化 draw 按隐藏原组件处理，不作为可见几何导出；
- 几何重建 26 个 draw object / 266906 triangles；
- EFF 静态导出 25 个 mesh，约 336.9MB；
- `$swapkey2`–`$swapkey15` 生成 14 组部件 key switch；
- 官方 importer roundtrip 通过；bone_sources 520 个 checked group 0 mismatch；几何/权重审计 0 异常。

### 限制

- 这是静态转换：XXMI `res/*.hlsl`、compute colorize/lightmap、取色器菜单和动态换色 UI 不会进入 EFF；
- silk/whitebase 自定义 shader 差异不复刻；默认使用 whitebase 静态外观；
- FXMap 没有已证明的 EFF 槽位，16 处跳过；1 个 face NormalMap 因 donor 无 normal slot 跳过；
- `$swapkey1` 带 `ps == 1718.1` 复合条件，未作为 key switch 导出；`$swapkey16/17` 属于颜色/ shader 状态，不是当前 mesh-part switch；
- 未做实机目视确认；physics 关闭。

## 当前优先级

1. 完成 CLI 自动依赖、source 自动生成和发行包验证；
2. 需要新角色时先补角色 config，再用 `tools/convert_mod.py --audit` 一键转换并通过 Blender 三件套审查；
3. physics 只在明确需要时用 `--physics inherit` 并针对角色配置 `cloth_weight_transfer`。

## 实机测试回归修复记录（2026-11-27）

针对 37 包测试库首批实机反馈的 4 类异常，已完成根因定位、通用管线修复，并用 `--audit` 完整跑通 Blender 三件套（`audit_exported_bone_sources` + `verify_eff_import` + `audit_eff_import_geometry`）复验 13/13 通过（0 error / 0 warning / 0 bone mismatch）：

- **`zhuang_fangyi_noctilucentmaid_free_v11_SFW-217F1D-eff`（裙摆/袖子炸模 + 身体贴图错位）**：根因是 `efmi_mod_reconstruct.py` 把 `if $lod_level == 0` 误判为次级 LOD 分支，导致同一 CommandList 内跨组件切换 `ib` 后 `vb0/vb1/vb2` 停留在原组件引发 IB/VB 错配。已修复为仅跳过非 LOD0 分支，并在几何审计中新增超长畸变边（`>0.85m`）拦截。重导复验 `meshes=37, tex=17, bones_checked=321, mismatches=0`。
- **`ZhuangFangyi_RadialGUI`（`2DC3AE`）及其他 7 个 0 贴图包**：根因是未追踪辅助贴图 CommandList（`ps-t*->Format`、资源别名、`[TextureOverride_Texture*]` 组件映射）及 DDS 头格式探测。修复后 `2DC3AE` 恢复 11 张贴图、`87BDBB` 恢复 11 张贴图、`223095` 恢复 15 张贴图、`E662E9` 恢复 16 张贴图等，全部通过三件套审查。
- **`last_rite_siris_hair&tail_toggle-1E3CE7-eff`（自定义发型刘海透明穿透 + 漏隐藏原皮部件）**：修复自定义头发克隆材质关闭 `_DrawUnderBrow=0`（避免官方 `_HairBrowMask` 在自定义 UV 上令眉毛/额头穿透刘海）、修复 Raw XXMI `if` 分支贴图作用域防止泄漏到原皮头发、为同开关原皮头发补回配对 `material_slot=1`（`hairt_01`），并吸收同目录 `IBSkip.ini` 隐藏 `cloth_02`/`cloth_05`。复验 `meshes=13, tex=7, bones_checked=273, mismatches=0`。
- **`Ardelia-Summer Flower`（`87BDBB`）与 `mod-A537D9-eff`（EFF 整包拒载）**：`eff_log.txt` 实锤 `[DEMAND-F10-MOD-SKIP] reason=Mod shortcut overlaps a global shortcut: KeySwitch12`，因回退键池顺序分配了 `F9`/`F10` 与 EFF 全局重载键冲突。已禁止全局保留键并改用安全回退键池，全库 0 热键冲突。

## 2026-11-27 全量重转验证

**根因修复**：新版 XXMI/EFMI 工具导出的 mod.ini 使用简写 `format = R32_UINT`（无 `DXGI_FORMAT_` 前缀）+ `stride = 4`（单索引字节宽），`decode_indices` 的硬编码比较全部落空后尺寸启发式撞车，IB 按 uint16 误读——索引与 0 交替排列，一半三角形退化被过滤、剩余乱连接形成跨越包围盒的超长边。这是测试集批量炸模/拉丝的核心根因（莱万汀 2DD045 实证：源数据最大边 0.063m 完全健康，导出却 1491 条 >0.85m 边）。

**全量重转结果**：mod_library 41/41 包用修复后管线重转并覆盖安装（`tools/batch_reconvert.py`，hash 后缀映射 d3dx-Endfield 压缩包自动解压）。

- 39/41 审计完全干净（bone_sources 全对、导入 FINISHED、几何 0 异常）
- `mod-21336E`（洁尔佩塔）贴图恢复导出（10 张），黑脸问题待实机确认
- 残余已知问题 2 包贴图 0 导出：`mod-48EDE2`（移植版，贴图经 `ResourceNativePS*` 快照+条件替换的复杂绑定）、`Typhoeus OG GUI`——绑定语义未覆盖，mesh/骨骼正常

待用户实机逐包验证四类症状（拉丝/贴图错位/静止炸模/原皮穿透）是否消除。

## 2026-11-27 晚间批量回归（第二轮根因修复）

### 已修复并实机确认
- **眼睛/眉毛消失**（全测试集影响）：EFMIv1 刚性部件 stride=4 blend（u32index-rigid）
  不支持导致 iris mesh 丢弃 + cpu_posed 部件（`draw = from_caller`）被误当隐藏处理。
  实机确认：1548EA 弹弓比基尼眼睛眉毛已回归（用户截图验证）。
- **炸模揉团**（前一轮已修）：R32_UINT 简写 IB 宽度误读，实机确认 mesh 几何正常。

### 已修复待实机验证
- **洛茜 Rossi writing 只剩头**：shape key 池化缓冲 `Pool_ShapeKeyedPositionsRW`
  bind 解析缺失导致 body 组件全部 draw 重建失败被误隐藏，叠加衣服 mesh 挂 hood=1
  开关。vb0/vb3 键缺失或 Pool 引用时回退 `Resource_ComponentN_VB0`（bind pose 正确，
  writing 变形效果属 EFF blendshape 后续增强）。离线验证：C3 全系列 14 个条件变体
  重建成功、body 回归、warnings 归零、安装包 27 mesh 含 body+hood=0 衣服。

### 调查中
- **Twin Flames 2DD045 姿态扭曲**：静态证据链全部排除（IB/blend stride12 解码验证
  权重和精确 1.0 索引界内/slotmap 匹配/groups 无重分配/0 mismatch）。核心结构差异
  =唯一 gpu_posed=1 包。需离线姿势模拟分离"转换数据 vs EFF 运行时驱动"责任层。
  注意其名为"EFMI修复测试版"，mod 本身或为半成品。
- **贴图错乱**：mod-E662E9 裤面粉色方块、1548EA 嘴部黑色横条（后者可能为 mod
  自带 KeyPart 可切换部件，待用户确认）。疑似 emission/mask 槽绑定错位，未查。
- **mod-48EDE2/Typhoeus OG GUI 0 贴图**：ResourceNativePS 快照绑定语义未覆盖。
- **Emerald Wonderland 408C9F 转换失败**：材质槽 `_BaseMap` 在官方原生材质不存在。

