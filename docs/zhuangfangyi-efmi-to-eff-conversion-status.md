# 庄方宜 Summer Collection 1.1 转换状态

本文记录当前通用链路下的庄方宜样例事实。旧 `scripts/legacy/export_reconstructed_zhuangfy.py` prototype 及 `zhuangfangyi-uvfix-transparent*` 导出已不是基线。路径和资产名中的 `zhuangfangyi` 是实际文件名，保留原拼写。

## 输入与当前包

- EFMI mod：`inputs/efmi-mods/zhuangfangyi-summer-1.1`
- 官方 EFF：`inputs/eff-character-sources/chr_0030_zhuangfy_postmodel.eff`
- 当前导出：`outputs/exports/zhuangfangyi-efmi-static-test-v6e-cloth02queue`
- 当前安装：`plugin\mods\zhuangfangyi-efmi-static-test`

## Component → 官方目标

| Component | 官方目标 | 当前处理 |
|---|---|---|
| C0 `0f9e1087` | `S_actor_zhuangfy_cloth_01_lod0` | 默认 draw 重绘 |
| C1 `6af95e58` | `S_actor_zhuangfy_hair_01_lod0` | 重绘 |
| C2 | `hairshadow_01_lod0` | 拦截但不重绘，`handling=skip` |
| C3 `bdc966a9` | `S_actor_zhuangfy_face_01_lod0` | 重绘 |
| C4 `fe47dc61` | `S_actor_zhuangfy_body_01_lod0` | 重绘 |
| C5 `59f6bc2f` | `S_actor_zhuangfy_brow_01_lod0` | 重绘 |
| C6 `0d2ddddc` | `S_actor_zhuangfy_iris_01_lod0` | 重绘 |
| C7 `de17b5d3` | `S_actor_zhuangfy_eyeshadow_01_lod0` | 重绘 |
| C8 | `S_actor_zhuangfy_cloth_02_lod0` | 拦截但不重绘；其材质作为透明 donor |

## 关键 draw

| draw | 条件 | 三角形 | 语义 |
|---|---:|---:|---|
| `.005` | `swapkey3=0` | 28209 | 上半身薄纱上衣，EFMITTL |
| `.006` | `swapkey5=0` | 14518 | 默认 bra/内衣件 |
| `.007` | `swapkey4=0` | 9855 | 腰臀纱裙/围纱，EFMITTL |
| `.008` | `swapkey7=0` | 18624 | 裙摆/布件 |
| `.009` | `swapkey6=0` | 6390 | 默认 panties/内衣件 |

`.005` 对应原始 `drawindexed = 84627,34824,0`；`.007` 对应 `drawindexed = 29565,163005,0`。

## 已验证修复

### 坐标手性

EFMI buffer position/normal 已是游戏 Unity 左手系。进入 Blender 必须做 X 镜像；否则导出后左右骨骼反绑，表现为手腿扭曲、脸部变形和枝条状物理链。

### custom normals

Blender 5.2 移除 `mesh.create_normals_split()`。旧脚本静默失败导致 custom normals 丢失，exporter 将 corner 全部拆点，脸部导出约 11538 顶点并呈硬边低模感。v6 改用 `normals_split_custom_set_from_vertices()` 后脸部约 2263 顶点，实机硬边问题消失。

### 透明薄纱

EFMITTL 使用 diffuse alpha 作为 opacity mask：`mask_channel=3`，全局 alpha=1。默认贴图在 TTL 区域多为 0.31–0.5 alpha，本来就是可见半透明薄纱。

v6e 最终路线：

- `.005/.007` 克隆官方透明材质 `M_actor_zhuangfy_cloth_02`；
- 覆盖 EFMI `Diffuse/NormalMap/LightMap` 到 `_BaseMap/_BumpMap/_MetallicGlossMap`；
- `.005` 队列 `render_queue=3001`、`_characterRenderQueue=2001`；
- `.007` 队列 `render_queue=3002`、`_characterRenderQueue=2002`。

用户实机确认 v6e 透明效果可用。

## 尚未实现的切换

原说明图列出：

- Alt+5 bra variant；
- Alt+6 panties variant；
- Alt+7 cloth variant；
- Alt+8 shoes variant；
- Ctrl+5 tail；
- Ctrl+6 headwear；
- Ctrl+7 horn；
- Ctrl+8 skirt；
- Ctrl+9 strap；
- Ctrl+] necklet；
- Ctrl+[ handwear；
- Ctrl+I clothcolor；
- Ctrl+L underwearcolor。

v8b 已导出 `$swapkey*` 替代变体和 `$clothcolor/$underwearcolor` 颜色变体。`ctrl [`/`ctrl ]` 因 EFF key 词表限制退到 F4/F5。颜色实现采用复制 mesh Part + visibility AND，包体约 584MB。physics 已有实验链但新衣服布料链仍需重新绑骨；全部 LOD 替换尚未实现。
