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
2. 需要新角色时先补角色 config，再用 `tools/convert_mod.py` 一键转换；
3. physics 只在明确需要时用 `--physics inherit` 并针对角色配置 `cloth_weight_transfer`。
