# SimKit — 模拟人生 4 模块化模组集合

轻量化、可扩展、自带自定义桌面控制面板与在线模块商店/更新器的《模拟人生 4》模组框架。

- **GitHub 仓库**：https://github.com/tnagtoc/SimKit
- **当前包含模块**：
  - `schedules`（模拟人日程表）：24 小时可视化日程时间轴、强制吃饭（分层找现成食物/冰箱剩菜）、关闭自主做饭时彻底禁止偷吃优格等一切速食。

## 玩家安装方法（开箱即用，无需 Python）
1. 前往 [Releases](https://github.com/tnagtoc/SimKit/releases) 下载 `SimKit_Release.zip`（含日程表模块）；想要不预装任何模块的纯净版，下载 `SimKit_Clean.zip`（只有核心引擎和面板，模块之后在面板的「模块中心」里按需安装）。
2. 将压缩包内的 `SimKit` 文件夹解压到：
   `文档\Electronic Arts\The Sims 4\Mods\`
3. 在游戏「游戏选项 → 其他」中勾选「启用自定义内容和模组」与「允许脚本模组」，重启游戏。
4. 游戏内点击任意模拟人选择 **「SimKit 模组面板...」**（或按 `Ctrl+Shift+M` / 作弊框 `simkit.menu`）即可弹出面板；按 `Esc` 或关闭面板会自动切回游戏。
5. 推荐开启游戏画面「无边框全屏（Windowed Fullscreen）」以获得零闪烁体验。

## 面板内下载新模块与更新
- 打开面板左侧 **「模块中心 / 更新」** → 点击 **「检查在线更新」**，即可一键安装新模块、更新模块、更新核心引擎或热更新面板自身。
- 支持 **SHA-256 校验**、**游戏运行中暂存更新（关闭游戏后自动生效）**、**GitHub 下载加速代理设置**以及**离线导入 `.zip` 模块包**。

## 开发者：如何添加新模块并发布更新
构建与发布全部在 GitHub 提供的 Windows 云端机器上自动完成（`.github/workflows/release.yml`），不需要自己的 Windows 电脑。

1. 新模块：复制 `modules/_template` 为 `modules/<新模块id>`，编辑 `module.json`（填写 `id`、`name`、`version`、`description` 和 `schema`；使用 `ui_type: "schema"` 时面板会自动生成设置界面，无需改写 `.exe`）。可用控件：`bool`、`select`、`slider`、`multiselect`、`time`、`int`、`text`、`sim`（选一个模拟人）、`list`（逐条添加的模拟人记录，每条下方显示模块写入 `rows_file` 的进度条/数值）、`section`、`note`。模块图标放在模块目录里（文件名与 `icon` 相同），随模块发布，无需更新面板。
2. 发布新版本：调高 `build_and_deploy.py` 里的 `SUITE_VERSION`，有改动的模块把 `module.json` 的 `version` 也调高；只有面板改了才调高 `wpf_app/Models.cs` 里的 `PanelVersion`，只有核心改了才调高 `core/simkit_core/registry.py` 里的 `CORE_VERSION`（这两个可以低于 `SUITE_VERSION`，玩家就不会收到面板或核心更新）；同时更新 `build_and_deploy.py` 里的更新说明。
3. 把这次提交推送到 `release` 分支（或推送标签 `v<版本号>`，例如 `v1.0.2`）。GitHub 会自动编译面板与所有脚本、运行测试、创建 Release `v<版本号>` 并上传全部文件，再把新的 `catalog.json` 提交回 `main`。版本号不一致、或这个版本已经发布过时，构建会直接失败，不会发布。
4. 推送到 `build-check` 分支，或在 GitHub 的 Actions 页面手动点击 “Run workflow”，只会构建并提供文件下载，不会发布。
