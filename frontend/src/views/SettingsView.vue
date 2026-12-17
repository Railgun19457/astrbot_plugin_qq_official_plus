<template>
  <div class="config-page">
    <div v-if="loading && !loaded" class="loading-wrap">
      <v-progress-circular indeterminate color="primary" />
    </div>

    <div v-else class="config-layout">
      <!-- Left Navigation Rail -->
      <aside class="panel-card config-nav">
        <div class="config-nav__title">插件配置</div>
        <button
          v-for="item in sections"
          :key="item.value"
          type="button"
          class="config-nav__item"
          :class="{ 'config-nav__item--active': activeSection === item.value }"
          @click="activeSection = item.value"
        >
          <v-icon :icon="item.icon" size="18" />
          <span class="config-nav__label">{{ item.label }}</span>
        </button>
      </aside>

      <!-- Main Config Column -->
      <div class="config-main">
        <!-- Sticky Save Bar -->
        <div class="panel-card save-bar">
          <div class="save-bar__info">
            <span v-if="isDirty" class="status-pill status-pill--warn">
              有未保存的修改
            </span>
            <span v-else class="status-pill status-pill--ok">
              <v-icon icon="$check" size="15" />
              <span>配置已同步（保存后即时热生效，无需重载插件）</span>
            </span>
          </div>
          <div class="save-bar__actions">
            <v-btn
              variant="text"
              rounded="lg"
              size="small"
              :disabled="saving"
              @click="resetDefaults"
            >
              恢复默认
            </v-btn>
            <v-btn
              variant="text"
              rounded="lg"
              size="small"
              prepend-icon="$reset"
              :disabled="!isDirty || saving"
              @click="discardChanges"
            >
              还原修改
            </v-btn>
            <v-btn
              color="primary"
              variant="flat"
              rounded="lg"
              prepend-icon="$save"
              :loading="saving"
              :disabled="!isDirty"
              @click="saveSettings"
            >
              保存并热生效
            </v-btn>
          </div>
        </div>

        <!-- Section 1: LLM Context Injection -->
        <div v-if="activeSection === 'llm_inject'" class="cfg-stack">
          <section class="panel-card">
            <div class="card-head">
              <div class="eyebrow-label">LLM Context</div>
              <h2 class="section-title">聊天上下文 QQ 号注入</h2>
              <p class="section-subtitle">
                请求 LLM 时，将已确认的真实 QQ 号以 system_reminder 注入用户消息扩展段，不改变会话键、权限判定或 Prompt Cache。
              </p>
            </div>

            <div class="cfg-grid">
              <div class="cfg-field">
                <span class="cfg-field__label">注入模式</span>
                <v-select
                  v-model="draft.llm_inject.mode"
                  :items="llmModeItems"
                  item-title="title"
                  item-value="value"
                  variant="outlined"
                  density="comfortable"
                  hide-details
                />
                <p class="cfg-field__desc">
                  follow_identifier 跟随 AstrBot 发送者标识开关；always 始终注入；disabled 禁用。
                </p>
              </div>
            </div>

            <div class="switch-grid">
              <div class="setting-switch-card">
                <div>
                  <div class="setting-switch-card__title">仅当轮临时注入</div>
                  <div class="setting-switch-card__desc">
                    开启后不写入对话历史；关闭则随历史保留，便于群聊多轮区分发言人。
                  </div>
                </div>
                <v-switch
                  v-model="draft.llm_inject.temp_only"
                  color="primary"
                  inset
                  hide-details
                />
              </div>

              <div class="setting-switch-card">
                <div>
                  <div class="setting-switch-card__title">附带真实群号</div>
                  <div class="setting-switch-card__desc">
                    当前群已配对真实 QQ 群号时，在注入提醒中一并附带 Group QQ。
                  </div>
                </div>
                <v-switch
                  v-model="draft.llm_inject.include_group_qq"
                  color="primary"
                  inset
                  hide-details
                />
              </div>

              <div class="setting-switch-card">
                <div>
                  <div class="setting-switch-card__title">附带被 @ 成员的 QQ 号</div>
                  <div class="setting-switch-card__desc">
                    消息 @ 了其他成员且已有已确认映射时，在提醒中附带其真实 QQ 号。
                  </div>
                </div>
                <v-switch
                  v-model="draft.llm_inject.include_mentions"
                  color="primary"
                  inset
                  hide-details
                />
              </div>
            </div>
          </section>

          <section class="panel-card">
            <div class="card-head">
              <div class="eyebrow-label">Session Scope</div>
              <h3 class="section-title">会话 / 群聊黑白名单</h3>
              <p class="section-subtitle">
                可直接搜索选择 AstrBot 已有会话（UMO）或已登记官机群，也可输入任意 UMO / 群 OpenID / 真实群号后回车添加。
              </p>
            </div>

            <div class="cfg-grid">
              <div class="cfg-field">
                <span class="cfg-field__label">白名单（留空表示不限制）</span>
                <v-combobox
                  v-model="whitelistModel"
                  :items="knownSessions"
                  item-title="title"
                  item-value="value"
                  :return-object="false"
                  placeholder="搜索 AstrBot 已有会话或直接输入后回车"
                  multiple
                  chips
                  closable-chips
                  variant="outlined"
                  density="comfortable"
                  hide-details
                />
                <p class="cfg-field__desc">
                  填写后仅命中的会话或群聊启用 QQ 号上下文注入。
                </p>
              </div>

              <div class="cfg-field">
                <span class="cfg-field__label">黑名单</span>
                <v-combobox
                  v-model="blacklistModel"
                  :items="knownSessions"
                  item-title="title"
                  item-value="value"
                  :return-object="false"
                  placeholder="搜索 AstrBot 已有会话或直接输入后回车"
                  multiple
                  chips
                  closable-chips
                  variant="outlined"
                  density="comfortable"
                  hide-details
                />
                <p class="cfg-field__desc">
                  命中的会话或群聊将跳过 QQ 号上下文注入（优先级高于白名单）。
                </p>
              </div>
            </div>
          </section>
        </div>

        <!-- Section 2: Automation & Observer -->
        <div v-else-if="activeSection === 'observer'" class="cfg-stack">
          <section class="panel-card">
            <div class="card-head">
              <div class="eyebrow-label">Automation</div>
              <h2 class="section-title">自动拉取与被动发现</h2>
              <p class="section-subtitle">
                减少手动点击：收到官机消息或同步网页名单时，自动拉取群资料、配对群号并触发成员匹配。
              </p>
            </div>

            <div class="switch-grid switch-grid--flush">
              <div class="setting-switch-card">
                <div>
                  <div class="setting-switch-card__title">自动登记见过的群</div>
                  <div class="setting-switch-card__desc">
                    收到官机群消息时自动登记 group_openid 与群名。
                  </div>
                </div>
                <v-switch
                  v-model="draft.observer.record_groups_from_events"
                  color="primary"
                  inset
                  hide-details
                />
              </div>

              <div class="setting-switch-card">
                <div>
                  <div class="setting-switch-card__title">自动拉取官机群资料</div>
                  <div class="setting-switch-card__desc">
                    新群或缓存过期（1 小时）时自动调用 /info 与 /bot_state 补全群名、人数、简介、标签与管理员状态。
                  </div>
                </div>
                <v-switch
                  v-model="draft.observer.auto_fetch_group_info"
                  color="primary"
                  inset
                  hide-details
                />
              </div>

              <div class="setting-switch-card">
                <div>
                  <div class="setting-switch-card__title">同步时自动配对高置信群号</div>
                  <div class="setting-switch-card__desc">
                    拉取网页群列表或抓取成员快照时，自动将「多重强验证 / 高置信」的未配对群完成配对。
                  </div>
                </div>
                <v-switch
                  v-model="draft.observer.auto_pair_groups_on_sync"
                  color="primary"
                  inset
                  hide-details
                />
              </div>

              <div class="setting-switch-card">
                <div>
                  <div class="setting-switch-card__title">采集事件成员信息</div>
                  <div class="setting-switch-card__desc">
                    从群聊与私聊消息事件采集发送者、被 @ 成员的昵称、群名片和发言时间戳。
                  </div>
                </div>
                <v-switch
                  v-model="draft.observer.record_members_from_events"
                  color="primary"
                  inset
                  hide-details
                />
              </div>

              <div class="setting-switch-card">
                <div>
                  <div class="setting-switch-card__title">自动查询 /v2/users/info 补全资料</div>
                  <div class="setting-switch-card__desc">
                    按需补全好友用户的真实昵称与头像（1 小时缓存，非好友 40184001 静默跳过）。
                  </div>
                </div>
                <v-switch
                  v-model="draft.observer.enrich_from_user_info_api"
                  color="primary"
                  inset
                  hide-details
                />
              </div>

              <div class="setting-switch-card">
                <div>
                  <div class="setting-switch-card__title">发言时自动匹配真实 QQ</div>
                  <div class="setting-switch-card__desc">
                    未确认用户在已配对群或私聊发言后，自动结合头像、发言时间与昵称匹配真实 QQ。
                  </div>
                </div>
                <v-switch
                  v-model="draft.observer.auto_match_on_message"
                  color="primary"
                  inset
                  hide-details
                />
              </div>
            </div>
          </section>
        </div>

        <!-- Section 3: Unified Matching & Auto-Confirm -->
        <div v-else-if="activeSection === 'matching'" class="cfg-stack">
          <section class="panel-card">
            <div class="card-head">
              <div class="eyebrow-label">Auto Confirmation</div>
              <h2 class="section-title">高置信度自动确认</h2>
              <p class="section-subtitle">
                控制统一验证体系的自动确认策略：达到阈值的唯一命中直接标为「已确认」并可供聊天注入和跨插件调用，低于阈值则留作「待确认候选」。
              </p>
            </div>

            <div class="threshold-card">
              <div class="threshold-card__head">
                <div>
                  <div class="setting-switch-card__title">启用高置信度自动确认</div>
                  <div class="setting-switch-card__desc">
                    开启后，唯一命中的置信度达到下方阈值即自动确认；不会覆盖已确认的旧记录。
                  </div>
                </div>
                <v-switch
                  v-model="draft.matching.auto_confirm_enabled"
                  color="primary"
                  inset
                  hide-details
                />
              </div>

              <div
                class="threshold-card__slider"
                :class="{ 'is-disabled': !draft.matching.auto_confirm_enabled }"
              >
                <div class="cfg-field__head">
                  <span class="cfg-field__label">自动确认置信度阈值</span>
                  <span class="status-pill status-pill--ok mono">
                    ≥ {{ Math.round((draft.matching.auto_confirm_threshold || 0.8) * 100) }}%
                  </span>
                </div>
                <v-slider
                  v-model="thresholdPercent"
                  :min="50"
                  :max="100"
                  :step="1"
                  :disabled="!draft.matching.auto_confirm_enabled"
                  color="primary"
                  thumb-label
                  hide-details
                  class="mt-2"
                />
                <div class="threshold-hints">
                  <span>95%+：头像像素一致 / 入群时间+昵称</span>
                  <span>90%+：发言时间+昵称</span>
                  <span>80%+：昵称+群名片</span>
                </div>
              </div>
            </div>
          </section>

          <section class="panel-card">
            <div class="card-head">
              <div class="eyebrow-label">Verification Signals</div>
              <h3 class="section-title">比对维度与时间容差</h3>
              <p class="section-subtitle">
                调整头像像素比对开关与秒级时间戳对齐容差。
              </p>
            </div>

            <div class="setting-switch-card mb-5">
              <div>
                <div class="setting-switch-card__title">启用头像像素比对匹配</div>
                <div class="setting-switch-card__desc">
                  通过 q.qlogo.cn 公开头像接口比对 OpenID 头像与 QQ 头像（免好友权限、自动过滤默认企鹅头像），可消除重名冲突。
                </div>
              </div>
              <v-switch
                v-model="draft.matching.enable_avatar_matching"
                color="primary"
                inset
                hide-details
              />
            </div>

            <div class="cfg-grid">
              <div class="cfg-field">
                <span class="cfg-field__label">最近发言时间对齐容差（秒）</span>
                <v-text-field
                  v-model.number="draft.matching.speak_time_tolerance_seconds"
                  type="number"
                  min="0"
                  max="3600"
                  variant="outlined"
                  density="comfortable"
                  hide-details
                />
                <p class="cfg-field__desc">
                  比对消息事件时间与网页快照 last_speak_time 的最大秒级误差（默认 15 秒）。
                </p>
              </div>

              <div class="cfg-field">
                <span class="cfg-field__label">入群时间对齐容差（秒）</span>
                <v-text-field
                  v-model.number="draft.matching.join_time_tolerance_seconds"
                  type="number"
                  min="0"
                  max="3600"
                  variant="outlined"
                  density="comfortable"
                  hide-details
                />
                <p class="cfg-field__desc">
                  比对官机 joined_at 与网页 join_time 的最大秒级误差（默认 5 秒）。
                </p>
              </div>
            </div>
          </section>
        </div>

        <!-- Section 4: Web Login & Network -->
        <div v-else class="cfg-stack">
          <section class="panel-card">
            <div class="card-head">
              <h2 class="section-title">自动同步与登录失效提醒</h2>
              <p class="section-subtitle">登录后同步好友、群列表、完整群资料和已加入群的成员名单（优先通过 qun_info 单次拉取全量，支持普通成员群）。登录失效后继续使用本地快照。</p>
            </div>
            <div class="cfg-grid">
              <div class="cfg-field">
                <span class="cfg-field__label">全量同步间隔（小时）</span>
                <v-text-field v-model.number="draft.web_login.full_sync_hours" type="number" min="0" max="168" variant="outlined" density="comfortable" hide-details />
                <p class="cfg-field__desc">设为 0 关闭自动全量同步。群较多时建议延长间隔。</p>
              </div>
              <div class="cfg-field">
                <v-switch v-model="draft.web_login.refresh_on_member_change" label="成员变化时刷新已配对群" color="primary" hide-details />
                <p class="cfg-field__desc">收到群成员加入或退出事件后，合并刷新已配对群成员名单。Webhook 需在 QQ 开放平台订阅群成员事件，WebSocket 首次启用后请重启适配器。</p>
              </div>
              <div class="cfg-field">
                <span class="cfg-field__label">管理会话</span>
                <v-combobox v-model="draft.web_login.admin_sessions" :items="knownSessions.filter(s => s.kind === 'umo')" item-title="title" item-value="value" :return-object="false" placeholder="选择会话或输入完整 UMO 后回车" multiple chips closable-chips variant="outlined" density="comfortable" hide-details />
                <p class="cfg-field__desc">确认失效后发送提醒。留空不发送，建议选择支持主动消息的管理员私聊。</p>
              </div>
            </div>
          </section>
          <section class="panel-card">
            <div class="card-head">
              <div class="eyebrow-label">Network & QR</div>
              <h2 class="section-title">网页扫码与请求超时</h2>
              <p class="section-subtitle">
                配置官机开放平台 API v2、qun.qq.com 网页抓取以及临时二维码登录会话的超时上限。
              </p>
            </div>

            <div class="cfg-grid">
              <div class="cfg-field">
                <span class="cfg-field__label">单次请求超时时间（秒）</span>
                <v-text-field
                  v-model.number="draft.web_login.request_timeout_sec"
                  type="number"
                  min="3"
                  max="120"
                  variant="outlined"
                  density="comfortable"
                  hide-details
                />
                <p class="cfg-field__desc">
                  调用腾讯官机 API 及 QQ 网页接口的单次超时上限（3 ~ 120 秒，默认 15）。
                </p>
              </div>

              <div class="cfg-field">
                <span class="cfg-field__label">二维码会话有效期上限（秒）</span>
                <v-text-field
                  v-model.number="draft.web_login.qr_poll_timeout_sec"
                  type="number"
                  min="30"
                  max="600"
                  variant="outlined"
                  density="comfortable"
                  hide-details
                />
                <p class="cfg-field__desc">
                  后端在内存中保留待扫码会话的最长时间（30 ~ 600 秒，默认 180）。
                </p>
              </div>
            </div>
          </section>
        </div>
      </div>
    </div>
  </div>
