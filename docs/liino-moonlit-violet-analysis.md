# 梨诺 Moonlit Violet (Zenkashiki) 转换问题分析

针对 `Liino Moonlit Violet Ver Zenkashiki.zip`(EFMI-Tools v0.6.5,对象系统模组)转换后在 Studio viewer / 游戏中出现**脸部红黑色块、眼睛暗红破碎**症状的逐层解剖。所有结论均经输入文件、官方包或实测数据验证。

## 一、转换前:EFMI 输入包的真实语义

### 1.1 模组结构

- 18 个 component 全量拦截角色绘制(entry point `hash` + `match_index_count` 与官方 LOD0 网格一一对应),696 骨合并骨架,LOD0/LOD1 双档,`$swapvar_toggle_0..8` 九路服装开关(游戏内 alt+L 菜单驱动)。
- component ↔ 官方网格对应关系(按 `match_index_count` 实测对上 `liino-official-mesh-stats.json`):

| component | 索引数 | 官方网格 | 备注 |
|---|---|---|---|
| C0 | 48909 | hair_01 | 头发 |
| C1 | 51615 | cloth_01 | |
| C2 | 612 | cloth_05 | |
| C3 | 24423 | cloth_07 | |
| C4 | 180 | cloth_09 | |
| C5 | 606 | hairshadow | 几何未改(coverage 1.0) |
| C6 | 10638 | face_01 | **脸** |
| C7 | 11958 | body_01 | |
| C8 | 2052 | brow 子网格 0 | 眉毛 |
| C9 | 1146 | iris_01 | **虹膜** |
| C10 | 108 | eyeshadow | 作者故意关闭(`$draw_c10=0`) |
| C11 | 726 | brow 子网格 1 | 眉区皮肤 overlay,官方即用脸材质 |
| C12 | 54654 | cloth_06 | |
| C13/C14/C17 | 3768/23826/3666 | cloth_08/03/02 | 作者默认关闭的变体件 |
| C15 | 876 | cloth_04 | 含头/腿/衣/袖分 draw |
| C16 | 42390 | skill_01 | |

### 1.2 材质/贴图机制(关键)

模组包含两套贴图来源,但**只有第一套是作者真正编辑过的贴图**:

1. **RabbitFX 显式注入**(body/cloth/hair):`CommandListR_*TexturesBeginC*` 把 `Resource\RabbitFx\Diffuse/LightMap/NormalMap` 绑到作者自绘的 `dds/base.dds`(4096² 全身+服装图集)、`dds/L.dds`、`dds/N.dds`、`dds/hair.dds`,另以 `dds/tf-alpha-r8.dds` 驱动 `FXMap` cutout。这些 component 的材质语义是明确的。
2. **`Textures/Components-* t=<hash>.dds` 全部 16 张均为 EFMI-Tools 自动导出的未修改原版转储(vanilla dump)**:
   - 对 16 张文件逐一用其自身 mip-0 字节计算 3DMigoto CRC32C(`texture2d_hash`),**16/16 全部精确命中文件名中的 `t=<hash>`**(其中 15 张命中完整 mip 链 `mc=10/11`,1 张 `bd0ceafb` 命中单 mip `mc=1`)。换言之,**作者并未编辑其中任何一张贴图**,脸/虹膜/眉/发影/技能件在运行时原本就完全使用游戏原生贴图。
   - **7 张 512² 贴图为低画质流式 mip-2 原版转储**:在官方 `chr_0035_liino_postmodel.eff` 中按 `level=0,1,2` 哈希比对,实测 5 张命中 `level=0`(512² 原尺寸:`290f53c8`=`T_actor_common_face_01_hl_M`、`dbf4f80f`=`T_actor_common_female_face_03_cm_M`、`294012ae`=`T_fx_flow_161_M`、`177da9f2`=`T_fx_flow_03_M`、`151c9982`=`T_actor_common_hairline_03_M`),另有 **7 张精确命中官方 2048² 贴图的 `level=2` (512², `mc=10`)**:
     - `0bc763f3` / `a5d661d7` / `1d6a8e8f` / `2946d56b` → `T_actor_liino_cloth_01_{D,N,P,M}` mip-2
     - `2dbac2ba` / `1ec42d70` / `2ed87183` → `T_actor_liino_hair_01_{D,P,HN}` mip-2
   - `t=2a79e0a2`(512², `mc=10`)同样自哈希命中 `2a79e0a2`(未修改原版转储),但未命中官方角色包的 `level=0..2` 哈希(见 1.3)。

另外 `CustomShader_Zenkashiki_Tou` 是对 c15 头饰同一索引段(2841, 13608)的**第二遍加叠绘制**(`blend = ADD SRC_ALPHA ONE`),像素着色器(`res/zenkashiki_overlay.hlsl`)程序化生成耳部菱形饰品的动态分形花纹——纯装饰 VFX,EFF 无法表达。

