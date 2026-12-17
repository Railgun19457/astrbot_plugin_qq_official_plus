# QQ 官机 API v2 支持文档

本文档说明 `astrbot_plugin_qq_official_plus` 已封装并对外暴露的全部 QQ 官方机器人 API v2 接口、参数约定、返回结构、权限状态与调用示例。

---

## 1. 调用方式与鉴权

插件直接复用 AstrBot 已启用的 `qq_official`（WebSocket）或 `qq_official_webhook`（Webhook）适配器的凭据与 HTTP 会话（自动随适配器区分正式环境 `api.sgroup.qq.com` 与沙箱环境 `sandbox.api.sgroup.qq.com`），无需重复配置 AppID / AppSecret。

其他 AstrBot 插件可通过服务注册表获取 `qq-official-api` 句柄调用下述全部方法：

```python
from astrbot.api.star import ServiceUnavailableError

try:
    api = await self.context.service.require(
        "railgun19457/astrbot_plugin_qq_official_plus",
        "qq-official-api",
        timeout=0,
    )
except ServiceUnavailableError:
    api = None
```

- 所有接口的第一个参数 `target` 均同时兼容 AstrBot 的 **`platform_id`** 和官机 **`appid`**。
- 完整类型契约见 [service_protocol.py](../service_protocol.py)，独立类型存根见 [contract/qq-official-api/\_\_init\_\_.pyi](../contract/qq-official-api/__init__.pyi)。

---

## 2. 统一响应信封与错误码

所有官机 API v2 方法均返回统一字典（`OfficialAPIResponse`）：

| 字段 | 类型 | 说明 |
| :--- | :--- | :--- |
| `ok` | `bool` | 本次上游调用是否成功（HTTP `< 400` 且腾讯业务码为空或 `0`）。 |
| `code` | `str` | 插件归一化状态码，见下表。 |
| `message` | `str` | 人类可读的状态或上游错误信息。 |
| `data` | `Any` | 腾讯接口返回的原始 JSON 数据（或聚合结果）。 |
| `http_status` | `int \| None` | 上游 HTTP 状态码。 |
| `qq_code` | `int \| None` | 腾讯原始业务错误码（如 `11253`、`40184001`）。 |
| `trace_id` | `str \| None` | 响应头 `X-Tps-trace-ID`，用于向腾讯开放平台排查问题。 |

### 常见归一化状态码（`code`）

| `code` | 含义与典型触发原因 |
| :--- | :--- |
| `ok` | 调用成功。 |
| `no_permission` | HTTP `401/403` 或腾讯码 `11253 / 11254 / 11260 / 11262`（应用无接口访问权限或未获内测白名单）。 |
| `group_permission_disabled` | 腾讯码 `40103012 / 40103013`（群主未授权机器人对应群管权限）。 |
| `not_found` | HTTP `404`（目标资源不存在或路径不支持）。 |
| `rate_limited` | HTTP `429`（触发腾讯开放平台频控限制）。 |
| `platform_not_found` | 未找到 `target` 对应的在线 `qq_official` / `qq_official_webhook` 适配器。 |
| `client_unavailable` | 适配器尚未完成初始化或底层 HTTP 会话已关闭。 |
| `invalid_param` | 本地参数校验失败（例如 `path` 未以 `/` 开头）。 |
| `api_error` | 其他上游业务错误（如非好友查询 `/v2/users/{oid}/info` 返回 `40184001`）。 |
| `network_error` | 网络连接或超时异常。 |

> 可在 AstrBot WebUI **「QQ 官机增强 → 接口诊断」** 页面一键实测当前 Bot 对各只读接口的实际连通性与权限状态。

---

## 3. 已封装接口清单

> 「权限 / 状态」列说明：
> - **常规可用**：已认证官机默认可用（群管写操作仍需机器人在目标群为管理员并获群主授权）。
> - **好友限制**：仅目标用户与机器人为好友时可正常返回。
> - **内测 / 需白名单**：腾讯开放平台侧灰度或需单独申请权限，普通机器人调用通常返回 `11253`。

### 3.1 Bot 信息与频道