</template>

<script setup>
import { computed, ref, watch } from "vue";
import { apiGet, apiPost } from "../api";

const props = defineProps({
  refreshKey: { type: Number, default: 0 },
});
const emit = defineEmits(["toast", "settings-saved"]);

const sections = [
  { value: "llm_inject", label: "聊天注入", icon: "$chat" },
  { value: "observer", label: "自动拉取与发现", icon: "$eye" },
  { value: "matching", label: "匹配与自动确认", icon: "$autofix" },
  { value: "web_login", label: "扫码与网络", icon: "$web" },
];

const llmModeItems = [
  { title: "跟随 AstrBot 发送者标识 (follow_identifier)", value: "follow_identifier" },
  { title: "始终注入 (always)", value: "always" },
  { title: "禁用聊天注入 (disabled)", value: "disabled" },
];

function createDefaultDraft() {
  return {
    llm_inject: {
      mode: "follow_identifier",
      temp_only: false,
      include_group_qq: true,
      include_mentions: false,
      group_whitelist: [],
      group_blacklist: [],
    },
    observer: {
      record_groups_from_events: true,
      record_members_from_events: true,
      enrich_from_user_info_api: true,
      auto_fetch_group_info: true,
      auto_match_on_message: true,
      auto_pair_groups_on_sync: true,
    },
    matching: {
      join_time_tolerance_seconds: 5,
      speak_time_tolerance_seconds: 15,
      auto_confirm_enabled: true,
      auto_confirm_threshold: 0.8,
      enable_avatar_matching: true,
    },
    web_login: {
      request_timeout_sec: 15,
      qr_poll_timeout_sec: 180,
      full_sync_hours: 12,
      refresh_on_member_change: true,
      admin_sessions: [],
    },
  };
}