### 1.3 `t=2a79e0a2` 的真实身份:**未修改的原版表情贴图集(emotion atlas)**

证据链(全部实测):

- **自哈希验证**:`Components-6-9 t=2a79e0a2 BC7-sRGB.dds`(512×512, DXGI 99)用自身 mip-0 与 `mipCount=10` 计算的 CRC32C 正好等于 `2a79e0a2`,证明它是作者原样 dump 未编辑的原版资产,而非"作者自定义绘制的腮红"。
- **视觉结构**:该贴图 83.9% 像素透明(`alpha_mean=0.120`, `trans_ratio=0.839`),按 D3D11 顶向下行序存储;垂直翻转后包含两组腮红 decal + 右下象限的暗色阴沉额头/竖线表情件——与官方 `T_actor_common_female_emotion_atlas_01_D`(脸材质 `_EmotionMap` 槽,1024×1024,4 个象限均有内容)同族;与虹膜贴图(圆形星星眼)完全不同。
- **相似度测量**:考虑 D3D11 DDS 与 Unity PNG 的上下翻转后,`2a79e0a2` 与官方 `T_actor_common_female_emotion_atlas_01_D.png` 的 **alpha 相关系数高达 `0.972`**,亮度相关 **`0.717`**;而与 `T_actor_liino_iris_01_D.png` 的 alpha/亮度相关仅 `0.096`/`0.197`,与 `face_01_D` 仅 `0.045`/`0.169`。(旧分析未做上下翻转,因此只测出亮度相关 0.467。)
- **作者预览图**(包内 `1.png`):脸部肤色正常、眼睛正常带紫瞳星纹——符合运行时脸 diffuse、虹膜 diffuse、表情 atlas 均保持原版的事实。
- **官方材质事实**:`_EmotionMap` 槽只存在于脸材质(`M_actor_liino_face_01.mat`);iris 材质(`M_actor_liino_iris_01.mat`)根本不采样该贴图。文件名 `Components-6-9` 只是 dump 时该贴图在脸/虹膜绘制上下文中被绑定过,不代表两者都使用它。
- **哈希失配原因**:全部 15 个官方角色包里的 `T_actor_common_female_emotion_atlas_01_D` 字节完全一致(`level=0` 1024² digest `8510e40a`, `level=1` 512² digest `320e1833`),且 4 个象限均填充;而 `2a79e0a2` 不仅分辨率为 512²(`mc=10`),且缺少宽腮红象限(仅 3 个象限有内容),属于游戏运行时的另一份/另一版本 common 表情贴图变体,因此无法通过角色源包字节哈希直接命中。

## 二、转换后:修复前产物发生了什么

### 2.1 灾难性错误:未修改的 decal 贴图被当成 diffuse,且低分辨率 mip-2 转储覆盖官方高模贴图

旧管线既没有识别 `Textures/*.dds` 为未修改原版转储,也没有索引官方贴图的 `mip 1/2`:

1. **`t=2a79e0a2` 污染脸与虹膜 `_BaseMap`**:哈希查不到 → `harvest_fallback_component_textures()` 回退到格式启发式 `BC7-sRGB ⇒ Diffuse` → 导出端 `Diffuse ⇒ _BaseMap`:
   - **脸材质 `_BaseMap` = emotion decal 贴图** → 透明区渲染为黑、腮红/阴沉额头按脸 UV 糊开——**即截图的红/黑脸**。
   - **虹膜材质 `_BaseMap` = 同一贴图** → 眼睛暗红破碎(iris 材质原本就没有 `_EmotionMap` 槽)。
   - 正确行为:作为未修改转储应直接跳过,保留官方 `T_actor_liino_face_01_D`、`T_actor_liino_iris_01_D` 与 `_EmotionMap`;即便未来遇到**真正被作者编辑过**的表情贴图,也应识别为 `EmotionMap` 并仅路由到存在 `_EmotionMap` 槽的脸材质,绝不污染 `_BaseMap` 或虹膜材质。
2. **头发法线/光照图被降级(旧分析遗漏的问题)**:`Components-0` 的 `t=1ec42d70`(官方 2048² `hair_01_P` 的 mip-2)与 `t=2ed87183`(官方 2048² `hair_01_HN` 的 mip-2)因旧哈希表只算 `level=0` 而失配,随后被当作自定义贴图覆盖了官方 2048² 头发光照图与法线图,导致头发法线/高光被降级为模糊的 512² 单 mip 副本。
3. **未修改原版贴图冗余打包**:`290f53c8`、`dbf4f80f`、`294012ae`、`177da9f2`、`151c9982` 均为未修改原版转储,却被重复打包进导出目录并迫使 `C2/C4/C6/C9/C11/C16/skill_02` 克隆材质,进而阻止未修改组件(`C4`/`C9`)走原生跳过路径。
4. 对照组:body/cloth/hair diffuse 走 RabbitFX 显式注入,转换正确——所以截图里服装头发主体正常,只有脸/眼崩坏。