| 服务方法 | HTTP 方法与路径 | 参数说明 | 权限 / 状态 | 说明 |
| :--- | :--- | :--- | :--- | :--- |
| `get_bot_info(target)` | `GET /users/@me` | — | 常规可用 | 获取机器人资料，响应含 `share_url`（插件自动从中解析 `robot_uin` 作为 Bot 真实 QQ 号）。 |
| `get_bot_guilds(target, *, before="", after="", limit=100)` | `GET /users/@me/guilds` | `before` / `after` 游标；`limit` 范围 `1–100` | 常规可用 | 获取机器人已加入的频道列表。 |

### 3.2 单聊用户、分享链接、撤回与流式消息

| 服务方法 | HTTP 方法与路径 | 参数说明 | 权限 / 状态 | 说明 |
| :--- | :--- | :--- | :--- | :--- |
| `get_user_info(target, user_openid)` | `GET /v2/users/{user_openid}/info` | `user_openid` | 好友限制 | 获取用户昵称、头像、`allow_proactive_msg` 等；非好友通常返回 `40184001`。 |
| `generate_url_link(target, *, callback_data="")` | `POST /v2/generate_url_link` | `callback_data`（可选，最长 32 字符） | 常规可用 | 生成加机器人好友的分享链接，用户添加时透传 `callback_data`。 |
| `recall_c2c_message(target, user_openid, message_id)` | `DELETE /v2/users/{user_openid}/messages/{message_id}` | `user_openid`、`message_id` | 常规可用 | 撤回机器人在单聊中发出的消息。 |
| `send_c2c_stream_message(target, user_openid, payload)` | `POST /v2/users/{user_openid}/stream_messages` | `user_openid`、`payload`（流式消息体字典） | 常规可用 | 单聊流式发送消息（支持原地逐段更新输出）。 |

### 3.3 Markdown 图片素材管理

用于在发送 Markdown 消息前将图片上传至腾讯平台获取 `qqbot-media://` 引用（支持 png/jpeg/gif/webp，单张 ≤ 10MB）。

| 服务方法 | HTTP 方法与路径 | 参数说明 | 权限 / 状态 | 说明 |
| :--- | :--- | :--- | :--- | :--- |
| `list_media_images(target, *, cursor="", limit=20)` | `GET /v2/media-images` | `cursor` 分页游标；`limit` 范围 `1–50` | 常规可用 | 查询当前机器人有效图片素材列表与总数。 |
| `prepare_media_image(target, payload)` | `POST /v2/media-images/prepare` | `payload`（申请上传请求体） | 常规可用 | 申请上传，获取 `presigned_url` 与 `upload_id`（随后需向 `presigned_url` 发起 HTTP `PUT` 直传二进制）。 |
| `complete_media_image(target, payload)` | `POST /v2/media-images/complete` | `payload`（含 `upload_id`） | 常规可用 | 确认上传完成，获取 `image_id` 与 `qqbot-media://` 引用。 |
| `delete_media_image(target, image_id)` | `DELETE /v2/media-images/{image_id}/delete` | `image_id` | 常规可用 | 删除指定图片素材并释放配额。 |

### 3.4 群资料、机器人状态、群公告与消息撤回

| 服务方法 | HTTP 方法与路径 | 参数说明 | 权限 / 状态 | 说明 |
| :--- | :--- | :--- | :--- | :--- |
| `get_group_info(target, group_openid)` | `GET /v2/groups/{group_openid}/info` | `group_openid` | 常规可用 | 获取群名、人数、简介、分类、标签，以及 **`owner_openid`、`owner_union_openid`、`union_group_openid`**。插件自动持久化 `owner_openid` 并用于群配对与群主身份绑定。 |
| `get_group_bot_state(target, group_openid)` | `GET /v2/groups/{group_openid}/bot_state` | `group_openid` | 常规可用 | 获取机器人在群内的角色、入群时间（`joined_at`）、主动消息/接收范围设置及 `admin_permissions`（`remove_member` / `recall_others_message` / `at_all_members` 授权状态）。 |
| `get_group_announces(target, group_openid, *, cursor="", limit=10)` | `GET /v2/groups/{group_openid}/announces` | `group_openid`；`cursor` 游标；`limit` 范围 `1–50` | 常规可用 | 分页查询群公告与入群须知列表（含内容、发布时间、`publisher_openid`、`publisher_name`、已读数、图片等）。 |
| `recall_group_message(target, group_openid, message_id)` | `DELETE /v2/groups/{group_openid}/messages/{message_id}` | `group_openid`、`message_id` | 常规可用 | 撤回群消息（撤回他人消息需机器人为群管理员且已获 `recall_others_message` 授权）。 |

