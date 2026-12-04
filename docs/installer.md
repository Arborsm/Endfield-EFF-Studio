# Endfield Studio 自定义安装器

`apps/studio-installer` 是 Windows 安装器，视觉使用 `hhikr/endfield-ui-skill` 的纸面/墨色/单一酸黄体系。它不是 NSIS 包裹：安装器本体嵌入完整 Studio 载荷，并自己执行安装、覆盖升级、依赖准备和卸载。

## 用户流程

1. **语言**：选择简体中文或 English；该值只合并写入 `%APPDATA%/Endfield-Studio/data/work/gui-settings.json` 的 `language` 字段，不覆盖其他设置。
2. **位置**：第一个安装设置是目录。可选择任意可写目录；实际安装到所选目录下的 `Endfield-Studio` 子目录。检测到既有安装时执行覆盖升级。
3. **安装主程序**：先校验并解包载荷，再用事务式文件备份/回滚替换旧程序文件，注册 Windows 卸载项、开始菜单/桌面快捷方式。此阶段只安装主程序，不下载依赖。
4. **安装后依赖**：EFF、EFMI/XXMI、BEM 可任意组合。页面先调用已安装载荷内的 `efmi2eff-cli.exe --deps-action probe --yes` 自动探测游戏目录和所有依赖状态；已就绪依赖只标记并跳过，缺失/需更新依赖才执行安装。未选模块之后仍可在 Studio「依赖管理」页补装。
5. **完成**：依赖失败不会把已经装好的主程序回滚；安装器列出警告和已跳过数量，用户可在应用内依赖页重试。

## 模块与依赖映射

| 模块 | 自动执行 | 依赖游戏目录 | 交互 |
| --- | --- | --- | --- |
| EFF | Blender 5.2 portable、EFF_Blender、AnimeStudio、EFF shared native tools | EFF Runtime、EFF Mod Switcher、Endfield asset index | 无 |
| EFMI / XXMI | XXMI Launcher | 无 | 无 |
| BEM | BEM-Tools | 无 | Better Endfield Next 官方安装器 |

游戏目录显示在依赖页顶部；进入页面时安装器先运行 `efmi2eff-cli.exe --deps-action probe --yes` 自动探测，手动改动后也可以重新探测。依赖安装前会再做一次同一探测，并按 `blender`、`eff_addon`、`animestudio`、`shared_tools`、`eff_runtime`、`eff_switcher`、`eff_index`、`xxmi_launcher`、`bem_tools`、`be_runtime` 的 `ok` 状态过滤安装计划，避免重复安装已就绪组件。手动选择且通过 `Endfield.exe` + `Endfield_Data` 校验的游戏目录会合并写入 `work/gui-settings.json` 的 `game_dir`，Studio 主程序之后会继续使用；没有游戏目录时，EFF Runtime / Switcher / 资产索引会明确跳过并提示之后补装。

## 数据保留与升级语义

- 程序文件位于安装目录；用户数据固定在 `%APPDATA%/Endfield-Studio/data`。
- 覆盖升级只替换程序文件，绝不重写用户数据。
- 替换文件前会为旧文件建立备份；安装失败会恢复备份并删除新写入文件。
- 安装成功后会写入 `installed-payload-manifest.json`，下一次升级可清理上一版本遗留文件。
- 卸载默认保留用户数据；只有用户明确勾选「同时删除用户数据」才删除 `%APPDATA%/Endfield-Studio`。游戏目录和外部自定义依赖目录不会被删除。

## 构建

在仓库根目录或安装器目录执行：

```powershell
pnpm --dir apps/studio-installer install
pnpm --dir apps/studio-installer run installer:build
```

构建脚本会：

1. 调用 `packaging/build_tauri_release.ps1` 生成与便携版完全一致的 Studio 载荷。
2. 将载荷复制到 `apps/studio-installer/src-tauri/payload`。
3. 生成带每个文件 SHA-256 的 `payload-manifest.json`。
4. 通过 Tauri `--no-bundle` 编译单文件安装器。
5. 输出 `release/Endfield-Studio-Installer-v<version>-win64.exe`。

如果便携载荷已经由其他步骤生成，可用：

```powershell
pnpm --dir apps/studio-installer run installer:build:only
```

### 前端/本体验证

```powershell
pnpm --dir apps/studio-installer run typecheck
pnpm --dir apps/studio-installer test
pnpm --dir apps/studio-installer run build
cargo check --manifest-path apps/studio-installer/src-tauri/Cargo.toml
cargo clippy --manifest-path apps/studio-installer/src-tauri/Cargo.toml -- -D warnings
```

## 卸载协议

安装时，当前安装器会复制为安装目录下的 `uninstall.exe`。Windows 卸载注册表入口以 `--uninstall <installPath>` 启动它，因此卸载器使用的是与安装载荷同版本的清理逻辑。卸载器运行中不能删除自己；Windows 下会通过延时清理命令移除自身。

## 自动更新定位

应用内更新检查继续负责发现新版本。新版本安装器或新版安装包在既有目录上执行时，会走同一套「保留数据的覆盖升级」路径；这避免了便携版时代手动解压替换、丢失快捷方式或误动用户数据的问题。