function cloneObj(value) {
  return JSON.parse(JSON.stringify(value));
}

function normalizeScopeList(raw) {
  const dedup = [];
  const seen = new Set();
  for (const item of Array.isArray(raw) ? raw : []) {
    const val =
      typeof item === "string"
        ? item.trim()
        : String(item?.value || "").trim();
    if (val && !seen.has(val)) {
      seen.add(val);
      dedup.push(val);
    }
  }
  return dedup;
}

const activeSection = ref("llm_inject");
const loading = ref(false);
const loaded = ref(false);
const saving = ref(false);
const draft = ref(createDefaultDraft());
const defaults = ref(createDefaultDraft());
const knownSessions = ref([]);
const savedSnapshot = ref("");

const isDirty = computed(
  () => loaded.value && JSON.stringify(draft.value) !== savedSnapshot.value,
);

const whitelistModel = computed({
  get: () => draft.value.llm_inject.group_whitelist || [],
  set: (val) => {
    draft.value.llm_inject.group_whitelist = normalizeScopeList(val);
  },
});

const blacklistModel = computed({
  get: () => draft.value.llm_inject.group_blacklist || [],
  set: (val) => {
    draft.value.llm_inject.group_blacklist = normalizeScopeList(val);
  },
});

const thresholdPercent = computed({
  get: () => Math.round((draft.value.matching.auto_confirm_threshold ?? 0.8) * 100),
  set: (val) => {
    const clamped = Math.max(50, Math.min(100, Number(val) || 80));
    draft.value.matching.auto_confirm_threshold = Number((clamped / 100).toFixed(2));
  },
});

