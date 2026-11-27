# EFMI/XXMI → EFF 转换器使用说明

本仓库把 EFMI/XXMI 角色 mod 转换为《明日方舟：终末地》EFF Format 3 mod。当前支持两条输入路线：

1. **EFMI object-framework**：带 `TextureOverride_EntryPoint_Component<N>`、`CommandList_Draw_Component<N>`、`CommandListInitializeMergedSkeleton` 的包；
2. **raw XXMI**：直接写 `TextureOverride_<hash>_<indexcount>_0`、`drawindexedinstanced`、本地骨骼 palette 的包，例如 Ember KnitNoise。

转换结果始终是“静态几何 + 骨骼 + 可证明材质/贴图 + 可表达 switch”。自定义 HLSL、XXMI 菜单、动态取色器和 compute shader 不会自动复刻。

## 快速开始

### CLI

```powershell
python tools/convert_mod.py `
  --mod inputs/efmi-mods/<mod目录> `
  --character <角色配置名> `
  --yes --non-interactive
```

发行版：

```powershell
.\efmi-converter-cli.exe `
  --mod <mod目录> `
  --character <角色配置名> `
  --yes --non-interactive
```

命令行显式传入的相对路径按启动命令时的当前目录解析；角色 config 内的相对路径按程序目录解析。未指定输出时，默认写到程序目录的 `outputs/exports/`。

结束后查看：

```text
DONE    输出 EFF 包
WORK    中间 .blend 和阶段日志
LOGS    每阶段日志
REPORTS slot map / conversion report
```

### GUI

```powershell
python tools/convert_gui.py
```

或运行发行目录中的 `efmi-to-eff-converter.exe`。

GUI 功能：

- 选择 EFMI/XXMI mod、输出目录、安装目录；
- 角色下拉框显示角色配置、内部编号，例如 `chr_0009_azrila`；
- 头像放在 `config/avatars/<角色id>.png` 后会自动显示；没有头像时显示角色首字和内部编号；
- 可填写 switch 自定义表，每行格式：

```text
$swapkey0 | Ctrl 5 | 外套
$color   | Ctrl i | 配色
```

留空则使用 EFMI INI 里的原始按键；原按键不被 EFF 支持时自动落到 F4 起的可用按键。

## 角色配置

`config/<角色>.json` 决定官方 prefab、LOD、材质、switch 和 physics 默认行为。当前已有：

- `zhuangfangyi`：庄方宜，`chr_0030_zhuangfy`
- `liino`：梨诺
- `ember`：余烬，`chr_0009_azrila`
- `lastrite`：`chr_0026_lastrite`
- `xaihi`：赛希，`chr_0011_seraph`
- `ardelia`：艾尔黛拉，`chr_0025_ardelia`

新角色最小配置：

```json
{
  "character": "example",
  "display_name": "角色名",
  "official_package": "inputs/eff-character-sources/chr_0000_example_postmodel.eff",
  "prefab": "assets/beyond/dynamicassets/gameplay/actors/postmodels/characters/chr_0000_example_postmodel.prefab",
  "efmi_materials": true,
  "switches": true,
  "color_switches": true,
  "lods": "0,1,2,3",
  "physics": "off"
}
```

如果官方 `.eff` source 不存在，CLI 会用 AnimeStudio 生成。首次本地索引构建很慢并会产生数百 MB 缓存，之后复用 `dependencies/animestudio-workspace`。

## Switch 和颜色变体

### 默认行为

- INI 中 simple `$var == N` 的部件变体会自动生成 EFF switch；
- 不再只支持 `$swapkey*`，`$part_*` 等变量也会处理；
- 颜色变体不需要单独开关：只要解析到 `$color`/`$clothcolor` 等变量与 Diffuse 贴图的绑定，就自动并入 switch 系统；
- `--no-colors` 只是禁用自动颜色变体的逃生口，正常不需要使用；
- 复合条件如 `$a == 0 && $b == 1`、`ps == ...` 目前不会完整表达为单个 switch。

### CLI 自定义 key/动作名

可重复传入：

```powershell
python tools/convert_mod.py --mod <mod> --character ember `
  --switch-key '$swapkey0=F4' `
  --switch-label '$swapkey0=外套' `
  --switch-key '$color=F5' `
  --switch-label '$color=配色'
```

或使用 JSON：

```json
{
  "$swapkey0": {"key": "F4", "label": "外套"},
  "$color": {"key": "F5", "label": "配色"}
}
```

然后：

