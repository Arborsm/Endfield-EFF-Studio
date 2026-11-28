# nahida-desktop 差异清单与对齐计划

来源：`work/research/nahida-desktop/`（GPL-3.0，myparsleycat/nahida-desktop，2026-11-28 前后快照）。
本项目为 AGPL-3.0，与 GPL-3.0 兼容；移植时保留出处注释。格式事实（字节布局、编码方式）本身不受版权限制，算法实现按事实重写为 Python。

nahida 的模型查看器是对 3DMigoto/EFMI 加载语义的完整 Go 重实现（约 8.6 万行），
含 D3D11 渲染、五游戏卡通着色、EFMI 计算着色器蒙皮的精确逆向。

**2026-11-29 重要修正**：逐项核对后发现，nahida 逆向成果的大部分在本仓库
解包数据（`inputs/eff-character-sources/*.eff`）中都有**权威版本**——`.mat`
文件直接写明每个材质槽绑哪张贴图及全部 shader 参数，`.mesh`×88 含全部 LOD
档与蒙皮权重，`.skeleton` 有完整骨架，physics/ 有布料数据。nahida 的像素
启发式、efmi_materials.json、warfarin GLB 对这些内容均为冗余或次级来源。
本清单已按此修正各项定位。

状态标记：✅ 已对齐 · 🔲 未做 · 🔨 进行中 · ⏭️ 暂缓/降级（注明原因）

## 一、格式解析层（EFMI mod 格式，解包数据无法替代）

这是 XXMI 工具链的 mod 打包格式，不在游戏解包里，nahida 的逆向是权威来源：

| # | 项目 | 状态 | 说明 |
|---|---|---|---|
| A1 | t110 基础顶点 stride 16：float3 位置 + uint32 打包法线 | ✅ | `buffers.py::decode_positions` 与 nahida 一致 |
| A2 | 10-bit 八面体法线编码（x/y 各 10 位有符号 ÷511，z 折叠重建） | ✅ | `decode_normals_10_10_10_2` 数学一致 |
| A3 | t111 typed blend stride 16：4×u16 权重 + 4×u16 骨骼索引 | ✅ | `decode_blend` 一致 |
| A4 | t111 compact blend stride 12：4×u16 权重 + 字节打包骨骼索引 | ✅ | `decode_blend` 一致 |
| A5 | t112 pose 缓冲 stride 56：float3 scale + float3 平移 + float4 qr + float4 qd 双四元数 | ✅ | `studio/pipeline/efmi/deformers.py::decode_pose_frames` 实现（帧主序 frame×bone_count+bone，尺寸不一致即拒绝）；16 项单元测试覆盖。尚未接入主导出链路——静态重建不需要 pose，待动画研究启用 |
| A6 | 合并调色板约束：组件 pose 按帧合并、boneOffset 累加、帧数不一致则整体放弃 | 🔨 | `pose_frame_counts_equal` 约束判定已实现；boneOffset 累加审计待 pose 接入后做 |
| A7 | shape key 稀疏增量格式：configs 固定 560 字节（byte32=batchStart，byte48 起 128×u32 范围表）、ids u32 stride4、deltas float16 xyz 6 字节/entry、上限 127 key | ✅ | `extract_shape_key_delta`/`apply_shape_key`/`scan_shape_key_passes` 实现，含 nahida 全部校验不变量（ids stride4、deltas=ids/4×6、config=560B）。inputs 现无 shape-keyed mod 样本，接入主导出链路待样本到位 |
| A8 | shape key 正弦驱动：`(sin($var+phase)+1)/2`，accumulator rate/wrap 决定循环 | 🔨 | 变量名+offset 提取已实现（`scan_shape_key_passes`）；accumulator rate/wrap 求值未做——运行时语义，转换侧只需导出 morph 数据本身 |
| A9 | 蒙皮坐标 swizzle `(x,z,-y)` 入 / `(x,-z,y)` 出 | ✅ | 坐标手性修复已实机验证 |
| A10 | stride-8 / stride-4 rigid blend（单骨骼刚体） | ✅ | `decode_blend` 已支持 |