async function load() {
  loading.value = true;
  try {
    const res = await apiGet("page/settings");
    if (res.defaults) {
      defaults.value = cloneObj(res.defaults);
    }
    knownSessions.value = Array.isArray(res.known_sessions)
      ? res.known_sessions
      : [];
    const next = res.settings ? cloneObj(res.settings) : createDefaultDraft();
    draft.value = next;
    savedSnapshot.value = JSON.stringify(next);
    loaded.value = true;
  } catch (error) {
    emit("toast", error?.message || "加载插件配置失败", "error");
  } finally {
    loading.value = false;
  }
}

function discardChanges() {
  if (!savedSnapshot.value) {
    return;
  }
  draft.value = JSON.parse(savedSnapshot.value);
}

function resetDefaults() {
  draft.value = cloneObj(defaults.value);
}

async function saveSettings() {
  saving.value = true;
  try {
    const res = await apiPost("page/settings/save", { settings: draft.value });
    const next = res.settings ? cloneObj(res.settings) : cloneObj(draft.value);
    draft.value = next;
    savedSnapshot.value = JSON.stringify(next);
    emit("toast", "配置已保存并热生效", "success");
    emit("settings-saved", next);
  } catch (error) {
    emit("toast", error?.message || "保存配置失败", "error");
  } finally {
    saving.value = false;
  }
}

