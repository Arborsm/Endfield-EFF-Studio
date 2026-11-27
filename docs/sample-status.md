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

## 当前优先级

1. 完成 CLI 自动依赖、source 自动生成和发行包验证；
2. 需要新角色时先补角色 config，再用 `tools/convert_mod.py` 一键转换；
3. physics 只在明确需要时用 `--physics inherit` 并针对角色配置 `cloth_weight_transfer`。
