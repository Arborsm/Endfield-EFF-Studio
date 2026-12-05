# 三款 EFMI Mod 转换异常根层原因与修复方案（分析记录）

> 本文档边分析边增量更新，记录三款样本 Mod 在 Endfield Studio 转换流程中的根层原因与对应修复方案。**修复已全部实施并通过验证**（见文末「实施与验证结果」）。

---

## 一、`陈千语1.4_MergedSkeleton_A14.7z`（陈千语）

### 反馈现象
1. **腿部有颗粒感**（下半身皮肤表面出现斑驳/噪点状渲染异常）。
2. **裙子会保留一部分原皮**（原版/JK 裙子无法正常显示或切换，原皮裙子残留或缺失）。

### 实测证据
- 输入 INI：`chen.ini`（EFMI ALPHA-14，MergedSkeleton）
- 转换报告：`陈千语1.4_MergedSkeleton_A14-reconstruct.json`、`陈千语1.4_MergedSkeleton_A14-conversion-report.json`
- 输出包：`陈千语1.4_MergedSkeleton_A14-eff/mod.ini.off`

### 根层原因

#### 原因 1A（腿部颗粒感 / Z-fighting）：未过滤 `rt_width == rt_height` 阴影 Pass 导致同一批身体皮肤网格在 C0 和 C5 重复导出并同时渲染
- 在 `chen.ini` 中，作者为了解决太阳阴影投射（ShadowMap Pass 1，正方形 RT：`rt_width == rt_height`）与主屏幕渲染（`rt_width != rt_height`）使用不同材质通道的问题，把同一组身体皮肤子网格（`CommandList_Draw_BodySkin_Submeshes`：含 `衣服.009 下身无纹`、`衣服.013 下身淫纹`、`衣服.010 上身无纹`、`衣服.012 上身淫纹`、`衣服.008 手部皮肤`、`衣服.011`）写在了两个地方：
  - `[CommandList_Draw_Component0]`（L382-386）：`if rt_width == rt_height` 时执行 `run = CommandList_Draw_BodySkin_Submeshes`（挂在 Component 0 / `S_actor_chen_cloth_01_lod0` 上，仅用于阴影 Pass，屏幕上**永远不会绘制**）。
  - `[CommandList_Draw_Component5]`（L507-522）：`if rt_width != rt_height` 时执行 `run = CommandList_Draw_BodySkin_Submeshes`（挂在 Component 5 / `S_actor_chen_body_01_lod0` 上，用于正常屏幕渲染）。
- 当前 EFMI 解析器/条件求值器**不识别 `rt_width == rt_height`（阴影 Pass 守卫）与 `rt_width != rt_height`（屏幕 Pass 守卫）**，导致：
  1. C0 的阴影 Pass 分支和 C5 的屏幕 Pass 分支都被当作正常可见网格导出（共多出 12 个冗余网格与材质）。
  2. 在生成的 EFF `mod.ini` 中，非开关条件 `rt_width == rt_height` / `rt_width != rt_height` 被忽略，于是 `C0_衣服.009 下身无纹__rt_width=rt_height_swapkey9=0_swapkey0=0`（使用 `M_actor_chen_cloth_01` 衣服材质）与 `C5_衣服.009 下身无纹__rt_width!=rt_height_swapkey9=0_swapkey0=0`（使用 `M_actor_chen_body_01` 皮肤材质）**在相同开关条件下同时 `visible=1`**。
  3. 两个顶点完全重合的网格分别以衣服着色器和皮肤着色器叠加绘制，产生严重的共面 **Z-fighting**，在游戏内表现为腿部/身体皮肤大面积“颗粒感”。

#### 原因 1B（裙子异常 / 缺失）：Component 6（裙子）使用原生 32-byte Blend 缓冲（`stride = 32`），重建阶段直接报 `unsupported Blend stride 32` 被整组丢弃
- 在 `chen.ini`（L524-527, L812-825）中明确注释：
  - Component 6（`ae154b07`，对应 `S_actor_chen_cloth_02_lod0` 裙子）LOD0 采用硬件原生布局：`VB0 stride = 40`，`VB1 stride = 16`，`VB2 stride = 32`（`R32G32B32A32_UINT` 骨骼索引 + 4×float32 权重 = 16 + 16 = 32 字节，区别于常规 8/16 字节布局）。
