# EFMI/XXMI → EFF Format 3 当前转换流程

本文只记录当前已验证、仍在使用的流程。旧 prototype、错误 physics 包和中间实验不再作为事实来源。

## 1. 输入

每个角色需要：

- EFMI/XXMI mod 目录：INI、`Buffers/`、`Textures/`；
- 官方 EFF 角色包：`inputs/eff-character-sources/chr_*.eff`；
- 已安装 EFF Blender addon。

当前样例：

- 梨诺：`inputs/efmi-mods/梨诺-*` + `chr_0035_梨诺_postmodel.eff`
- 庄方宜：`inputs/efmi-mods/zhuangfangyi-summer-1.1` + `chr_0030_zhuangfy_postmodel.eff`

## 2. INI 语义

`tools/efmi_mod_reconstruct.py` 解析角色 INI。关键事实：

- Component 可有多条 `drawindexed count,first,instance`；
- `match_index_count` 是官方 mesh 匹配特征，不是该 Component 全部 draw 的总 index 数；
- `global $draw_* = 1` 只是初值，默认可见性必须由 `CommandListProcessToggles` 等命令重新计算；
- 嵌套 CommandList 也要展开，否则会漏 draw；
- 被 EFMI 拦截但没有重绘的 Component 应输出 `handling=skip`，不能凭空保留官方 mesh；
- `$swapkey*=1/2` 等替代变体默认不导出，当前只导出默认状态。

## 3. Buffer 和几何重建

已验证：

- IB 可为 `R32_UINT` 或 `R16_UINT`，必须按 resource format 解码；
- 每条 draw 从 `ib[first:first+count]` 提取 compact vertex set；
- EFMI buffer 的 position/normal 已是游戏 Unity 左手系；导入 Blender 时必须做 X 镜像，导出后才会和官方 `.mesh` 对齐；
- UV 需要按 Blender/EFF 方向翻转 `v = 1 - v`；
- Blender 5.2 已移除 `mesh.create_normals_split()`；custom normals 必须用 `mesh.normals_split_custom_set_from_vertices()` 写入。

如果 custom normals 写入失败，Blender 会退化为面法线/自动法线，EFF exporter 会把三角形 corner 全部拆成独立顶点，游戏里表现为硬边、低模四边形。庄方宜脸部修复前导出约 11538 顶点，修复后约 2263 顶点。

## 4. merged skeleton 和 bone_sources

关键事实：

- EFMI merged skeleton 是全局槽位表；
- `BLENDINDICES` 已是 merged-skeleton 全局 slot，不应再按 Component offset 二次偏移；
- 骨骼路径可能重名，vertex group 必须保留 slot 元数据；
- 一个顶点组只能使用该 slot 所属 Component 的官方 mesh donor；
- 上游 EFF exporter 默认会合并共享骨架上的所有 donor，`tools/export_reconstructed_efmi.py` 已按对象 scope catalog 并清理 skin cache。

缺少这组修正时，离线 rest pose 可能正常，但游戏内姿态变化会出现放射状拉丝、手腿扭曲和脸部错位。

## 5. 材质和贴图

`--efmi-materials` 启用当前材质链路：

- 每个 draw 的 polygon `material_index` 使用命中的官方 submesh/material slot，不能统一写 0；
- `Diffuse → _BaseMap`；
- `NormalMap → _BumpMap`；无 `_BumpMap` 的 hair 类材质才尝试 `_SplitNormalMap`；
- `LightMap → _MetallicGlossMap`，这是当前近似；
- EFMI DDS 直接传给上游 exporter，干净 DDS 会字节级 passthrough；
- 没有自定义贴图的 Component 不强行克隆材质，继续继承官方 target material。

## 6. EFMITTL 透明布料

庄方宜 `.005/.007` 已确认使用 diffuse alpha 作为 opacity mask：`mask_channel=3`，全局 alpha=1。原效果不是“空气”，而是明亮半透明薄纱。

已验证的正确近似：

1. 不拿不透明布料材质手改透明状态；
2. 用 `--ttl-material-token <official_mesh_token>` 指定游戏内现成透明 mesh/material 作为 donor；
3. 庄方宜使用 `S_actor_zhuangfy_cloth_02_lod0`，因此 TTL draw 克隆 `M_actor_zhuangfy_cloth_02`；
4. 再覆盖 EFMI diffuse/normal/lightmap；
5. 多层透明网格必须分渲染队列，否则会互相溶解/发灰。

`M_actor_zhuangfy_cloth_02` 相比不透明 `cloth_01` 不只是 BlendMode 不同，还包含 `_Specular=0`、`_ZTest=4`、`_MVSrcBlend=3/_MVDstBlend=6` 等隐藏差异。v6e 实机已确认该路线有效。

当前队列规则：

- TTL draw 按 `(component, draw first, draw count)` 排序；
- 第 1 层：`render_queue=3001`、`_characterRenderQueue=2001`；
- 第 2 层：`render_queue=3002`、`_characterRenderQueue=2002`；
- 庄方宜 `.005` 上衣为第 1 层，`.007` 裙摆为第 2 层。

EFMITTL 原本还会按正/背面分层捕获并排序；当前 EFF 单 pass 材质不能完全复现这一行为，但 v6e 已达到当前可接受效果。

## 7. 导出和安装

通用导出脚本：

```powershell
blender -b <conversion.blend> -noaudio --python tools/export_reconstructed_efmi.py -- `
  <bone_slot_map.json> <output_dir> --report <report.json> --lods 0 --efmi-materials
```

庄方宜透明布料额外使用：

```text
--ttl-transparent --ttl-material-token S_actor_zhuangfy_cloth_02_lod0
```

游戏安装固定名：

```text
plugin\mods\梨诺-efmi-static-test
plugin\mods\zhuangfangyi-efmi-static-test
```

旧包应移到 `plugin\disabled_mods\`；不要放 `plugin\mods\_disabled`，EFF 仍会扫描。

## 8. 验证策略

当前几何/骨骼/材质主线已稳定。按用户要求，普通迭代默认不再强制三项审计。只有以下情况再按需运行：

- 修改骨骼、vertex group、buffer 解码或坐标转换；
- 修改 exporter 的 mesh/bone_sources 结构；
- 游戏内出现新变形、拉丝或坏权重；
- 新角色首次接入。

可选审计脚本仍是：

```text
tools/audit_exported_bone_sources.py
tools/verify_eff_import.py
tools/audit_eff_import_geometry.py
```

## 9. 当前未实现

- EFMI key toggle / OutfitMenu 完整换装；
- `$swapkey*` 替代变体导出和运行时切换；
- clothcolor/underwearcolor 颜色变体；
- physics；
- 全部 LOD 强制替换为 LOD0；当前只替换 LOD0，远处切回官方模型是已知行为。