watch(() => props.refreshKey, load, { immediate: true });
</script>

<style scoped>
.config-layout {
  display: grid;
  grid-template-columns: 236px minmax(0, 1fr);
  gap: 20px;
  align-items: start;
}

.config-nav {
  padding: 14px;
  display: flex;
  flex-direction: column;
  gap: 5px;
  position: sticky;
  top: 16px;
}

.config-nav__title {
  font-size: 12px;
  font-weight: 700;
  text-transform: uppercase;
  letter-spacing: 0.06em;
  color: var(--qop-subtle);
  padding: 6px 12px 10px;
}

.config-nav__item {
  display: flex;
  align-items: center;
  gap: 10px;
  width: 100%;
  border: 0;
  border-radius: 12px;
  padding: 11px 14px;
  background: transparent;
  color: var(--qop-muted);
  font-family: inherit;
  font-size: 14px;
  font-weight: 500;
  cursor: pointer;
  text-align: left;
  transition: background-color 0.14s ease, color 0.14s ease;
}

.config-nav__item:hover {
  background: rgba(var(--v-theme-on-surface), 0.05);
  color: var(--qop-text);
}

.config-nav__item--active {
  background: var(--qop-soft);
  color: rgb(var(--v-theme-primary));
  font-weight: 600;
}