- 实测 `陈千语1.4_MergedSkeleton_A14-reconstruct.json` L1587-1590 告警：
  ```
  Component6 draw 0 裙子 原版裙子: .../Meshes/Component6_VB2.buf: unsupported Blend stride 32
  Component6 draw 1 裙子.001 JK裙子: .../Meshes/Component6_VB2.buf: unsupported Blend stride 32
  ```
- 结果：
  1. Component 6 的两个绘制项（`裙子 原版裙子` 和 `裙子.001 JK裙子`）在重建阶段全部失败跳过，完全没有进入 `bindings`。
  2. 对应开关 `$swapkey13`（隐藏裙子 原版）和 `$swapkey32`（裙子 JK）落入 `switches_unmapped`，无法控制裙子。
  3. 同时需进一步核实 `MeshS_actor_chen_cloth_02_lod0_2` 在 `mod.ini.off` 中的隐藏/替换状态（待补全代码定位）。

#### 附带发现 1C（Component 7 尾巴隐藏逻辑）：
- `chen.ini` L706-720 对 Component 7（尾巴）使用了仅条件 `handling = skip` 的透传隐藏（无自定义 mesh 替换），需确认转换器是否生成了对应官方网格的条件隐藏开关。

### 修复方向（待补全精确代码位置）
1. **阴影 Pass 过滤**：在 EFMI 命令流解析/条件求值阶段，识别 3DMigoto 渲染目标尺寸内置变量 `rt_width` / `rt_height`：
   - `rt_width == rt_height` 视为 ShadowMap 专用分支（在 EFF 静态网格转换中直接剪枝/丢弃）；
   - `rt_width != rt_height` 视为正常屏幕渲染分支（直接化简为恒真 `True`，不参与开关变量命名或判定）。
2. **支持 32-byte Blend 缓冲（以及 40-byte VB0 / 16-byte VB1）解码**：在 `studio/pipeline/efmi/` 缓冲区解码器中新增 `Blend stride == 32`（`4×float32` weights + `4×uint32` indices，或按实际字节序核实）以及对应 VB0/VB1 布局支持。

---

## 二、`Zhuang Fangyi-Shu-v1.7-NSFW.rar`（ej 庄方宜）

### 反馈现象
- **无法显示 `$Outer` 中的透明衣服那一档（`$outer == 1`）**（另外本压缩包直接转换时还暴露出多 INI 冲突导致组件错配/丢失的关联问题）。

### 实测证据
- 输入 INI 目录包含 4 个 INI：
  - `24081cbd-3d12-4099-9817-4869790d8c48.ini`（`$object_guid = 245997`，含 `$Outer = 0,1,2` 等 22 个开关）
  - `ca1957b0-08d7-412c-aa0a-2c76f010c903.ini`（`$object_guid = 169596`，仅 6 个开关，组件编号与前者完全不同）
  - `ZhuangFangyi_MixedTransparency.ini`（`namespace = ZhuangFangyiMixed`，自定义半透明混合/剥离渲染管线）
  - `CrossIBClassifier.ini`
- 转换报告：`Zhuang_Fangyi-Shu-v1.7-NSFW-reconstruct.json`、`Zhuang_Fangyi-Shu-v1.7-NSFW-bone-slot-map.json`、`Zhuang_Fangyi-Shu-v1.7-NSFW-conversion-report.json`

### 根层原因

#### 原因 2A（`$outer == 1` 透明衣服完全消失的核心原因）：`drawindexedinstanced` 使用变量参数间接调用，解析器未做常量传播直接丢弃
- 在 `24081cbd-...ini`（L284-295、L765-775）中，`$outer == 1`（透明外套档位）不是直接写字面量 `drawindexedinstanced`，而是通过跨 namespace 变量传参调用共享辅助 CommandList：
  ```ini
  if $outer == 1
      run = CommandList\ZhuangFangyiMixed\Bind
      $\ZhuangFangyiMixed\part_id = 1
      $\ZhuangFangyiMixed\draw_count = 35970
      $\ZhuangFangyiMixed\draw_start = 113214
      $\ZhuangFangyiMixed\draw_base = 0
      $\ZhuangFangyiMixed\instance_count = INSTANCE_COUNT
      $\ZhuangFangyiMixed\first_instance = FIRST_INSTANCE
      $\ZhuangFangyiMixed\shadow_variant = 1
      run = CommandList\ZhuangFangyiMixed\Draw
      run = CommandList\ZhuangFangyiMixed\Restore
  endif
  ```