## 二、材质/贴图分类（重定位：官方后缀体系优先，像素启发式兜底）

mod 不附带 `.mat`，贴图分类仍是必需；但分类器可以也应该用解包 `.mat`
的权威「后缀→槽位」映射做验证。已从全角色 `.mat` 挖出的权威映射（括号内
为主要槽位，详见 `docs/efmi-input-format.md` 贴图语义节）：

`_D→_BaseMap`、`_RD→_DiffRampMap`、`_RS→_SpecRampMap`、`_N→_BumpMap`、
`_HN→_SplitNormalMap`、`_P→_MetallicGlossMap`、`_ST→_OutlineMask/_StrokeMap`、
`_E→_EmissionMap`、`_lut_D→_ShadowLutTex`、`_cm_M→_SDFMask`、`_SDF→_SDFLightmap`、
`_hl_M→_HighlightMap`、`_sw_M→_HairBrowMask`、`_MRO→_MROMap`、`_M`→多用途 mask（歧义）。

| # | 项目 | 状态 | 说明 |
|---|---|---|---|
| B1 | 分类器接入官方后缀体系 | ✅ | `official_suffix_role()` 已实现全套后缀（复合 `cm/hl/sw_M` 与 `lut_D` 优先），在英文名/格式提示之前裁决；裸 `_M` 歧义主动放弃 |
| B2 | `.mat` 对照验证测试：官方贴图跑分类器，与 `.mat` 槽位比对准确率 | ✅ | `scripts/research/validate_texture_classifier.py`：995 个 `.mat`、1011 张去重贴图，名字层精确率 92.7%（2 例 CRITICAL 系官方命名噪声，如 `_D` 后缀绑到 `_BumpMap`；主要缺口是裸 `_M` 歧义类） |
| B3 | 像素启发式兜底（nahida 算法）：法线圆盘检测、灰度检测、DiffRamp 尺寸+alpha 检测、面部 `_SDFMask`/高光检测 | ✅（面部除外） | `texture_pixels.py` 移植完成并接入 linear 容器裁决（`_classify_linear_dds`）。官方语料验证：`N/HN→NormalMap`、`RD→DiffRamp`、`P→LightMap` 准确率 96-100%，灰度 mask 正确弃权。关键约束已验证：像素投票只在 linear 容器有效（sRGB diffuse 假阳性 40%）；面部高光判定会误伤 emission（32%），且需面部网格上下文，暂缓 |
| B4 | 共享噪声排除：被 >4 个 component 共享的贴图判为细节噪声 | ⏭️ | 现有 `components-N-N-N` 守卫已覆盖实际场景（XXMI 文件名内嵌组件清单）；nahida 的按内容统计通用化收益小，暂缓 |

**2026-11-29 真实 mod 命名观察**（`inputs/efmi-mods/`）：实际 mod 贴图几乎不
带官方后缀——要么是纯 hash 名（`Components-0-1-11-9 t=18de8485.dds`），要么
是 XXMI 语义名（`0d2ddddc-1032-0-DiffuseMap.dds`）。因此三层分工的实际定位：
英文语义词路径覆盖 XXMI 命名 mod；**像素裁决是 hash 名贴图的唯一手段**（B3
的真正价值场景）；官方后缀层主要服务验证与沿用官方命名的少数 mod。冒烟：
Last Rite mod 的 6 张纯 hash DDS 经 `_classify_linear_dds` 分出
NormalMap×3/LightMap×2/Mask×1（此前一律 LightMap 或弃权）。

## 三、参考数据（大部分降级——解包已有权威版本）