.config-main {
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: 18px;
}

.save-bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 14px;
  flex-wrap: wrap;
  padding: 12px 18px;
  position: sticky;
  top: 12px;
  z-index: 4;
}

.save-bar__actions {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}

.cfg-stack {
  display: flex;
  flex-direction: column;
  gap: 18px;
}

.card-head {
  margin-bottom: 18px;
}

.eyebrow-label {
  font-size: 11.5px;
  font-weight: 700;
  text-transform: uppercase;
  letter-spacing: 0.07em;
  color: rgb(var(--v-theme-primary));
  margin-bottom: 4px;
}

.cfg-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(280px, 1fr));
  gap: 20px;
}

.cfg-field {
  display: flex;
  flex-direction: column;
  gap: 7px;
  min-width: 0;
}

.cfg-field__head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
}

.cfg-field__label {
  font-size: 14px;
  font-weight: 600;
  line-height: 1.4;
  color: var(--qop-text);
}

.cfg-field__desc {
  margin: 0;
  font-size: 12.5px;
  line-height: 1.55;
  color: var(--qop-muted);
}

.switch-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(340px, 1fr));
  gap: 14px;
  margin-top: 20px;
}

.switch-grid--flush {
  margin-top: 0;
}

.setting-switch-card {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 18px;
  padding: 15px 18px;
  border-radius: 14px;
  border: 1px solid var(--qop-border);
  background: rgba(var(--v-theme-on-surface), 0.02);
}

.setting-switch-card > div:first-child,
.threshold-card__head > div:first-child {
  flex: 1 1 auto;
  min-width: 0;
}

.setting-switch-card__title {
  font-size: 14px;
  font-weight: 600;
  line-height: 1.4;
  color: var(--qop-text);
}

.setting-switch-card__desc {
  margin-top: 3px;
  font-size: 12.5px;
  line-height: 1.5;
  color: var(--qop-muted);
}

.threshold-card {
  padding: 18px 20px;
  border-radius: 14px;
  border: 1px solid var(--qop-border);
  background: rgba(var(--v-theme-on-surface), 0.02);
}

.threshold-card__head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
}

.threshold-card__slider {
  margin-top: 16px;
  padding-top: 16px;
  border-top: 1px solid var(--qop-border);
  transition: opacity 0.15s ease;
}

.threshold-card__slider.is-disabled {
  opacity: 0.55;
}

.threshold-hints {
  display: flex;
  flex-wrap: wrap;
  gap: 12px;
  margin-top: 6px;
  font-size: 12px;
  color: var(--qop-muted);
}

@media (max-width: 920px) {
  .config-layout {
    grid-template-columns: minmax(0, 1fr);
  }

  .config-nav {
    position: static;
    flex-direction: row;
    flex-wrap: wrap;
  }

  .config-nav__title {
    width: 100%;
    padding-bottom: 2px;
  }

  .config-nav__item {
    width: auto;
  }
}
</style>