- 被调用的 `ZhuangFangyi_MixedTransparency.ini` 中真正提交主网格的是 `[CommandListSubmit]`（L132-133）：
  ```ini
  [CommandListSubmit]
  drawindexedinstanced = $draw_count, $instance_count, $draw_start, $draw_base, $first_instance
  ```
- **实测结果**：`Zhuang_Fangyi-Shu-v1.7-NSFW-reconstruct.json` 中**完全没有**提取到 `(first=113214, count=35970)`（以及同样通过 `ZhuangFangyiMixed\Draw` 提交的另外 4 处子网格：`492@51960`、`1368@40554`、`564@385512`、`31914@343296`）。
- 相反，解析器只提取到了 `CommandList\ZhuangFangyiMixed\Draw` 里的纯阴影分支 `if od->Format == DXGI_FORMAT_D16_UNORM` -> `CommandListDrawWhiteShadow`（因为那里用的是字面量 `drawindexedinstanced = 9/306/786/564/31914, ...`），而且那是 D16 阴影 Pass 专用小网格（`ResourceWhiteShadow01..05`），不是屏幕渲染的透明外套！

#### 原因 2B（透明材质语义缺失）：`ZhuangFangyiMixed` 使用 `ps-t112 = ResourceMask` + 自定义 `ShaderRegexOwnedMask` 实现局部半透明，而非标准 EFMITTL
- `ZhuangFangyi_MixedTransparency.ini` L69 绑定了 `ps-t112 = ResourceMask`（`f67c5cfe-cea4-48be-a5ed-1f4be7ae04f9.dds`），并在 `ShaderRegexOwnedMask` 中按 UV 采样 `t112.x`：
  - `mask >= 0.995`：不透明；
  - `0 < mask < 1.0`：半透明（`alpha = mask * $grey_opacity_scale`）；
  - `mask <= 0`：裁剪丢弃。
- 当前转换器仅识别 EFMITTL（`ps-t61` / `ps-t116` + TTL 透明度变量），不识别 `ps-t112` / `ZhuangFangyiMixed` 混合透明管线。即便修复了原因 2A 使网格被提取，若不处理 `ps-t112` 遮罩/半透明材质，外套也会变成全不透明而非透明效果。

#### 原因 2C（本压缩包直接转换时的多 INI 冲突）：同目录存在两个不同 `$object_guid` 的主 INI（`24081cbd` 与 `ca1957b0`），导致组件表互相覆盖
- `24081cbd-...ini`（`$object_guid = 245997`）与 `ca1957b0-...ini`（`$object_guid = 169596`）同处一个目录，但两者的 `Component0..9` 编号完全不同（例如 `ca1957b0` 的 C3 是头发 52332、C4 是发影 957；而 `24081cbd` 的 C0 是衣服、C1 是头发、C3 是脸、C4 是身体）。
- 实测 `Zhuang_Fangyi-Shu-v1.7-NSFW-bone-slot-map.json` 中 `C0/C1/C5/C9` 全部丢失进入 `skipped_unmapped_components: [0, 1, 5, 9]`，而 `C3/C4/C6/C7` 被错配到了 `ca1957b0` 对应的官方网格上（例如脸部 C3 被绑到了 `S_actor_zhuangfy_hair_01_lod0`）。

---

## 三、`Si_OL_Merged. 1.7.7z`（Si OL / 司）

### 反馈现象
- **转换后会残留原版的部分服装**（截图中角色身前残留原版白色前摆/腰布部件，对应官方网格 `S_actor_jsspsi_cloth_03_lod0` / `S_actor_jsspsi_cloth_04_lod0`）。

### 实测证据
- 输入 INI：`Si_OL_Merged/mod.ini`（EFMI ALPHA-14，MergedSkeleton + Boss 隔离）
- 转换报告：`Si_OL_Merged-bone-slot-map.json`、`Si_OL_Merged-conversion-report.json`

### 根层原因