### 3.5 群成员、禁言、移除与黑名单

| 服务方法 | HTTP 方法与路径 | 参数说明 | 权限 / 状态 | 说明 |
| :--- | :--- | :--- | :--- | :--- |
| `get_group_members(target, group_openid, *, cursor="", fetch_all=False)` | `GET /v2/groups/{group_openid}/members` | `cursor` 放查询串；`fetch_all=True` 自动翻页（上限 200 页）并去重聚合 | 内测 / 需白名单 | 获取群成员列表。`fetch_all=True` 时 `data` 返回 `{"members": [...], "pages": N, "truncated": bool}`。 |
| `get_group_member(target, group_openid, member_openid)` | `GET /v2/groups/{group_openid}/members/{member_openid}` | `group_openid`、`member_openid` | 内测 / 需白名单 | 获取单个群成员信息与角色。 |
| `get_group_mute_setting(target, group_openid)` | `GET /v2/groups/{group_openid}/restrict_chat_setting` | `group_openid` | 常规可用 | 查询群全体禁言规则与单成员禁言状态。 |
| `set_group_member_mute(target, group_openid, members)` | `POST /v2/groups/{group_openid}/restrict_chat_setting` | `members`: 成员禁言配置列表 | 需群管理权限 | 设置或解除指定群成员禁言。 |
| `batch_remove_group_members(target, group_openid, member_openids)` | `POST /v2/groups/{group_openid}/batch_remove_members` | `member_openids`（单次最多 20 人） | 需群管理权限 | 批量移出群成员（需获 `remove_member` 授权）。 |
| `get_group_blacklist(target, group_openid, *, cursor="", limit=20)` | `GET /v2/groups/{group_openid}/member_blacklist` | `cursor` 游标；`limit` 范围 `1–100` | 内测 / 需白名单 | 查询群黑名单列表。 |
| `modify_group_blacklist(target, group_openid, *, op, member_openids)` | `POST /v2/groups/{group_openid}/member_blacklist` | `op`（添加/移除操作类型）、`member_openids` | 内测 / 需白名单 | 添加或移除群黑名单成员。 |

### 3.6 入群申请审批与自动审批策略

| 服务方法 | HTTP 方法与路径 | 参数说明 | 权限 / 状态 | 说明 |
| :--- | :--- | :--- | :--- | :--- |
| `get_join_requests(target, group_openid, *, cursor="", limit=20)` | `GET /v2/groups/{group_openid}/join_request_list` | `cursor` 游标；`limit` 范围 `1–50` | 常规可用 | 拉取待处理的入群申请列表。 |
| `approve_join_request(target, group_openid, member_openid, *, op, join_request_id="", reject_reason="", add_to_member_blacklist=False)` | `POST /v2/groups/{group_openid}/approval_join_request/{member_openid}` | `op`（同意/拒绝）、可选申请 ID、拒绝理由、是否拉黑 | 需群管理权限 | 审批单条入群申请。 |
| `list_join_strategies(target, *, cursor="", limit=20)` | `GET /v2/groups/join_approval_strategy` | `cursor` 游标；`limit` 范围 `1–50` | 常规可用 | 查询入群自动审批策略列表。 |
| `create_join_strategy(target, payload)` | `POST /v2/groups/join_approval_strategy` | `payload`（策略配置字典） | 常规可用 | 创建入群自动审批策略。 |
| `update_join_strategy(target, strategy_id, payload)` | `PATCH /v2/groups/join_approval_strategy/{strategy_id}` | `strategy_id`、`payload` | 常规可用 | 修改已有自动审批策略。 |
| `delete_join_strategy(target, strategy_id)` | `DELETE /v2/groups/join_approval_strategy/{strategy_id}` | `strategy_id` | 常规可用 | 删除指定自动审批策略。 |
| `execute_join_strategy(target, strategy_id)` | `POST /v2/groups/join_approval_strategy/{strategy_id}/execute` | `strategy_id` | 常规可用 | 立即执行指定自动审批策略。 |
| `modify_join_strategy_whitelist(target, strategy_id, *, op, whitelist_users)` | `POST /v2/groups/join_approval_strategy/{strategy_id}/whitelist_users` | `strategy_id`、`op`、`whitelist_users`（QQ 号列表） | 常规可用 | 维护自动审批策略的白名单 QQ 号。 |