### 2.2 zenkashiki 加叠 pass 被导出为实体网格

`CustomShader_Zenkashiki_Tou` 与 base draw 共用同一 IB 区间(`2841, 13608, 0`),是几何完全相同的第二遍加叠绘制(`blend = ADD SRC_ALPHA ONE`,无贴图纯程序化 HLSL)。旧解析器只在 `blend = ADD ONE ONE` 且绑定了 `Emissive` 贴图时折叠,未能识别通用的加叠 `CustomShader` 重复 pass,导出成实体网格 `C15_CustomShader_Zenkashiki_Tou__...`——与原网格 z-fighting 双重几何。正确行为:丢弃(EFF 无法表达程序化加叠效果,且 base draw 已覆盖该几何)。

### 2.3 其余转换决策核验(正确的部分)

- brow 拆分为 C8(子网格 0)+ C11(子网格 1)符合官方结构;brow 子网格 1 官方即使用脸材质,转换一致。
- eyeshadow / cloth_02/03/08 隐藏符合作者意图(`$draw_c10/c13/c14/c17` 恒为 0 或空绘制)。
- hairshadow 几何 coverage 1.0 按"未修改"跳过,正确。

## 三、根因总结与修复方案

1. **未修改原版转储未过滤(第一根因)**:EFMI-Tools 会把未编辑的原版贴图全部写入 `[TextureOverride_Texture*]`。新增 `studio/pipeline/efmi/texture_hash.py::is_unmodified_texture_dump()`,通过校验 DDS mip-0 字节在合法 D3D11 mip 数(`1` / 头 mip 数 / 完整 mip 链)下是否自哈希回 `t=<hash>`,在 `resolve_texture_sections()` 与 `harvest_fallback_component_textures()` 中跳过 100% 未修改的原版转储,彻底消除误判、画质降级与冗余打包。
2. **官方贴图哈希未索引流式降采样 mip 档位**:扩展 `_load_or_compute_official_texture_hashes()`(缓存升级至 `version=2`)同时索引 `mip 0 / 1 / 2`(尺寸 ≥ 64×64),使 Unity 中/低贴图画质下转储并编辑过的贴图仍能准确匹配官方材质槽。
3. **已编辑透明 decal 误判与跨 component 误伤**:
   - `_authoritative_kind_for_hash()` 与 `resolve_material_slot_for_kind()` 新增 `EmotionMap → _EmotionMap` 映射,且仅在目标材质实际声明 `_EmotionMap` 时生效(无该槽位的 `iris_01` 自动静默跳过),恢复"槽位存在性"过滤。
   - `_classify_srgb_dds()` 对高透明(`trans_ratio > 0.5`)且哈希未知的 `t=` 贴图,通过轻量化单模板官方 emotion atlas 探针(同时兼容 D3D11/PNG 上下翻转与无 PIL 的 Blender 环境 `texconv` 解码)准确识别 `EmotionMap`,并对未能命中的多组件高透明 `t=` 贴图归类为 `DecalOverlay` 防止污染 `_BaseMap`,同时保留单组件虹膜贴图(官方 `iris_01_D` 实测 `trans_ratio=0.836`)的 `Diffuse` 路径。
4. **加叠 CustomShader 重复 pass 去重**:扩展 `studio/pipeline/efmi/command_parser.py` 中的 `is_additive_overlay_shader` 匹配任意 `blend = ADD <src> ONE` 的 `CustomShader*`;当其与已有 base draw 共用同一 `(ib, first, count)` 时,有新 `Emissive` 贴图则折叠到 base draw,无贴图程序化 pass(如 `CustomShader_Zenkashiki_Tou`)则直接丢弃,避免生成双层 z-fighting 实体网格(独立几何的加叠 draw 仍保留)。

## 四、修复后实测验证

对 `inputs/efmi-mods/DISABLED Liino Moonlit Violet Ver Zenkashiki` 重跑完整转换与三项 Blender 离线审计(`--audit`):

- 审计结果:`bones_checked=784`, `bone_mismatches=0`, `import=['FINISHED']`, `geom_objs=35`(修复前 39), `exp_dds=5`, `errors=0`, `warnings=0`。
- 导出贴图仅保留作者真正修改的 4 张(`base.dds`/`hair.dds`/`L.dds`/`N.dds`)及官方占位 `common_deco_white.dds`,16 张未修改原版转储全部干净过滤。
- `C6`(脸)与 `C8/C11`(眉)零贴图覆盖,完整保留官方 `M_actor_liino_face_01`;`C9`(虹膜)与 `C4`/`C5` 自动识别为未修改组件跳过替换,原生保留官方虹膜;
- `C0`(头发 `hair_01` + `hairt_01`)仅覆盖 `_BaseMap = hair.dds`,官方 2048² 法线与光照图不再被 512² mip-2 转储降级;
- `C15` 的 `CustomShader_Zenkashiki_Tou` 重复实体网格已消除。