#### 原因 3A（原版服装残留）：EFMI ALPHA-14 中“空 `CommandList_Draw_ComponentN` + 间接 `handling = skip`”被误判为 `texture_only_passthrough=True`，未加入 `hidden_targets`
- 在 `Si_OL_Merged/mod.ini` 中，Component 13（`hash = 5639e0f6`, `match_index_count = 474`, 对应 `S_actor_jsspsi_cloth_04_lod0`）和 Component 14（`hash = c345bccf`, `match_index_count = 2004`, 对应 `S_actor_jsspsi_cloth_03_lod0`）明确标注为**主动隐藏的原生组件**：
  ```ini
  [CommandList_Draw_Component13]
  ; Intentionally hidden native component (read-only skeleton contributor)

  [CommandList_Draw_Component14]
  ; Intentionally hidden native component (read-only skeleton contributor)
  ```
- 它们的入口 `[TextureOverride_EntryPoint_Component13]`（L904-919）和 `[TextureOverride_EntryPoint_Component14]`（L921-936）调用：
  `CommandList\EFMIv1\Callback_Component_DrawCustom = ref CommandList_Draw_Component13/14` -> `run = CommandList_SafeDrawInstances` -> `run = CommandList_Component_DrawInstances`（L677 执行 `handling = skip`）。
- 在 EFMI 运行时：原始绘制调用被 `handling = skip` 跳过，且自定义绘制回调 `CommandList_Draw_Component13/14` 内没有任何 `drawindexed`，因此这两个原版服装部件在游戏内是**完全隐藏**的。
- **实测故障**：在 `Si_OL_Merged-bone-slot-map.json` 中：
  - `C13 (S_actor_jsspsi_cloth_04_lod0)`: `ib_skip_only = False`, `pass_through_visible = True`, `texture_only_passthrough = True`
  - `C14 (S_actor_jsspsi_cloth_03_lod0)`: `ib_skip_only = False`, `pass_through_visible = True`, `texture_only_passthrough = True`
- 因此在 `Si_OL_Merged-conversion-report.json` 中 `"hidden_targets": []`，输出 `mod.ini` **完全没有**对 `S_actor_jsspsi_cloth_03_lod0` 和 `S_actor_jsspsi_cloth_04_lod0` 生成 `[Replace...] handling=skip`，导致这两件原版服装在游戏内和 3D 预览器中永久残留！

---

## 四、代码级根因定位与修复方案汇总

| 编号 | 影响 Mod | 现象 | 精确代码位置 | 根因摘要 |
| --- | --- | --- | --- | --- |
| **1A** | 陈千语 1.4 | 腿部/皮肤颗粒感（Z-fighting） | `studio/pipeline/efmi/command_parser.py:635-638` (`_is_shadow_only_guard`) | 仅识别 `o0 === null`，未将 `rt_width == rt_height` 识别为阴影专用 Pass；`_filter_user_conditions` (L587) 又剥离了 `rt_width`，导致 C0 阴影副本与 C5 屏幕副本同时 `visible=1` 共面重叠渲染。 |
| **1B** | 陈千语 1.4 | 裙子缺失 / 原皮异常 / `$swapkey13,$swapkey32` 未映射 | `studio/pipeline/efmi/buffers.py:15-22` (`decode_positions`)、`:25-44` (`decode_texcoords`)、`:144-181` (`decode_blend`) | Component 6 LOD0 为硬件原生非压缩缓冲（`VB0 stride=40` `<10f`、`VB1 stride=16`、`VB2 stride=32` `<4f4I`），当前解码器仅支持 `VB0 stride=16` 和 `VB2 stride∈{4,8,12,16,24}`，直接抛出 `unsupported Blend stride 32` 丢弃整个 C6。 |
| **2A** | ej 庄方宜 v1.7 | `$outer == 1` 透明衣服整档消失，只剩 D16 阴影小网格 | `studio/pipeline/efmi/command_parser.py:40-41` (`_VAR_ASSIGN_RE`, `_VAR_TOKEN_RE`)、`:635-638` (`_is_shadow_only_guard`)、`:1956-2060` (`external_invocations`) | `_VAR_ASSIGN_RE` 不匹配跨 namespace 赋值 `$\ZhuangFangyiMixed\draw_count = 35970`，导致进入 `CommandListSubmit` 时 `drawindexedinstanced = $draw_count, ..., $draw_start, ...` 无法做常量替换被整条丢弃；同时 `od->Format == DXGI_FORMAT_D16_UNORM` 未被视为阴影 Pass 剪枝。 |
| **2B** | ej 庄方宜 v1.7 | 透明外套缺少局部半透明/遮罩效果 | `studio/pipeline/efmi/command_parser.py:42` (`_CUTOUT_SLOTS`)、`studio/pipeline/blender/export/cutouts.py` | `ZhuangFangyiMixed` 通过 `ps-t112 = ResourceMask` + `ShaderRegexOwnedMask` 实现按 UV 遮罩分层透明（`>=0.995` 不透明、`0<m<1` 半透明、`<=0` 丢弃），当前仅识别 `ps-t61`/`ps-t116` 和 EFMITTL。 |
| **2C** | ej 庄方宜 v1.7 | 同目录双角色 INI 冲突，C0/C1/C5/C9 丢失、C3/C4/C6/C7 错配 | `studio/pipeline/efmi/parser.py:567-569` (`discover_component_entrypoints(sections + secondary_sections)`) | 目录内同时存在两个不同 `$object_guid` 的主 INI（`24081cbd` `245997` vs `ca1957b0` `169596`），`secondary_sections` 中的 `[TextureOverride_Component*]` 直接覆盖了主 INI 的组件哈希与索引数。 |
| **3A** | Si OL 1.7 | 原版部分服装残留（`S_actor_jsspsi_cloth_03/04_lod0`） | `studio/pipeline/efmi/component_scan.py:60-112` (`_callback_is_texture_only`) | L110-112 将**空回调** `CommandList_Draw_Component13/14` 误判为 `texture_only_passthrough = True`；实际上 ALPHA-14 入口已执行 `handling = skip`，空回调代表**主动隐藏原版组件**，应判定为 `ib_skip_only = True` 并写入 `hidden_targets`。 |

