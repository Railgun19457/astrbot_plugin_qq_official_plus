# QQ 官机增强 (`astrbot_plugin_qq_official_plus`)

为 AstrBot 补齐 QQ 官方机器人（`qq_official` / `qq_official_webhook`）v2 接口封装、多官机隔离的 `OpenID ↔ QQ 号` 身份映射中心、纯 HTTPS 网页扫码同步与可视化管理后台。

## 主要功能

- **多官机自动发现与隔离**：自动枚举已加载的 `qq_official` 与 `qq_official_webhook` 适配器；所有映射与群配对数据存在单一 SQLite 数据库中并按 `AppID` 隔离，实例改名或切换 WebSocket/Webhook 不丢数据。
- **官机 API v2 全量封装**：直接复用 AstrBot 适配器鉴权，完整保留 HTTP 状态码、腾讯业务错误码（如 `11253`、`40103012`）与 `X-Tps-trace-ID`，覆盖：
  - Bot 详情、频道列表、用户基本信息
  - 全局自定义菜单（`/v2/menu`）与指令面板（`/v2/panels`）全套 CRUD 及关联目标管理
  - 群信息、Bot 群内状态、群成员列表（兼容 Query `cursor` 与自动翻页）、成员详情、禁言查询/设置、批量移除、黑名单查询/操作、入群申请列表与审批
  - 入群自动审批策略全套管理与白名单维护
- **纯 HTTPS 扫码抓取与自动匹配**：
  - 后端纯 HTTPS 获取 QQ 群管理网页（`qun.qq.com`）登录二维码并完成回跳，抓取群列表与真实 QQ 号成员快照（无需浏览器或 NapCat）。
  - 支持基于 **Bot 真实 QQ/昵称在群成员列表中存在 + Bot 管理员身份一致性 + 群名 + 群人数 + 成员重合度** 的自动群号匹配。
  - 支持基于 **入群时间 + 昵称/群名片** 的成员交叉匹配，提供预览、冲突告警与一键确认，低置信结果绝不覆盖已确认记录。
- **聊天上下文 QQ 号注入**：通过 `@filter.on_llm_request` 将已确认的发送者 QQ 号（及可选群号、被 `@` 成员 QQ 号）以 `<system_reminder>` 注入 `extra_user_content_parts`，不破坏 AstrBot 会话键、权限校验与 LLM Prompt Cache。
- **可视化管理后台（AstrBot Plugin View）**：内置 `pages/dashboard`，包含「身份映射」「群配对与同步」「Bot 与菜单面板」「接口诊断」四个页面。

## 跨插件调用 (`public_api`)

其他插件可动态获取本插件的 `public_api`（避免热重载后持有旧引用）：

```python
meta = self.context.get_registered_star("astrbot_plugin_qq_official_plus")
api = getattr(meta.star_cls, "public_api", None) if meta and meta.activated else None
if api:
    # 严格只返回已确认的真实 QQ 号（未确认或不存在返回 None）
    qq = await api.resolve_qq(event.get_platform_id(), event.get_sender_id())
    # 调用官机群管接口
    res = await api.get_group_members(event.get_platform_id(), group_openid, fetch_all=True)
```

## 前端开发与构建

```bash
cd frontend
npm install
npm run build
```

构建产物输出至 `pages/dashboard/`。