| # | 项目 | 状态 | 说明 |
|---|---|---|---|
| C1 | nahida `efmi_materials.json`（120 材质 cutoff/uv1/tile/noCast/noRamp） | ⏭️ | `.mat` 有权威 `float._AlphaClipThreshold`/`_BlendMode` 等完整参数，不再需要逆向估计值 |
| C2 | nahida `efmi_lighting.json`（36 角色灯光预设） | ⏭️ | 仅当我们做自己的离线渲染对照时才有用，暂缓 |
| C3 | nahida `efmi_cutouts.png` 图集 | ⏭️ | 解包 textures 里有原版 `_ST`/cutout 相关贴图，暂缓 |
| C4 | `.mat` 参数接入导出：donor 材质参数（alpha clip/blend/queue）校正 | ✅（架构层） | 2026-11-29 调研结论：donor 材质本就克隆自解包官方 `.mat`，全部 shader 参数天生继承；`export/entry.py` 已在校正 `_SurfaceType/_BlendMode/_SrcBlend/_DstBlend/_DrawUnderBrow/_characterRenderQueue/_EnableAlphaTest/_EnableOutline` 等。架构性接入已完成，剩余是逐案参数调优（如 `_AlphaClipThreshold` 按发型语义），非结构工作 |

## 四、Ground truth（定位修正：解包为主，warfarin 为辅）

| # | 项目 | 状态 | 说明 |
|---|---|---|---|
| D1 | warfarin 抓取器 `scripts/research/warfarin_fetch.py` | ✅ | 直连可行：`Referer: https://studio.warfarin.wiki/` 头即可，无需浏览器注入。版本 hash 运行时从站点 JS 发现 |
| D2 | 已下载梨诺/庄方宜/别礼/赛希 GLB + 梨诺 51 个动画 clips | ✅ | 存 `inputs/warfarin/`（不入 git）。每角色 model.glb + 全部贴图 bin |
| D3 | 对照审计 | ⏭️ | 解包 `.mesh`/`.skeleton` 是更全的主 ground truth（含 LOD1-3、physics）；warfarin GLB 仅作 Python 易解析的交叉验证，需要时再做 |
| D4 | warfarin 动画 clips | ⏭️ | 梨诺 51 clips 已下载作研究材料；身体动画（idle/run/battle）若日后做动画/物理特性可直接解析，否则解包走 AnimeStudio |

## 五、Shape key → EFF 转换（大特性）

上游 EFF 格式确认支持 shape key 通道动画（`reference/upstream/EFF-blender/docs/shape-animation.md`）。
EFMI 稀疏 shape key 是正弦驱动的自动循环形变，理论上可转为 EFF loop action。

| # | 项目 | 状态 | 说明 |
|---|---|---|---|
| E1 | EFMI shape key 数据完整提取（依赖 A7/A8） | 🔨 | 解析层已完成（`deformers.py`）；主导出链路接入待真实 shape-keyed mod 样本 |
| E2 | EFF shape key action authoring 链路调研 | ✅ | 2026-11-29 结论：上游 `export_blend_shapes`（eiem_blender_addon.py:2190）原生导出 Blender `shape_keys.key_blocks`，含 blend_vertices/frames/channels/weights 完整通道，格式层可行。剩余未知数：EFF 运行时权重驱动语义（blend_channels）与正弦参数的映射方式，需读插件运行时侧 |
| E3 | 转换原型（GIMI 顶点对格式）：dense delta → Blender shape keys → EFF | ✅（待实机） | 2026-11-29 链路打通并验证：Fangyi 20 对象/67 shape key 挂接正确。**运行时驱动已调研闭环**：EFF 原生 shape control 体系——`plan_shape_controls` 在导出时把每个用户 shape key 编译为 variable+slider（游戏 F10 连续滑条）+ 可选增减热键（hotkey_speed 度/秒）；`sync_new_shape_controls` 自动注册（min0/max1/default0/enabled），跨对象同名 key 合并单 channel 正好匹配 EFMI 多组件同变量语义。**转换侧零额外工作**。夸张系数实际值 `$shapeKeyLimit=1`（Fangyi），0..1 范围正确 |。**Switcher 插件集成已实现**（2026-11-29）：eff_mod_switcher 解析 mod.ini `[ShapeControl*]` 明文声明（variable/label/min/max）+ Constants persist 默认值 + state.ini 运行时值；F9 面板抽屉渲染连续滑条（点击/拖动）；注入通道为 MinHook SubmitValues 捕获+游戏线程（GetAsyncKeyState hook 内）调用 original 函数直写变量——绕开 F10 面板。CRT 安全戒律：updates/input 本 CRT 构造只读借用、commands 恒空、changed 用泄漏 static set 防跨堆释放、Package 指针注入前 probe+0x20 重校验