---

### 具体修复方案设计

#### 修复 1A：扩展阴影 Pass 守卫剪枝（同时修复陈千语 1A 与庄方宜 D16 阴影泄漏）
- **修改文件**：`studio/pipeline/efmi/command_parser.py`
- **修改点**：
  1. 扩展 `_is_shadow_only_guard(cond: str)`（L635-638）：
     - 除现有 `o0 === null`（非取反）外，新增识别：
       - 正方形阴影图判断：`rt_width == rt_height`（非取反、且不是 `!=`）；
       - 深度专用阴影图判断：`od->Format == DXGI_FORMAT_D16_UNORM`（非取反）。
  2. 在 `collect_component_draws` 和 `external_invocations` 遍历分支时，对命中 `_is_shadow_only_guard` 的分支直接剪枝（跳过该分支内的 `drawindexed` / `run` 收集），避免阴影 Pass 子网格泄漏到主网格列表。
  3. 对偶条件 `rt_width != rt_height` 保持由 `_filter_user_conditions` 滤除，不污染开关名与可见性条件。
- **验证预期**：陈千语导出不再生成 `C0_衣服.009/010/011/012/013/008__rt_width=rt_height...` 12 个冗余网格，腿部 Z-fighting 颗粒感消失；庄方宜不再导出 `CommandListDrawWhiteShadow` 的 5 个 D16 阴影小网格。

#### 修复 1B：支持非压缩原生布局（`VB0 stride=40` / `VB1 stride=16` / `VB2 stride=32`）
- **修改文件**：`studio/pipeline/efmi/buffers.py`（及调用 `decode_positions` 的重建入口）
- **实测二进制格式（已验证 `Component6_VB0/VB1/VB2.buf`，6221 顶点）**：
  - `VB0`（`stride = 40`）：`<10f` = `position (3×f32)` + `normal (3×f32)` + `tangent (4×f32, w=±1)`（原生非压缩顶点，直接提供 float32 法线与切线，无需 10_10_10_2 解包）。
  - `VB1`（`stride = 16`）：前 8 字节为 `UV0 (2×f32)`，后 8 字节为额外 UV/颜色通道（现有 `decode_texcoords` 已取 `rows[:, :8]`，需核对后 8 字节是否为 UV1/Color）。
  - `VB2`（`stride = 32`）：`<4f4I` = `weights (4×f32, 和为 1.0)` + `bone_indices (4×u32)`（如实测顶点 0：`weights=(0.6522, 0.2183, 0.1251, 0.0044)`, `indices=(325, 324, 326, 323)`，恰好落在 C6 合并骨骼区间 `[319, 345)`）。
