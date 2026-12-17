# QQ 官机增强 (QQ Official Plus)

![:name](https://count.getloli.com/@astrbot_plugin_qq_official_plus?name=astrbot_plugin_qq_official_plus&theme=miku&padding=7&offset=0&align=top&scale=1&pixelated=1&darkmode=auto)

面向 AstrBot 的 QQ 官方机器人（`qq_official` / `qq_official_webhook`）增强插件，提供官机 API v2 全量封装、按 AppID 隔离的 `OpenID ↔ QQ 号` 统一验证与自动匹配体系、纯 HTTPS 网页扫码同步、聊天上下文真实 QQ 注入、跨插件公共 API 与可视化管理后台。

## 已知限制
- 需要一个和 BOT 在同一个群的 QQ 号定期扫码登录（[QQ 群管网页](https://qun.qq.com/)），来获取用于匹配 QQ 号和 OpenID 的信息（已支持通过 `qun.qq.com/cgi-bin/qun_info` 拉取普通成员群，不再强制要求群主/管理员权限）
- 登录凭据有效期只有大约两天，目前暂未发现可以自动续期的方法
  - 插件会缓存获取到的信息，但是如果有新用户在网页登录失效期间进群并发言，由于缺少数据会无法自动匹配QQ号

## 功能

- **多官机自动发现与隔离**：自动识别 AstrBot 中所有 `qq_official` 与 `qq_official_webhook` 适配器实例，自动从官方 `GET /users/@me` 的 `share_url` 提取 Bot 真实 QQ 号；所有身份映射与群配对按 `AppID` 隔离存储于单一 SQLite 数据库，实例改名或切换 WebSocket / Webhook 不丢数据。
- **纯 HTTPS 网页扫码与持久化登录态**：后端直接通过 HTTPS 完成 `qun.qq.com` 扫码登录（无需浏览器 或 OneBot适配器），抓取群列表、群成员真实 QQ 快照、好友列表及 `admin.qun.qq.com` 群简介；登录态自动持久化至后端数据目录，重启后自动恢复。
- **多维度统一验证与自动匹配**：
  - **自动群配对**：综合 Bot 在群存在性、Bot 入群时间戳、Bot 管理员状态、群名、群简介/分类/标签、群人数与已确认成员重合度，自动完成 `group_openid ↔ 真实群号` 配对。
  - **自动成员匹配**：结合 **头像像素相似度（dHash + RGB 缩略图 MAD，零官机接口权限即可比对）**、入群时间、发言时间、群名片、昵称与群角色六维信号，按可配置置信度阈值自动确认高置信映射。
- **官机 API v2 封装与可视化管理**：复用 AstrBot 适配器鉴权，保留 HTTP 状态码、腾讯业务错误码与 `X-Tps-trace-ID`；内置单聊自定义菜单（`/v2/menu`，支持一级项、折叠子菜单、开关、跳转链接的可视化与 JSON 双模式编辑）与指令面板（`/v2/panels`）管理。
- **聊天上下文 QQ 号注入**：通过 `@filter.on_llm_request` 将已确认的发送者 QQ 号（及可选群号、被 `@` 成员 QQ 号）以 `<system_reminder>` 注入 `extra_user_content_parts`，不破坏 AstrBot 会话键、权限体系与 Prompt Cache；支持按会话 UMO / 群号配置黑白名单。
- **插件间公共 API**通过 AstrBot 的 `qq-official-api` 服务提供身份解析与官机 v2 接口。


## 快速开始

1. 安装并启用本插件后，打开 AstrBot WebUI 左侧边栏的 **「QQ 官机增强」**。
2. 顶部栏会自动列出已发现的 QQ 官机实例，并自动拉取 Bot 昵称、头像与 QQ 号。
3. 切换到 **「群配对与同步」**，点击 **「扫码登录」** 使用手机 QQ 扫码登录 `qun.qq.com`（登录态会自动保存，重启无需重复扫码）。
4. 登录后默认每 12 小时同步好友、群列表和已加入群的成员名单及完整群资料。也可点击 **「刷新群列表」**，勾选目标群后点击 **「抓取所选群成员」**。
5. 开启自动配对与自动匹配后，群号配对与成员 `OpenID ↔ QQ 号` 识别会在同步或群内发言时自动完成；也可随时在界面中查看证据明细、手动微调或一键确认。所有运行配置均集中在管理后台的 **「配置」** 标签页中，保存后立即热生效，无需重载插件。


## 管理后台

| 页面 | 说明 |
| :--- | :--- |
| **身份映射** | 查看、检索、筛选、手动新增/编辑、导入/导出 `OpenID ↔ QQ 号` 映射；支持已观测未映射成员头像一键匹配与高置信批量确认，悬停即可双头像对比。 |
| **群配对与同步** | `qun.qq.com` 扫码登录与会话管理、管理员群列表与好友列表抓取、自动群配对建议与确认、单群多信号成员匹配预览与写回。 |
| **Bot 与菜单面板** | 查看 Bot 实时资料与已加入频道、查看/覆盖 Bot 真实 QQ；可视化或 JSON 编辑单聊自定义菜单（`/v2/menu`，支持折叠子菜单）与指令面板（`/v2/panels`）。 |
| **接口诊断** | 分栏测试 **官机 API v2** 与 **QQ 网页端接口**（`qun.qq.com`、`admin.qun.qq.com`、`q.qlogo.cn`）的真实连通性、权限状态与原始返回体。 |
| **配置** | 集中管理聊天注入、自动拉取与发现、匹配阈值与网络超时等全部设置，支持热生效与一键恢复默认。 |

## 统一验证与自动匹配体系

### 群配对信号（`group_openid ↔ 真实群号`）

| 信号维度 | 官机侧来源 | 网页侧来源 |
| :--- | :--- | :--- |
| Bot 存在性 | `/users/@me` 解析的 `robot_uin` / 昵称 | `qun_info/get_group_members_new` / `search_group_members` 成员列表 |
| Bot 入群时间 | `/v2/groups/{group_openid}/bot_state` | Bot 在群成员列表中的 `join_time` |
| Bot 管理员身份 | `/v2/groups/{group_openid}/bot_state` | Bot 在群成员列表中的 `role` |
| 群主身份 | `/v2/groups/{group_openid}/info`（`owner_openid`） | 群列表 / 群资料中的群主真实 QQ 号（已确认映射或公开头像比对） |
| 群基础资料 | `/v2/groups/{group_openid}/info`（群名、人数、简介、分类、标签） | `qun_info/get_group_info_all`（含群名、群主、人数/上限、简介、分类、标签、建群时间），降级回退 `admin.qun.qq.com` 群简介。 |
| 成员重合度 | 已确认用户映射与观测成员 | 群成员快照 |

### 成员匹配信号（`user_openid / member_openid ↔ QQ 号`）

| 信号维度 | 说明 |
| :--- | :--- |
| **头像像素比对** | 对比官机公开头像 `q.qlogo.cn/qqapp/{appid}/{openid}/100`（零 API 权限、非好友可用）与 QQ 头像 `q1.qlogo.cn/g?b=qq&nk={qq}&s=100` 的 64 位 dHash 及 16×16 RGB 缩略图 MAD，自动过滤默认企鹅头像防止误判。 |
| **入群时间 / 发言时间** | 比对观测记录的入群时间与最近发言时间戳（误差窗口可在配置中调整）。 |
| **群名片 / 昵称 / 角色** | 比对事件或 `/v2/users/{user_openid}/info` 采集的昵称、群名片与管理员角色。 |

> [!note]
> 达到 **自动确认置信度阈值**（默认 `80%`）且无冲突的候选会自动写入为 `confirmed`；低于阈值时保留为 `candidate` 等待人工复核。已确认记录受保护，不会被后续自动匹配覆盖。

## 官机 API v2 覆盖范围

完整接口列表、参数、响应信封、错误码与跨插件调用示例详见 [QQ 官机 API v2 支持文档](docs/official-api-v2.md)。

| 分类 | 接口 | 说明 |
| :--- | :--- | :--- |
| Bot 与用户 | `GET /users/@me`、`GET /users/@me/guilds`、`GET /v2/users/{user_openid}/info`、`POST /v2/generate_url_link`、`POST /v2/users/{user_openid}/stream_messages`、`DELETE /v2/users/{user_openid}/messages/{message_id}` | `/users/@me` 含 `share_url`（可直接提取 `robot_uin`）；`/v2/users/{user_openid}/info` 仅对与 Bot 为好友的用户有效（非好友返回 `40184001`）。 |
| 素材管理 | `GET /v2/media-images`、`POST /v2/media-images/prepare`、`POST /v2/media-images/complete`、`DELETE /v2/media-images/{image_id}/delete` | 上传并管理 Markdown 消息使用的 `qqbot-media://` 图片素材。 |
| 菜单与面板 | `GET/PUT /v2/menu`、`GET/POST/PUT/DELETE /v2/panels`、`PUT /v2/panels/{panel_id}/target` | 支持 `send_message`、`link`、`menu`（最多 5 个子菜单项）、`switch` 及分场景面板目标管理。 |
| 群资料与公告 | `GET /v2/groups/{group_openid}/info`、`GET /v2/groups/{group_openid}/bot_state`、`GET /v2/groups/{group_openid}/announces`、`DELETE /v2/groups/{group_openid}/messages/{message_id}` | 正常可用，返回群名、人数、简介、分类、标签、`owner_openid`、`union_group_openid`、群公告列表与 Bot 入群时间/管理员权限状态。 |
| 群成员与群管 | 群成员列表、成员详情、禁言查询/设置、批量移除、黑名单、入群申请审批、自动审批策略及白名单 | 完整封装并透传错误码与 `trace_id`；其中部分接口（如群成员列表、成员详情、群黑名单）目前在腾讯侧属于内测/需额外权限范围。 |

## 配置说明

所有配置位于 **「QQ 官机增强 → 配置」** 页面并持久化在插件数据目录的 `settings.json`：

| 分组 | 主要配置项 | 默认值 | 说明 |
| :--- | :--- | :--- | :--- |
| **聊天注入** | `mode` | `follow_identifier` | 控制注入时机：`follow_identifier`（跟随 AstrBot 识别发送者配置）、`always`、`disabled`。 |
| | `temp_only` / `include_group_qq` / `include_mentions` | `false` / `true` / `false` | 控制是否仅临时注入、是否附带群号及被 `@` 成员 QQ 号。 |
| | `group_whitelist` / `group_blacklist` | `[]` / `[]` | 支持从 AstrBot 已有会话下拉筛选或直接输入 UMO / 群号 / `group_openid` 回车添加。 |
| **自动拉取与发现** | `record_groups_from_events` / `record_members_from_events` | `true` / `true` | 收到官机消息时自动登记群聊与成员观测信息。 |
| | `auto_fetch_group_info` / `enrich_from_user_info_api` | `true` / `true` | 自动补全群资料与好友用户资料（1 小时冷却防刷频）。 |
| | `auto_pair_groups_on_sync` / `auto_match_on_message` | `true` / `true` | 同步群快照时自动高置信配对群号；未确认成员发言时自动尝试匹配真实 QQ。 |
| **匹配与自动确认** | `enable_avatar_matching` | `true` | 启用头像像素指纹比对。 |
| | `auto_confirm_enabled` / `auto_confirm_threshold` | `true` / `0.80` | 启用高置信自动确认及置信度阈值（`50% ~ 100%`）。 |
| | `join_time_tolerance_seconds` / `speak_time_tolerance_seconds` | `5` / `15` | 入群时间与发言时间匹配容差（秒）。 |
| **扫码与网络** | `request_timeout_sec` / `qr_poll_timeout_sec` | `15` / `180` | HTTP 请求超时与网页扫码二维码有效期（秒）。 |
| | `full_sync_hours` | `12` | 定时同步好友、群列表和已加入群的成员名单及群资料。设为 `0` 关闭自动全量同步。 |
| | `refresh_on_member_change` | `true` | 收到官机群成员加入或退出事件后，刷新已配对群的成员名单。 |
| | `admin_sessions` | `[]` | 网页登录失效时接收提醒的 AstrBot 会话列表。留空不发送。 |

## 插件间公共 API

在调用时通过 AstrBot 的服务注册表获取 `qq-official-api`。重新获取句柄即可调用热重载后的提供方。

```python
from astrbot.api.star import ServiceUnavailableError

try:
    api = await self.context.service.require(
        "railgun19457/astrbot_plugin_qq_official_plus", "qq-official-api", timeout=0
    )
    mapping = await api.get_mapping(event.get_platform_id(), event.get_sender_id())
except ServiceUnavailableError:
    mapping = None
```

`get_mapping()` 返回含 `qq`、`status`、`source` 等字段的字典，缺少记录时返回 `None`。`list_official_bots()` 返回字典列表。调用官机 v2 接口或写入映射时，结果字典包含 `ok`、`code`、`message`、`data`、`http_status`、`qq_code` 和 `trace_id`。从旧版迁移时，将 `plugin.public_api` 换成服务句柄，并将 `mapping.qq`、`res.ok` 等属性访问改为 `mapping["qq"]`、`res["ok"]`。

完整方法签名见 [服务契约](service_protocol.py)。需要类型检查和补全时，可以将 [类型存根](contract/qq-official-api/__init__.pyi) 复制到调用方的 `typings/qq_official_contract/__init__.pyi`，并在 `TYPE_CHECKING` 下导入 `QQOfficialService`。

如果消费插件必须依赖官机增强才能运行，可在消费方的 `metadata.yaml` 声明硬依赖。下例假设调用方验证了 `0.3.x` 的兼容性。

```yaml
astrbot_version: ">=4.30.4"
dependencies:
  railgun19457/astrbot_plugin_qq_official_plus: ">=0.3,<0.4"
```

| 分类 | 主要方法 |
| :--- | :--- |
| 实例路由 | `list_official_bots()`、`resolve_appid(target)` |
| 身份与群号映射 | `resolve_qq`、`resolve_openid`、`batch_resolve_qq`、`resolve_group_qq`、`resolve_group_openid`、`get_mapping`、`upsert_mapping` |
| Bot、用户与单聊 | `get_bot_info`、`get_bot_guilds`、`get_user_info`、`generate_url_link`、`recall_c2c_message`、`send_c2c_stream_message` |
| 素材管理 | `list_media_images`、`prepare_media_image`、`complete_media_image`、`delete_media_image` |
| 群管理、公告与审批 | `get_group_info`、`get_group_bot_state`、`get_group_announces`、`recall_group_message`、`get_group_members`、`get_group_member`、`get_group_mute_setting`、`set_group_member_mute`、`batch_remove_group_members`、`get_group_blacklist`、`modify_group_blacklist`、`get_join_requests`、`approve_join_request`、`list/create/update/delete/execute_join_strategy`、`modify_join_strategy_whitelist` |
| 菜单与面板 | `get_menu`、`put_menu`、`list_panels`、`create_panel`、`get_panel`、`update_panel`、`delete_panel`、`update_panel_targets` |
| 原始透传 | `request(target, method, path, params=..., json_body=...)` |

> `target` 参数均同时兼容 AstrBot 的 `platform_id` 与官机 `appid`。

## 数据存储

插件数据保存在 `data/plugin_data/astrbot_plugin_qq_official_plus/`：

- `qq_official_plus.db`：SQLite 数据库，保存多官机注册表、用户映射、群配对、观测成员、网页成员/好友快照与头像指纹缓存。
- `settings.json`：管理后台配置页保存的插件配置。
- `web_groups.json`：扫码账号的群列表和群内身份缓存，供权限判断与离线群配对使用。
- `web_qun_session.json`：`qun.qq.com` 持久化登录凭证（仅后端读写，权限 `0600`，退出登录或失效时自动删除）。

## 开发

### 页面构建

WebUI 页面使用 Vue 3 + Vuetify 3，源码位于 `frontend/`，构建产物位于 `views/dashboard/`。

修改 `frontend/` 后必须重新构建并提交产物，插件安装流程不会执行构建：

```bash
cd frontend
npm install
npm run build
```

页面运行在 AstrBot Plugin View 的 sandbox iframe 中，所有请求经 `window.AstrBotPluginView` 桥接（见 `frontend/src/bridge.js`）；图标使用 `@mdi/js` 并以 `$alias` 形式引用。

### 代码检查

```bash
ruff format .
ruff check .
```