### 3.7 单聊自定义菜单与指令面板

以下接口同时在 WebUI **「QQ 官机增强 → Bot 与菜单面板」** 中提供可视化管理界面：

| 服务方法 | HTTP 方法与路径 | 参数说明 | 权限 / 状态 | 说明 |
| :--- | :--- | :--- | :--- | :--- |
| `get_menu(target)` | `GET /v2/menu` | — | 常规可用 | 查询单聊全局自定义菜单配置。 |
| `put_menu(target, menu)` | `PUT /v2/menu` | `menu`（支持传 `{"menu": ...}` 或直接传内部 `menu` 对象） | 常规可用 | 覆盖更新单聊全局自定义菜单。 |
| `list_panels(target, *, scope, cursor="", limit=20)` | `GET /v2/panels` | `scope`（如 `group` / `c2c`）；`cursor`；`limit` 范围 `1–50` | 常规可用 | 分场景查询指令面板列表。 |
| `create_panel(target, payload)` | `POST /v2/panels` | `payload`（指令面板定义） | 常规可用 | 创建指令面板。 |
| `get_panel(target, panel_id)` | `GET /v2/panels/{panel_id}` | `panel_id` | 常规可用 | 查询单个指令面板详情。 |
| `update_panel(target, panel_id, panel)` | `PUT /v2/panels/{panel_id}` | `panel_id`、`panel`（兼容外层或内层 `panel` 结构） | 常规可用 | 修改指令面板内容。 |
| `delete_panel(target, panel_id)` | `DELETE /v2/panels/{panel_id}` | `panel_id` | 常规可用 | 删除指令面板。 |
| `update_panel_targets(target, panel_id, *, op, user_openids=None, group_openids=None)` | `PUT /v2/panels/{panel_id}/target` | `op`（`add` / `del`）、目标用户/群 OpenID 列表 | 常规可用 | 为指令面板绑定或解绑作用对象。 |

### 3.8 通用原始透传接口

对于尚未单独封装的官方接口（如大文件分片上传 `/v2/groups/{group_id}/upload_prepare`、`/v2/users/{user_id}/upload_prepare`、按钮回调响应 `PUT /interactions/{interaction_id}`、频道相关接口或腾讯后续新增的接口），可直接通过 `request()` 透传调用：

| 服务方法 | 说明 |
| :--- | :--- |
| `request(target, method, path, *, params=None, json_body=None)` | 复用机器人鉴权发送任意 `GET / POST / PUT / PATCH / DELETE` 请求；`path` 必须以 `/` 开头，返回同样的 `OfficialAPIResponse` 信封。 |

---

## 4. 调用示例

```python
from astrbot.api.star import ServiceUnavailableError

async def example(context, platform_id: str, group_openid: str, message_id: str):
    try:
        api = await context.service.require(
            "railgun19457/astrbot_plugin_qq_official_plus",
            "qq-official-api",
            timeout=0,
        )
    except ServiceUnavailableError:
        return

    # 1. 查询群公告列表
    announces = await api.get_group_announces(platform_id, group_openid, limit=10)
    if announces["ok"]:
        items = announces["data"].get("announces", [])

    # 2. 撤回群消息
    recalled = await api.recall_group_message(platform_id, group_openid, message_id)
    if not recalled["ok"]:
        print(recalled["code"], recalled["qq_code"], recalled["trace_id"])

    # 3. 生成带回调参数的加好友分享链接
    link_res = await api.generate_url_link(platform_id, callback_data="bind_demo")
    share_url = (link_res["data"] or {}).get("data", {}).get("url") if link_res["ok"] else None

    # 4. 透传调用任意官方接口（例如按钮回调响应）
    await api.request(
        platform_id,
        "PUT",
        f"/interactions/{interaction_id}",
        json_body={"code": 0},
    )
```