```powershell
--switch-overrides path\to\switch-overrides.json
```

也可以在角色 config 中加入 `switch_overrides` 作为默认值。

## 常用参数

```text
--eff <path>                 官方 .eff source；缺省时按 config 生成
--out <path>                 输出包目录
--work <path>                中间文件目录
--reports <path>             报告目录
--install <mods目录>          转换后复制到游戏 plugin/mods
--lods 0,1,2,3               发布到哪些官方 LOD target
--blender <path>             指定 Blender 5.2
--game <path>                指定游戏目录，用于生成官方 source
--animestudio <path>         指定 AnimeStudio
--regenerate-source          强制重新生成官方 source
--physics inherit            实验性继承官方 physics
--no-switches                禁用全部 key switch
--no-colors                  禁用自动颜色变体
--dry-run                    只打印将执行的命令
--no-download                禁止自动下载依赖
--yes --non-interactive      自动确认并不再询问
```

## 当常规转换不够用：高级处理指南

这部分写给继续迭代工具或让 agent 做特殊处理的人。

### 1. 先判断输入路线

运行解析摘要：

```powershell
python -c "import sys;sys.path.insert(0,'tools');import efmi_mod_reconstruct as e;p=e.parse_mod(__import__('pathlib').Path(r'<mod>'));print(len(p.components),p.key_swaps)"
```

- 有 `CommandListInitializeMergedSkeleton`：object-framework；骨骼 index 是全局 merged slot；
- 没有它但有 `TextureOverride_<hash>_<count>_0`：raw XXMI；骨骼 index 是官方 mesh 本地 palette index；
- raw 路线会为每个 component 分配固定 slot base（4096 间隔），后续仍复用同一 bone_sources/audit 管线。

### 2. 不要凭文件名猜材质槽

贴图必须来自 INI 里的实际绑定：

- object-framework：`Resource\EFMITTL\...` / `Resource\RabbitFx\...`；
- raw XXMI：`ps-t<N> = Resource-...`，再根据资源名后缀判断 Diffuse/NormalMap/LightMap；
- `TextureOverride_Texture*` 的 `Components-*` 文件通常只是 hash 替换，不直接证明材质槽；
- donor material 没有对应 slot 时不能强行发明 slot，跳过并保留 warning。

### 3. 骨骼问题按层排查

顺序必须是：

1. draw 使用的 buffer snapshot 是否正确；
2. blend index 是 merged global slot 还是 raw local palette；
3. slot map 是否匹配正确 official mesh/submesh；
4. duplicate bone path 是否被合并；
5. `bone_sources` donor 是否限定到该 component 的官方 mesh；
6. 最后再怀疑坐标/权重。

审计命令见 `docs/conversion-pipeline.md`。修改骨骼、buffer、slot 或 exporter 后必须跑：

```powershell
tools/audit_exported_bone_sources.py
tools/verify_eff_import.py
tools/audit_eff_import_geometry.py
```

### 4. 透明和自定义 shader

- TTL draw 可以提取几何并做透明材质近似，但 alpha、mask channel、双 pass 排序不是完整复刻；
- `CustomShader*` 只能提取几何和 texture state，不能自动转换 HLSL、blend factor、compute shader或菜单；
- 如果要手工特殊处理，应在 exporter 后修改 `.mat`/材质元数据，并把规则写回 conversion report，不要静默覆盖。

### 5. 新格式接入顺序

1. 解包并保存 INI/资源结构摘要；
2. 先跑 `parse_mod()`，确认 component/draw/texture/key 是否非空；
3. 跑几何重建，不要求一次成功；
4. 生成官方 source；
5. 跑 slot map，确认每个 component 匹配 official mesh/submesh；
6. 再跑完整 CLI；
7. 最后做 importer/bone/geometry 三项审计。

不要先写 exporter 特例。大多数问题应在 parser 或 slot map 层解决。

## 项目文档

- `docs/efmi-input-format.md`：输入格式事实和未知边界；
- `docs/conversion-pipeline.md`：完整管线、验证策略和限制；
- `docs/sample-status.md`：样例实测状态；
- `AGENTS.md`：仓库操作约束。

## 当前硬限制

- physics 默认关闭；`inherit` 只是实验特性；
- XXMI 菜单/动态换色 UI 不会转换；
- LOD 策略是把高质量重建几何发布到多个官方 LOD target，不是逐 LOD 复刻原 mod；
- 实机视觉效果仍需进游戏确认，离线 importer 通过不等于渲染完全一致。