- **修改点**：
  1. `decode_blend`（L144-181）增加 `if stride == 32:` 分支，解析 `<4f4I`（校验权重有限且非负，索引转 `uint16`/`uint32`），返回 `'float32x4+u32index4'`。
  2. `decode_positions`（L15-22）及 `load_mesh_buffers` 支持 `stride == 40`，直接输出 `pos (N,3)`、原生 `normals (N,3)` 与 `tangents (N,4)`（旁路 `decode_normals_10_10_10_2` / `decode_packed_tangents`）。
- **验证预期**：陈千语 Component 6 的 `裙子 原版裙子`（`first=0, count=9477`）与 `裙子.001 JK裙子`（`first=9477, count=15039`）正常重建并绑定到 `S_actor_chen_cloth_02_lod0`，`$swapkey13` 与 `$swapkey32` 离开 `switches_unmapped` 并可正常切换。

#### 修复 2A：支持跨 namespace 整型变量传递与间接 `drawindexedinstanced` 常量替换
- **修改文件**：`studio/pipeline/efmi/command_parser.py`
- **修改点**：
  1. 扩展 `_VAR_ASSIGN_RE`（L40）与 `_VAR_TOKEN_RE`（L41），允许带 namespace 的变量名：
     - 赋值正则匹配 `^(?:local\s+)?\$(?:\\([A-Za-z_]\w*)\\)?(\w+)\s*=\s*(-?\d+)\s*$`。
     - 当写入 `$\<NS>\<var> = <int>` 时，同时记录规范全名 `\<ns>\<var>`；进入 `namespace = <NS>` 的目标 section（如 `CommandList\ZhuangFangyiMixed\Draw` -> `CommandListSubmit`）时，自动将同 namespace 下的变量以短名 `$<var>` 注入 `local_variables`（或 `_substitute_draw_vars` 按当前 section 的 `namespace` 回退查表 `ns_key`）。
  2. 在 `external_invocations` 递归调用子 `run = CommandListSubmit` 时，保持透传 `local_variables`（以及当前 `ib/vb0/vb1/vb2` 绑定和 `prefix_conditions`）。
  3. 同步确保 `CommandList\ZhuangFangyiMixed\Draw` 内多路分支（如 `o0->Format == DXGI_FORMAT_R11G11B10_FLOAT ...` 屏幕收集分支与 `else` 分支）不会对同一个 `(first, count)` 重复产出两份相同网格（可按屏幕分支优先或按 `(cid, first, count, user_conditions, resources)` 去重）。
- **验证预期**：`$outer == 1` 的 `(first=113214, count=35970)` 以及另外 4 处 `ZhuangFangyiMixed\Draw` 子网格全部被提取并纳入 `$Outer` 开关的 state `1`。

#### 修复 2B：支持 `ps-t112`（`ZhuangFangyiMixed` 混合透明遮罩）材质转换
- **修改文件**：`studio/pipeline/efmi/command_parser.py`、`studio/pipeline/blender/export/cutouts.py`（及材质导出模块）
- **修改点**：
  1. 在 `command_parser.py` 中识别 `CommandList\*\Bind` 内绑定的 `ps-t112 = ResourceMask`（或其对应 `ShaderRegexOwnedMask` 标记），将该遮罩资源与 `$grey_opacity_scale` 挂接到随后的绘制项上（与 `ps-t61`/`ps-t116` cutout 或 TTL 半透明路径对齐）。
  2. 在导出阶段检测遮罩图数值分布：
     - 若含 `0 < mask < 0.995` 的半透明灰度区，按透明/半透明材质（启用 alpha blend / `_BaseMap` 融合 alpha 或自动选用透明 donor 材质）处理，避免透明外套变成纯不透明白膜；
     - 纯 `0` 区域按 cutout 裁剪。