## 六、工作流/文档

| # | 项目 | 状态 | 说明 |
|---|---|---|---|
| F1 | `docs/efmi-input-format.md` 补充贴图后缀体系、pose/shape key 格式事实 | ✅ | 2026-11-29 已写入：`.mat` 权威后缀映射表、t110/t111/t112 字节布局、shape key 稀疏格式与驱动语义 |
| F2 | nahida 查看器作为输入渲染对照的工作流说明 | 🔲 | 安装 nahida-desktop 后可直接打开 EFMI mod 文件夹对照渲染 |
| F3 | `docs/sample-status.md` 随验证结果更新 | 🔲 | 例行 |

## 执行顺序（修正后）

1. B1/B2：官方后缀体系接入分类器 + `.mat` 对照验证测试——每个转换受益，验证手段独有
2. B3/B4：像素启发式兜底
3. A5-A8：pose/shape key 解析 + F1 文档收尾
4. C4：`.mat` 参数接入导出链路调研与实施
5. E1-E3：shape key 转换原型（视调研结果排期）

## 七、GIMI 风格 shape key（E3 转向目标，2026-11-29 格式事实）

测试集扫描结论（228 压缩包/588 INI）：EFMI 原生稀疏格式 0 样本；GIMI 风格
中点插值 5 个压缩包（KatTheDev 框架等，样本：`2226991E...7z/Fangyi`、
`0B781ACE...7z/Mifu`）。E3 转向此格式。

**格式事实**（比原生稀疏格式简单）：
- `Resource<Name>_Blend`（如 `ResourceBoobs_Blend`）是与基础 VB0 **完全同构**
  的顶点缓冲（stride 16：float3 pos + packed normal），存 morph 目标位置而非 delta
- `position_shape_linear_ENDFIELD.hlsl`：单维线性插值，权重 `x88 = $var * $shapeKeyLimit`；
  `cs-t50`=基础 VB0，`cs-t51`=blend 缓冲，`cs-u5`=输出 morphed VB0
- `AdvShapeKey.hlsl`：多维版（x88/x89… 多变量同帧插值）
- 命名即语义：BOOBS/ASS/THIGH/NIPPLE/WAIST/WING/PREGNANT——是用户体型滑条
  而非表情动画，每目标绑定特定 Component 的 VB0（文件名 `Component<N>_VB0_<PART>.buf`）

**EFF 转换路径**：dense delta = blend 位置 − 基础 VB0 位置（顶点数一致、逐顶点
对齐）→ Blender shape key block → 上游 `export_blend_shapes`。
**待办**：①deformers.py 加 `scan_linear_shape_keys`（解析 Resource*_Blend 与
CustomShader 绑定的对应关系）；②导出链路把 delta 写入 Blender shape keys；
③EFF 运行时连续权重驱动语义调研（体型滑条需要连续驱动而非离散 key）；
④用 Fangyi/Mifu 样本端到端验证。INI 抽取缓存：`work/shapekey-scan/`（勿提交）。

### 2026-11-29 补记：Fangyi 端到端导出的已知阻塞

- KatTheDev 全量 draw 解析后（45 draw），上游导出器在服装 variant mesh（`C4_Component4_...curClothIndex!=4...`）报 `corner cannot generate a usable tangent; check UV0 and normals`——UV 退化 mesh 的 tangent 硬校验，与 shape key 链路无关。parser fix 前只有 1 draw 从未触达。待办：确认是 donor mesh 数据问题还是需要在转换侧为退化 UV mesh 跳过 tangent 或重生成 UV0。
- 该阻塞不影响 eff_mod_switcher 滑条功能的正确性证据链（上游 test_eiem_shapes.py 已断言 `[ShapeControl1]`/`min/max` 写入 mod.ini；本管线与上游同导出路径）。
