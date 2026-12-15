# SimKit — 模拟人生 4 模块化模组集合

轻量化、可扩展、自带自定义桌面控制面板与在线模块商店/更新器的《模拟人生 4》模组框架。

- **GitHub 仓库**：https://github.com/tnagtoc/SimKit
- **当前包含模块**：
  - `schedules`（模拟人日程表）：24 小时可视化日程时间轴、强制吃饭（分层找现成食物/冰箱剩菜）、关闭自主做饭时彻底禁止偷吃优格等一切速食。

## 玩家安装方法（开箱即用，无需 Python）
1. 前往 [Releases](https://github.com/tnagtoc/SimKit/releases) 下载 `SimKit_Release.zip`。
2. 将压缩包内的 `SimKit` 文件夹解压到：
   `文档\Electronic Arts\The Sims 4\Mods\`
3. 在游戏「游戏选项 → 其他」中勾选「启用自定义内容和模组」与「允许脚本模组」，重启游戏。
4. 游戏内点击任意模拟人选择 **「SimKit 模组面板...」**（或按 `Ctrl+Shift+M` / 作弊框 `simkit.menu`）即可弹出面板；按 `Esc` 或关闭面板会自动切回游戏。
5. 推荐开启游戏画面「无边框全屏（Windowed Fullscreen）」以获得零闪烁体验。

## 面板内下载新模块与更新
- 打开面板左侧 **「模块中心 / 更新」** → 点击 **「检查在线更新」**，即可一键安装新模块、更新模块、更新核心引擎或热更新面板自身。
- 支持 **SHA-256 校验**、**游戏运行中暂存更新（关闭游戏后自动生效）**、**GitHub 下载加速代理设置**以及**离线导入 `.zip` 模块包**。

## 开发者：如何添加新模块并发布更新
1. 复制 `modules/_template` 为 `modules/<新模块id>`，编辑 `module.json`（填写 `id`、`name`、`version`、`description` 和 `schema`；使用 `ui_type: "schema"` 时面板会自动生成设置界面，无需改写 `.exe`）。
2. 运行一键构建脚本：
   ```powershell
   py build_and_deploy.py
   ```
3. 将生成的 `dist/release_repo/` 中的所有文件（`catalog.json`、`SimKit_Panel.exe`、`SimKit_Core.ts4script`、`SimKit_Core.package`、`module_*.zip`、`SimKit_Release.zip`）上传至 GitHub Release（Tag 为 `v1.0.0`，与 `build_and_deploy.py` 中 `SUITE_VERSION` 保持一致），并推送仓库根目录的 `catalog.json` 即可。