#### 修复 2C：隔离同目录中不同 `$object_guid` 的独立角色 INI
- **修改文件**：`studio/pipeline/efmi/parser.py`（L567 附近及 `secondary_sections` 收集逻辑）
- **修改点**：
  1. 在加载同目录其他 `.ini` 为 `secondary_sections` 时，检查其 `[Constants]` 是否声明了独立的 `$object_guid`（且与主 INI 的 `$object_guid` 不同），或包含独立的 `[TextureOverride_Component*]` / `[CommandList_Draw_Component*]` 整套角色入口。
  2. 若属于不同 `$object_guid` 的独立角色/形态 INI（例如 `ca1957b0-...ini` `169596` vs `24081cbd-...ini` `245997`），**禁止**将其 `TextureOverride_Component*` 和 `CommandList_Draw_Component*` 混入主 INI 的 `discover_component_entrypoints(...)`（仅允许被主 INI 显式 `namespace` 引用的共享 helper INI 参与，如 `ZhuangFangyi_MixedTransparency.ini`、`CrossIBClassifier.ini`）。
  3. 可选增强：当目录内检测到多个不同 `$object_guid` 的角色 INI 时，在转换报告/UI 中提示用户拆包或选择目标角色 INI。

#### 修复 3A：修正空 `Callback_Component_DrawCustom` 的隐藏语义判定
- **修改文件**：`studio/pipeline/efmi/component_scan.py`（L60-112 `_callback_is_texture_only` 及调用处）
- **修改点**：
  1. 在 `_callback_is_texture_only(section, section_map)` 中统计回调内是否实际存在**至少一条**透传绘制语句（`drawindexed = INDEX_COUNT / auto`、`draw = from_caller`）或贴图覆写调用（`OverrideTextures`、`RabbitFX`、`SetTextures` 等）：
     - 若回调内**没有任何有效代码行**（即完全空回调，如 `Si_OL_Merged` 的 `CommandList_Draw_Component13/14`），且入口走 `handling = skip`（含间接经由 `CommandList_SafeDrawInstances` -> `CommandList_Component_DrawInstances` 执行 `handling = skip`），应返回 **`False`**（而非 `True`）！
  2. 在 `discover_component_entrypoints` / `bone_slots.py` 中，对于“入口执行了 `handling = skip`（直接或经由 `Component_DrawInstances`）、且对应 `Callback_Component_DrawCustom` 为空（0 条 `drawindexed` 且无贴图覆写）”的组件（特别是带 `$\EFMIv1\skip_skeleton_override = 1` 的只读骨骼贡献组件），将其标记为 **`ib_skip_only = True`**、`texture_only_passthrough = False`、`pass_through_visible = False`。
- **验证预期**：`Si_OL_Merged` 的 `C13 (S_actor_jsspsi_cloth_04_lod0)` 和 `C14 (S_actor_jsspsi_cloth_03_lod0)` 自动进入 `hidden_targets`，输出 `mod.ini` 为两者生成 `handling=skip`（含 LOD0-LOD3），彻底消除原版服装残留；同时不影响真正包含 `drawindexed = INDEX_COUNT, FIRST_INDEX, 0` 的 C15/C16 或仅改贴图的对象系统组件。

---

### 建议回归测试项（实施修复后执行）
1. **单元测试**：
   - `tests/` 新增 `decode_blend(stride=32)` + `decode_positions(stride=40)` 解码单测；
   - 新增 `_is_shadow_only_guard` 对 `rt_width == rt_height` 与 `od->Format == DXGI_FORMAT_D16_UNORM` 的剪枝单测；
   - 新增跨 namespace `$\NS\draw_count` + `CommandListSubmit` 间接 `drawindexedinstanced` 常量替换单测；
   - 新增同目录双 `$object_guid` INI 隔离单测；
   - 新增 ALPHA-14 空 `CommandList_Draw_ComponentN` 判定为 `ib_skip_only=True`（且不破坏含 `INDEX_COUNT` 的 passthrough 回调）单测。
2. **样本实测回归**：
   - 重新转换三款样本 Mod，核对 `reconstruct.json`、`bone-slot-map.json`、`conversion-report.json` 与 `mod.ini`；
   - 运行仓库标准验证门禁（`compileall`、`unittest`、`check_i18n`）。

---

## 实施与验证结果（2025-XX 收尾记录）

六项修复（1A/1B/2A/2B/2C/3A）已全部实施，改动集中在 `studio/pipeline/efmi/{command_parser,buffers,component_scan,parser}.py`。

