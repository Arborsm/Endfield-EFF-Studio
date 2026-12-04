# 艾尔黛拉查看器复刻记录

2026-11-30，样本 `chr_0025_ardelia`。渲染以官方解包 `inputs/eff-character-sources/chr_0025_ardelia_postmodel.eff/` 为输入，以参考站的实际着色、动作和镜头为对照。核查桌面端原有功能时，使用改版前的 Git 版本 `80ab384`。[Warfarin 角色页](https://studio.warfarin.wiki/char?id=chr_0025_ardelia)

## 早期查看器是怎样跑通的

| 阶段与 Git 提交 | 当时的现象、定位与验证 |
| --- | --- |
| 静态包与换装 · `321c79b` | 先用梨诺验证读取链。后端解析包内 INI 和 EFFMAT，前端按 author 数据段解码 EFFMESH，求值部件可见性表达式。该样本的 41 个部件全部载入，切换变量可以来回还原。后来接入官方解包时又支持从偏移 0 读取裸 EFFMESH、从 LOD0 构建部件和直读 PNG。[网格读取](../apps/studio-desktop/src/viewer/EffLoader.ts) · [表达式求值](../apps/studio-desktop/src/viewer/expression.ts) |
| 启用蒙皮后模型躺倒 · `14f0c1c` → `cca9c92` | 按权重、骨索引、逆绑定矩阵逐层核查，最后发现 `skeleton.bones[0]` 可能是睫毛等末端骨。挂错根节点导致整棵骨架未进入场景，骨骼世界矩阵未更新。改为显式挂入层级根后，当时样本静置姿势的 858 个蒙皮矩阵全部为单位矩阵。排查新包时还要核对矩阵布局，EFF 的行向量逆绑定数据交给 Three.js 时只解释一次。[骨架重建](../apps/studio-desktop/src/viewer/skeleton.ts) |
| 动作能播但角色侧身 · `54b9e39` → `c83e513` | 首版在 GLB 骨架上采样世界矩阵，曾用统一的 `rotY(-90°)` 修朝向。后来对齐两套骨架的静置姿势，确认它们共享 Y 向上、Z 向前的世界坐标，改为下节的逐骨校正。面部另有无权重的父节点，如 `face_Head` 和左右眼父节点，重建时须补全父变换。 |
| 白脸、转头时阴影不随动 · `bdb1df1` → `8642cd2` | 先从官方角色贴图目录找到模组包缺少的 Ramp、SDF 和阴影 LUT，再分别检查材质开关和实际着色通道。脸部 SDF 的前向、右向随头骨更新；头发用 `_LineMap` 和 `_SpecRampMap` 生成双带高光，虹膜反射读取 `_MatcapTex`。这些材质可独立于全局曝光排查。 |
| 小羊变形或跟错骨 · `95433bd` → `968cbb3` | 先将随从 EFF 包和动作载入，再把羊的顶点与逆绑定矩阵逐项对照道具 GLB。镜像 X 后数据吻合，人物和羊却复用了 `L_ear_01_jnt` 等骨名。最终让羊使用独立骨架，补齐道具动画省略的静置通道；角色继续使用已验证的世界空间重定向。羊毛染色单独读取 `_FurDyeMap`。 |

早期方案原文可用 `git show c83e513^:docs/studio-tauri-rewrite-plan.md` 查看，其中第 7 节是查看器设计，附录 B、C 分别是表达式和卡通着色参考。用户提供的 Antigravity scratch 中，`compare_ardelia_tpose.mjs`、`compare_ardelia_isolate.mjs` 和 `compare_ardelia_cloth02.mjs` 对应静置姿势、单部件和布料对照。后续实际绘制调用与生效的着色参数保存在本机 `work/ardelia-viewer-ux/draw-runtime.json`。

## 动作、表情和声音

- **总览只剩最后一段。** 原先按单个动作文件播放，遗漏了菜单控制器的入场和过渡。现在从 `menu.json` 的状态和 `exit` 生成播放顺序。总览入场片长 11.5333 秒，在 10.7147 秒开始与 2.5 秒的待机片段交接，淡入 0.8628 秒，此后只循环待机。从武器页返回总览时要选对应的返回动作。本次角色清单有 304 个原始动作、42 个精选条目。后者包括菜单 13、移动 11、战斗 18。[动作编排](../studio/viewer/motion.py)
- **终结技要按片段时间采样。** `moves.json` 中四段分别在 0、3.2、4.5667、5.7333 秒开始，总长 7.4333 秒。前 2.6667 秒有专用镜头。身体、随从、表情、武器和音效共用播放时间，经每段的偏移和速度换算到源片段，暂停与拖动进度都走这条路径。[时间轴](../apps/studio-desktop/src/viewer/motionProgram.ts)
- **人物、羊和武器有三种绑定。** 人物每根骨骼按 `GLB当前世界矩阵 × GLB静置世界矩阵的逆 × EFF静置世界矩阵` 重定向，各网格保留自己的逆绑定矩阵。羊使用独立骨架，经过 X 轴镜像后播放同骨架动作，避免耳骨同名冲突。武器用 GLB 的挂点轨道，EFF 蒙皮骨表里可能没有这些挂点。[动作烘焙](../apps/studio-desktop/src/viewer/animation.ts) · [挂点与特效](../apps/studio-desktop/src/viewer/motionDecor.ts)
- **面部数据来自两处。** 即使动作清单没有 `face.anim`，菜单 GLB 仍可能包含眼、眉、嘴的动态骨轨。播放这些轨道时，默认表情逐帧写回会把变化覆盖。当前保留动作面骨、手选表情和自动眨眼各自的控制条件。声音接入片段配轨和中、英、日、韩语音事件。满潜另外加载粒子清单与星形贴图，桌面实测的挂点为 `L_ribbonA_07_jnt` 和 `R_ribbonA_07_jnt`。[面部求值](../apps/studio-desktop/src/viewer/faceRig.ts) · [声音调度](../apps/studio-desktop/src/viewer/motionAudio.ts) · [满潜资源](../studio/viewer/potential.py)

武器和终结技还要核对挂点与特效出现的时刻。原生窗口逐帧记录中，武器页 0.1 秒未显示武器，1.1 秒已显示；终结技 2.6 秒仍在专用镜头内，3.4 秒已回到 20° 视角。特效的持续发射与瞬时爆发共用粒子数上限，拖动进度时按出生时间和寿命还原该帧。该上限已有回归测试。[播放与粒子测试](../apps/studio-desktop/src/viewer/motionProgram.test.ts)

## 着色与丝袜排查

先从包内 INI 确认网格实际绑定的 EFFMAT，再核对材质开关、贴图和参考站对应的绘制调用。艾尔黛拉脸部即使绑定白色发光贴图，也要服从 `_UseEmission`；发片和布料贴花可能同时设置 `_AlphaClip=0`、`_EnableAlphaTest=1`。眼影使用乘色混合。角色通道的显示曲线在 AP1 空间处理，曲线前后饱和度分别为 1.08 和 0.93。羊的绘制跳过角色自阴影通道。[材质解析](../studio/server/methods/viewer.py) · [材质绑定](../apps/studio-desktop/src/viewer/materials.ts) · [着色器](../apps/studio-desktop/src/viewer/effToonMaterial.ts)

丝袜对应网格 **`cloth_06`**，绑定材质为 **`M_actor_ardelia_cloth_04`**。原贴图已有织纹，这次修正了染色、光照角度和阴影接收偏移。

1. 材质启用 `_SilkStockings=1`，同时保留旧字段 `_Pantyhose=0`。着色器用切线空间法线与视线的夹角计算染色权重，在材质给定的 0 至 0.9 范围内分别混合亮面和阴影底色。
2. 舞台光照滑杆表示相对角色预设的偏移。艾尔黛拉预设为 +12°，滑杆归零应保留该值；清零绝对角度会让手指投影移到另一条腿上。
3. 阴影接收偏移按一枚阴影纹素的世界宽度计算。桌面端沿光线使用 3 倍宽度、沿法线使用 6 倍宽度，并将深度偏移换算成 Three.js 的归一化单位。[舞台阴影](../apps/studio-desktop/src/viewer/EffScene.tsx)

**同帧复验。** 暂停总览于 9.9 秒，画面 1200 × 800，垂直视角 25°，光照滑杆 0°。两机位均看向 `(0, 0.67, 0)`。取可见丝袜材质掩膜并向内缩两像素，统计 8 位 RGB 各通道与参考站的平均绝对差。

| 相机位置 | 有效像素 | 修复前 | 修复后 |
| --- | ---: | ---: | ---: |
| 正面 `(0, 0.67, 1.07)` | 92,594 | 28.75 | 1.84 |
| 侧面 `(0.73, 0.65, 0.74)` | 251,637 | 27.24 | 1.92 |

## 界面对齐时补回的功能

最初反馈的缩放顿挫可以用相机位置复现。在同一窗口对画布先后输入两次反向滚轮事件，修前 235 次采样只得到 2 个不同的相机距离，修后 232 次采样得到 223 个；两次采样间隔中位数都约 5 毫秒。现在滚轮增量按帧衰减，透视模式更新相机距离，正交模式更新缩放倍率。动作烘焙另放在 Worker 中，避免切换动作时占用交互线程。[缩放实现](../apps/studio-desktop/src/viewer/studioCamera.ts) · [烘焙 Worker](../apps/studio-desktop/src/viewer/bake.worker.ts)

菜单对齐覆盖角色包、背景、语音、表情、着色和右上设置。宽屏可同时打开左侧动画与右侧工具面板，视口窄于 900 像素时优先显示最近操作的一侧。摄影棚背景和 PNG 截图共用同一组渐变色标；轮廓光、角色自阴影和地面阴影可以分别开关。实测轮廓光开关将材质强度在 0 和 0.85 之间切换。[舞台背景](../apps/studio-desktop/src/viewer/stageBackdrop.ts) · [菜单实现](../apps/studio-desktop/src/pages/viewer/ViewerPage.tsx)

对照改版前后入口，共发现 10 组回退。验收时可按下表在桌面窗口走一遍。[查看器页面](../apps/studio-desktop/src/pages/viewer/ViewerPage.tsx) · [面板](../apps/studio-desktop/src/pages/viewer/ViewerPanels.tsx) · [相机控制](../apps/studio-desktop/src/viewer/studioCamera.ts)

| 位置 | 应有的操作 |
| --- | --- |
| 相机（2 组） | 右下自动旋转与正交切换并列，两种投影都能转，停止时保持当前角度。底栏「锁定镜头」控制跟随；摄影面板「冻结视角操作」禁止拖动和滚轮。重置视角有约 0.48 秒过渡。 |
| 动画（3 组） | 播放栏同时提供上／下一个动作和逐帧。动画面板保留加载后自动播放、T-Pose、动作数量及额外分类。列表显示获取、缓存、无骨架和原始动作烘焙反馈。 |
| 背景（2 组） | 绿幕 `#00B140`、蓝幕 `#0047BB` 可直接选择。色卡下可独立切换地面圆环、地影和网格。 |
| 包与工具（3 组） | 左上可打开文件夹和切包，列表显示来源计数、角色名、包名、体积和激活状态。宽屏左下有切包、重置、线框、截图；右上有性能统计。部件与变量、材质参数、环境光和摄影均有直接入口。 |

## 验收依据与剩余差异

桌面验收通过 Tauri 的 WebView2 原生窗口执行，观察实际绘制的相机、面骨、挂点和音频节点。复验顺序为总览入场及循环 → 武器显隐 → 终结技运镜及满潜 → 两种投影下启停旋转 → 导出截图与保存换装。实测 1360 × 860 画布导出 2720 × 1720 PNG，换装变量写回测试包的 `state.ini`。当次 128 个 Python 测试、50 个前端测试、类型检查、前端构建、Cargo 检查和 i18n 校验通过。[仓库验证命令](../AGENTS.md#verification-requirements)

本机测量记录位于 `work/ardelia-viewer-ux/`。逐帧动作见 `native-motion.json`，缩放修复前后见 `zoom-before.json` 和 `zoom-final.json`，轮廓光与镜头重置见 `verified-controls.json`，功能恢复和导出见 `restored-checks.json` 和 `restored-mod-checks.json`。动作清单位于 `work/warfarin-cache/chr_0025_ardelia/`。

丝袜误差只测了总览 9.9 秒的正面和侧面两个机位。裙摆织纹、局部阴影边缘，以及终结技烟雾的亮度和覆盖范围仍与参考站有差异。

## v1.1.0 全离线本地 VFS 升级与多生态直览（`studio/viewer/`）

查看器后端模块已统一抽离至 [`studio/viewer/`](../studio/viewer/__init__.py)（`studio/core/` 保留兼容重导出垫片），前端面板拆解为 [`ViewerModelPanel.tsx`](../apps/studio-desktop/src/pages/viewer/ViewerModelPanel.tsx)、[`ViewerAnimationPanel.tsx`](../apps/studio-desktop/src/pages/viewer/ViewerAnimationPanel.tsx)、[`ViewerExpressionPanel.tsx`](../apps/studio-desktop/src/pages/viewer/ViewerExpressionPanel.tsx) 与 [`useViewerCapture.ts`](../apps/studio-desktop/src/pages/viewer/useViewerCapture.ts)，默认切换为**本地离线优先（Offline-First）**模式：

- **本地 VFS 骨骼动画与表情直解**：[`local_anim_index.py`](../studio/viewer/local_anim_index.py)、[`local_anim_glb.py`](../studio/viewer/local_anim_glb.py)、[`local_face_rig.py`](../studio/viewer/local_face_rig.py) 与 [`local_animations.py`](../studio/viewer/local_animations.py) 直接读取本地游戏 `endfield_assets.eidx`、`.ab`、`Json/SkeletalMorph` 与 `USPC` 字符串池，离线解码 ACL v10 骨骼动画为标准 GLB（与参考 GLB 误差 `< 1e-5`）、解析本地 UI `AnimatorController` 菜单状态机及 94 组骨骼面部表情（仅在缺少本地游戏资产时自动回退 [`warfarin_clips.py`](../studio/viewer/warfarin_clips.py) 在线源）。
- **离线伴生实体（粉羊）与同步动作音效**：[`local_companions.py`](../studio/viewer/local_companions.py) 离线索引 `abilityEntities`、`decoPrefabs` 与 `propClips`，为艾尔黛拉按需解包挂载常驻粉羊伴生包并按菜单 `decoControllers` 状态配对直解 `viewer.decoClip`（过滤 `disappear`/`display_off` 隐藏态，停止时恢复 `effRest`）；`resolve_local_motion_audio()` 按动作 `m_Name` 桥接音轨与中/英/日/韩语音事件，配合 [`studiofs.rs`](../apps/studio-desktop/src-tauri/src/studiofs.rs) `audio/*` MIME 映射与 `MotionAudio` 自动解锁实现离线有声播放。
- **透发眼部模板测试、多生态直览与封面裁切**：对齐终末地/Warfarin 模板缓冲与双通道 `hairt` 渲染；支持直接打开 **EFF / EFMI / BEM** 三生态模组包及本地动态发现的 37 位可操作干员（含米米诺 `chr_0039_mimino`）与全部图鉴武器，并提供一键「对比原版」与「设为封面」（居中裁切写入 4:3 `preview.jpg`）。
