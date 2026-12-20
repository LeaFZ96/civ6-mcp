# Civ6 Fair MP 只读联机版

适配 chenaotian/civ6-mcp 0.4.3 和 Windows Steam 版《文明 VI》。请先确认房间允许使用辅助 Mod。联机版使用本机 UI Mod 写入 Lua.log，Python 进程仅通过 stdio 向本地 Agent 提供查询。无需开启 FireTuner、联网服务或更改存档。

## 安装和检查

1. 将补丁解压到单独的目录，保留子目录。双击 `Install-MP.cmd`。默认项目位置为 `%USERPROFILE%\Documents\Skydive\civ6-mcp-main`。项目在其他位置时可将带 .venv 的项目目录拖到这个脚本上。安装器只新增文件，相同文件跳过，遇到不同内容会先停止。
2. 在游戏的“额外内容 → 模组”启用 **Civ6 Fair MP Advisor (UI)**。若列表还没更新，请重启游戏。进入 LAN 或互联网联机地图，使用本地存活人类玩家身份。大厅、观战、热座、云端、自动演示、地图编辑器和单人模式不输出对局。房间可能限制 UI Mod，安装后需要重新进入游戏地图。
3. 在原项目目录双击 `Check-MP.cmd`。看到 `"ok": true` 后，核对 `turn`、`player_id` 和 `visible_tiles`。该命令不显示具体战情。
4. 将原项目新生成的 `examples\codex-mp.toml` 中整段内容加入用户的 `%USERPROFILE%\.codex\config.toml`。若已有同名表，请替换该表而非追加。重启客户端。桌面客户端需允许读取本机 Lua.log 并启动本地 MCP。可用 `get_game_status` 确认。
5. 可以对 Agent 说“用 civ6_mp 查看我的城市、单位和所有当前可见地块，分批读取到最后一页，再建议本回合的生产与探索顺序。请把未知信息标为未知。”

默认 Mod 位置为 `%USERPROFILE%\Documents\My Games\Sid Meier's Civilization VI\Mods\Civ6FairMP`。若文档目录重定向，请从补丁目录执行以下 PowerShell 命令，并替换自定义目录。自定义日志路径也可在生成的 TOML 中修改。检查自定义日志时，在项目的 src 目录使用 `..\.venv\Scripts\python.exe -m civ6_fair_mcp.multiplayer --check --log "实际日志路径"`。

```powershell
$project = "$env:USERPROFILE\Documents\Skydive\civ6-mcp-main"
& "$project\.venv\Scripts\python.exe" -B -X utf8 .\multiplayer\install_mp.py --project $project --mods "实际的 Mods 目录" --log "实际的 Lua.log 路径"
```

## 支持的 9 个工具

| 工具 | 数据 |
|---|---|
| get_rules | 权限和参数范围 |
| get_game_status | 当前玩家、回合、可见格数、快照 ID |
| get_player_state | 己方经济、研究、单位与城市生产，有数据时包含战略资源 |
| get_visible_map | 当前可见地块，默认每页 64 格，最多 128 格。续页传入 next_offset 作为 offset 和原 snapshot_id |
| observe_area | 以 x、y 为中心查询半径 0 至 8 的六边形区域，只返回当前可见格 |
| get_diplomacy | 已遇见的主要文明与战争状态 |
| list_options | kind 取 research 或 civic |
| inspect_game | category 取 cities、units 或 own_resources |
| wait_for_change | 可传 snapshot_id，最长等待 10 秒 |

资源经玩家资源图层和解锁状态过滤，外方单位需要额外通过 IsUnitVisible，外方城市仅返回可见中心的基本字段。地块产出限游戏允许显示的普通地块与市中心。没有开启的可选能力返回缺失或 section_unavailable。不会读取迷雾内的实时详情，不缓存历史地图，不提供任意 Lua、代操作、外交交互、游戏弹窗控制或单人版全部 51 类查询。

## 刷新与排查

导出限频约 1.5 秒，常用事件触发刷新，遗漏的事件约 10 秒轮询一次，内容无变化时约 40 秒重发。后台暂停、游戏处理消息、日志缓冲和大地图会影响实际时间。超过 90 秒的旧日志或长时间无新帧会报错。原始 Lua.log 会保留本局历史战情，不要把整份日志发给其他玩家。

| 提示 | 操作 |
|---|---|
| log_not_found / log_unreadable | 检查 Windows 用户、文件路径和读取权限 |
| no_export / stale_log / stale_export | 确认已启用模组并已进入地图，核对 Lua.log 中有无 Civ6FairMP 前缀，检查游戏是否暂停或日志关闭 |
| not_network_player / loading / closed | 等待联机地图加载完成，确认本机身份 |
| capture_failed / too_large | 游戏 API 未适配或超出帧大小限制，检查 Lua.log 的 Mod 加载错误 |
| incomplete_frame / invalid_frame / invalid_snapshot | 等待下一份完整快照，持续报错时检查日志是否截断及模组版本 |
| snapshot_changed | 丢弃前一次分页结果，从第 0 页开始重新读取 |

## 实机验收

在允许该模组的私人联机局测试。进入地图后对照状态，移动侦察兵，确认新的视野和已消失的单位。比较己方城市产出与科技，点结束回合，核对新回合号。退出至大厅后，确认服务返回 closed 或不可用。网络重连或更换玩家时也应重新核对身份。原项目单人模式仍使用原命令运行。

## 测试和卸载

本补丁的离线验证覆盖真实 Lua 脚本配模拟游戏 API、可见性拒读、中文分块、失效和分页，以及原版 MCP SDK 的 stdio 子进程。未经过双人实机验证。安装后，具备项目 test 依赖的环境可执行 `uv run --extra test python -m pytest -q tests/test_multiplayer.py`。本机缺少可选的 Lupa 时，可用兼容 Lua 5.1 的独立解释器运行同一模拟脚本。

停用该 Mod 并移除配置中的 civ6_mp 表即可停止运行。要彻底卸载，可移走 Mods 下的 Civ6FairMP，以及原项目新增的 multiplayer 目录、src/civ6_fair_mcp/mp_snapshot.py、src/civ6_fair_mcp/multiplayer.py、examples/codex-mp.toml、tests/test_multiplayer.py、MULTIPLAYER.md 和 Check-MP.cmd。确认这些文件均来自本补丁后再操作。
