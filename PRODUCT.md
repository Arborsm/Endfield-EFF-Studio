# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Users

Endfield Studio 的主要用户是《明日方舟：终末地》Mod 作者与玩家。安装器面向不懂底层工具链的用户：他们需要在 Windows 上把 Studio 装到自选目录、保留既有用户数据、升级程序，并按实际使用场景准备 EFF / EFMI / BEM 依赖。

## Product Purpose

Endfield Studio 是 EFMI/XXMI、EFF 与 BEM 三个生态的转换和管理工作台。安装器的成功标准是：用户不需要手动整理运行文件、注册表项、卸载入口或依赖目录；安装、覆盖升级、卸载和首次依赖准备都通过清晰向导完成。

## Positioning

安装器不是普通压缩包解压器：它使用事务式载荷校验、升级备份/回滚、Windows 卸载注册与每个生态真实的依赖安装逻辑，把 Studio 的便携发布布局变成可维护的安装版。

## Operating Context

- 主程序是 Tauri 2 + React；后端是冻结的 Python JSON-RPC sidecar 和转换 CLI。
- 用户数据固定在 `%APPDATA%/Endfield-Studio/data`，程序安装目录只放程序文件。
- 依赖下载可能很大，并复用 `efmi2eff-cli --deps-action` 的现有安装逻辑。
- Windows 是当前安装器的首要目标；Linux 仍使用便携包/脚本路径。

## Capabilities and Constraints

- 用户可选择安装目录；实际安装到所选目录下的 `Endfield-Studio` 子目录。
- 覆盖安装必须保留用户数据，并在失败时回滚程序文件。
- 卸载默认保留用户数据，只有用户明确勾选才删除 `%APPDATA%/Endfield-Studio`。
- 模块选择发生在主程序安装完成之后，只控制本次安装哪些缺失依赖，不裁剪主程序功能；安装前必须复用已安装 CLI 的 `probe` 探测并跳过已就绪依赖。
- EFF 依赖包含 Blender、EFF_Blender、AnimeStudio、shared native tools，以及可选的游戏目录运行时/切换器/资产索引。
- EFMI 依赖包含 XXMI Launcher。
- BEM 依赖包含 BEM-Tools；Better Endfield Next 官方安装器需要交互完成。

## Brand Commitments

安装器视觉必须遵循用户指定的 `hhikr/endfield-ui-skill`：纸面/墨色/单一酸黄、切角可点击、宽体英文配粗体中文、真实编号和进度数字、细线分区、短硬机械动效；不得使用游戏官方素材。

## Evidence on Hand

- 现有便携发布组装：`packaging/build_tauri_release.ps1`。
- 依赖安装 CLI：`studio/deps/cli.py`、`studio/deps/resolver.py`。
- 参考实现：`E:/Arbor/ModForge Studio/apps/launcher-installer` 与 `packages/shared-installer`。
- 视觉参考：`https://github.com/hhikr/endfield-ui-skill`。

## Product Principles

1. 安装过程必须可解释：每一步说明正在安装什么、为什么需要它。
2. 程序文件和用户数据严格分离，升级绝不重写用户数据。
3. 模块依赖可以稍后补装，但用户选择后必须执行真实安装路径，不做假成功。
4. 失败必须回滚或给出可恢复入口，不留半安装状态。
5. 视觉表达服从操作效率：这是工具型安装器，不是营销页。