### 实施期间额外修复的 3 个门禁回归
验证门禁（`unittest` 518 项）暴露出 `_resolve_tracked_conditions` / `_filter_user_conditions` 两处新增逻辑的副作用，已一并修复：
1. **`persist` 变量与 float cycle 开关被按 defaults 折叠**：`$style`/`$stocking_mode`/`$stocking_opacity = 1,0.85,0.7` 等不在 `switch_domains_cf` 的用户可切换变量被折叠剪枝 → `_resolve_tracked_conditions` 增加 `protected_variables` 参数，调用点（`parser.py`）传入 `persist_variables + float_key_swaps 键 + toggle_aliases 变量名`。
2. **运行时变量条件被误剥**：`$lod_level == 0` 等被 `_filter_user_conditions` 剥掉 → 替换为 `_strip_pass_guard_conditions`（只剥 `rt_width`/`o0 ===|!==`/`->format` 纯 pass 守卫，保留全部 `$var` 与 `vs/ps` 条件——后者是 `filter_non_color_pass_draws` 剔除阴影 pass draw 的依据）。
3. **`$draw_component_*` 派生别名被折叠**（Si OL）：`CommandListProcessToggles` 中由 `$swapvar_*` 派生的用户开关别名被 defaults 折叠清空 → 将 `toggle_aliases` 变量名并入保护集。

### 单元测试
新增 `tests/test_efmi_three_mod_fixes.py`（13 个用例，全过）：stride=40/32 解码、`rt_width==rt_height`/`D16_UNORM` 阴影守卫剪枝、跨 namespace 变量 + `CommandListSubmit` 间接 `drawindexedinstanced` 常量替换、`$object_guid` INI 隔离、空回调 + `handling=skip` → `ib_skip` 判定（并验证含 `INDEX_COUNT` 的 passthrough 不受影响）。

### 三款样本端到端重转（修复版 vs 同源码基线 `git stash` 重转）

| 样本 | 基线（修复前 HEAD） | 修复后 | 结论 |
|---|---|---|---|
| 陈千语 A14 | 48 bindings / 37 mats / 26 switches | **38 bindings / 37 mats / 28 switches** | C0 中 12 条 `rt_width=rt_height` 阴影 pass 重建对象绑定到颜色目标全部剪除（1A）；C5 对象名去掉 `rt_width!=rt_height` 守卫残字；C6 新增 `C6_裙子 原版裙子`/`JK裙子` 两个网格与 `$swapkey13`/`$swapkey32` 开关（1B stride40/32 解码生效）；`cloth_02_lod0_2` 阴影网格 hidden 不变。 |
| 庄方宜 Shu-v1.7 | 26 meshes / 23 mats / 8 switches / `skipped_unmapped=[0,1,5,9]` | **111 meshes / 106 mats / 22 switches / skipped=0** | 2A/2B 生效：`$outer` 跨 namespace 变量传递 + `ps-t112` MixedTransparency 遮罩追踪 + `CommandListSubmit` indirect submit 恢复全部外套/内衣/配饰 draw；`hairshadow` 网格正确进入 hidden_targets；`$SocksColor` 37/37 双状态、`$outer`/`$Pants` 等多状态开关完整恢复。 |
| 祀 Si OL | 25 meshes / switches=9 | **24 meshes / switches=9** | 3A 生效：C13(`cloth_04`)/C14(`cloth_03`) 空回调组件正确判定 `ib_skip` → `hidden_targets` 含 `MeshS_actor_jsspsi_cloth_04_lod0_5`/`_03_lod0_4`，原版服装残留消除；C15/C16 passthrough 不受影响；`$swapvar_*`/`$draw_component_*` 开关条件全部保留（switches 计数一致，非回归）。 |

### 验证门禁
`compileall` + `unittest`（518 tests OK, skipped=27）+ `check_i18n` / `generate_switcher_i18n --check` / `generate_blender_preview_i18n --check` 全部通过；`work/_probe_tangtang*.py` 对 Tangtang（EFMI ALPHA-12 对象系统）解析回归为零。

> 注：庄方宜主 INI 中 `CommandList\ZhuangFangyiMixed\Draw` 的 C0 调用点（L286-293）本就只嵌在 `vs==200||201||204||205` 阴影 pass 臂下，被 `filter_non_color_pass_draws` 正确剔除属于预期行为；颜色 pass 的外套提交归 C7（L774，`vs==202||203`）。
