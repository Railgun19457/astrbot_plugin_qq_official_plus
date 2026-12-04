<template>
  <v-app :theme="themeName">
    <v-main class="qop-page" :class="{ 'is-dark': isDark }">
      <div class="qop-shell">
        <header class="page-topbar">
          <div class="page-topbar__left">
            <nav class="plugin-tabs" role="tablist">
              <button
                v-for="item in navTabs"
                :key="item.value"
                type="button"
                role="tab"
                class="plugin-tab"
                :class="{ 'plugin-tab--active': tab === item.value }"
                :aria-selected="tab === item.value"
                @click="tab = item.value"
              >
                <v-icon :icon="item.icon" size="16" />
                <span>{{ item.label }}</span>
              </button>
            </nav>
          </div>

          <div class="page-topbar__right">
            <div v-if="botOptions.length > 0" class="bot-picker">
              <span
                class="status-dot"
                :class="currentBot?.online ? 'status-dot--ok' : 'status-dot--err'"
              />
              <select
                v-model="selectedAppid"
                class="bot-picker__select"
                aria-label="选择官机"
              >
                <option
                  v-for="option in botOptions"
                  :key="option.value"
                  :value="option.value"
                >
                  {{ option.title }}
                </option>
              </select>
              <svg class="bot-picker__chevron" viewBox="0 0 16 16" aria-hidden="true">
                <path
                  d="M4.2 6.2 8 10l3.8-3.8"
                  fill="none"
                  stroke="currentColor"
                  stroke-width="1.6"
                  stroke-linecap="round"
                  stroke-linejoin="round"
                />
              </svg>
            </div>

            <span v-if="currentBot" class="status-pill status-pill--muted mono">
              AppID {{ currentBot.appid }}
            </span>

            <span
              v-if="pluginState?.plugin_version"
              class="status-pill status-pill--muted"
            >
              v{{ pluginState.plugin_version }}
            </span>

            <button
              type="button"
              class="action-btn"
              :disabled="loadingState"
              @click="reloadAll"
            >
              <v-icon
                icon="$refresh"
                size="16"
                :class="{ 'spin-icon': loadingState }"
              />
              <span>刷新</span>
            </button>
          </div>
        </header>

        <v-alert
          v-if="loadError"
          type="error"
          variant="tonal"
          density="comfortable"
          rounded="lg"
          closable
          class="mb-4"
          :text="loadError"
          @click:close="loadError = ''"
        />

        <v-alert
          v-if="!initialLoading && !botOptions.length"
          type="warning"
          variant="tonal"
          density="comfortable"
          rounded="lg"
          class="mb-4"
          text="尚未检测到任何 QQ 官方机器人适配器（qq_official / qq_official_webhook）。请先在 AstrBot 平台管理中启用官机实例后刷新。"
        />

        <div v-if="initialLoading && !pluginState" class="loading-wrap">
          <v-progress-circular indeterminate color="primary" />
        </div>

        <template v-else-if="selectedAppid">
          <MappingsView
            v-if="tab === 'mappings'"
            :key="`m-${selectedAppid}`"
            :appid="selectedAppid"
            :refresh-key="refreshKey"
            @toast="notify"
          />
          <GroupsSyncView
            v-else-if="tab === 'groups'"
            :key="`g-${selectedAppid}`"
            :appid="selectedAppid"
            :bot="currentBot"
            :web-session="pluginState?.web_session"
            :refresh-key="refreshKey"
            @toast="notify"
            @state-changed="loadState"
          />
          <BotMenuView
            v-else-if="tab === 'bot'"
            :key="`b-${selectedAppid}`"
            :appid="selectedAppid"
            :bot="currentBot"
            :refresh-key="refreshKey"
            @toast="notify"
            @state-changed="loadState"
          />
          <DiagnosticsView
            v-else
            :key="`d-${selectedAppid}`"
            :appid="selectedAppid"
            :bot="currentBot"
            :refresh-key="refreshKey"
            @toast="notify"
          />
        </template>
      </div>
    </v-main>

    <v-snackbar v-model="snackbar.show" :color="snackbar.color" timeout="2800">
      {{ snackbar.text }}
    </v-snackbar>
  </v-app>
</template>

<script setup>
import { computed, onMounted, reactive, ref } from "vue";
import { apiGet } from "./api";
import { waitForBridge } from "./bridge";
import { isDark, syncContext } from "./i18n";
import { THEME_DARK, THEME_LIGHT } from "./theme";
import MappingsView from "./views/MappingsView.vue";
import GroupsSyncView from "./views/GroupsSyncView.vue";
import BotMenuView from "./views/BotMenuView.vue";
import DiagnosticsView from "./views/DiagnosticsView.vue";

const tab = ref("mappings");
const pluginState = ref(null);
const initialLoading = ref(true);
const loadingState = ref(false);
const loadError = ref("");
const refreshKey = ref(0);
const selectedAppid = ref("");

const snackbar = reactive({ show: false, text: "", color: "success" });

const themeName = computed(() => (isDark.value ? THEME_DARK : THEME_LIGHT));

const navTabs = [
  { value: "mappings", label: "身份映射", icon: "$mappings" },
  { value: "groups", label: "群配对与同步", icon: "$groups" },
  { value: "bot", label: "Bot 与菜单面板", icon: "$bot" },
  { value: "diagnostics", label: "接口诊断", icon: "$diagnostics" },
];

const botOptions = computed(() =>
  (pluginState.value?.bots || []).map((bot) => {
    const label = bot.bot_name || bot.platform_id || bot.appid;
    const tag = bot.online ? "在线" : "离线";
    return {
      title: `${label}（${tag}）`,
      value: bot.appid,
    };
  }),
);

const currentBot = computed(() => {
  const bots = pluginState.value?.bots || [];
  return bots.find((item) => item.appid === selectedAppid.value) || null;
});

function notify(message, color = "success") {
  if (!message) {
    return;
  }
  snackbar.text = String(message);
  snackbar.color = color;
  snackbar.show = true;
}

async function loadState() {
  loadingState.value = true;
  loadError.value = "";
  try {
    pluginState.value = await apiGet("page/state");
    if (!botOptions.value.some((item) => item.value === selectedAppid.value)) {
      selectedAppid.value =
        pluginState.value?.default_appid || botOptions.value[0]?.value || "";
    }
  } catch (error) {
    loadError.value = error?.message || "加载插件状态失败";
  } finally {
    loadingState.value = false;
    initialLoading.value = false;
  }
}

async function reloadAll() {
  await loadState();
  refreshKey.value += 1;
}

onMounted(async () => {
  const bridge = await waitForBridge();
  syncContext(bridge.getContext?.());
  if (typeof bridge.onContext === "function") {
    bridge.onContext(syncContext);
  }
  await loadState();
});
</script>

<style>
:root {
  --qop-radius-control: 11px;
  --qop-radius-card: 16px;
  --qop-radius-pill: 999px;
}

html,
body {
  margin: 0;
  padding: 0;
  background: rgb(var(--v-theme-background));
  color: rgb(var(--v-theme-on-surface));
  font-family:
    "SF Pro Display", "SF Pro Text", -apple-system, BlinkMacSystemFont,
    "Segoe UI", "PingFang SC", "Hiragino Sans GB", "Noto Sans SC",
    "Microsoft YaHei", sans-serif;
  -webkit-font-smoothing: antialiased;
}

.v-application {
  background: rgb(var(--v-theme-background));
}

.qop-page {
  --qop-bg: rgb(var(--v-theme-background));
  --qop-card: #ffffff;
  --qop-card-border: rgba(15, 23, 42, 0.07);
  --qop-card-shadow: 0 1px 2px rgba(15, 23, 42, 0.03);
  --qop-text: rgb(var(--v-theme-on-surface));
  --qop-muted: rgba(var(--v-theme-on-surface), 0.66);
  --qop-subtle: rgba(var(--v-theme-on-surface), 0.5);
  --qop-border: rgba(var(--v-theme-on-surface), 0.09);
  --qop-border-strong: rgba(var(--v-theme-on-surface), 0.16);
  --qop-soft: rgba(var(--v-theme-primary), 0.1);
  --qop-soft-strong: rgba(var(--v-theme-primary), 0.16);
  --qop-success-soft: rgba(var(--v-theme-success), 0.13);
  --qop-warning-soft: rgba(var(--v-theme-warning), 0.16);
  --qop-error-soft: rgba(var(--v-theme-error), 0.13);
  min-height: 100vh;
  background: var(--qop-bg);
}

.qop-page.is-dark {
  --qop-card: rgba(255, 255, 255, 0.05);
  --qop-card-border: rgba(255, 255, 255, 0.08);
  --qop-card-shadow: none;
  --qop-border: rgba(255, 255, 255, 0.12);
  --qop-border-strong: rgba(255, 255, 255, 0.18);
  --qop-soft: rgba(var(--v-theme-primary), 0.15);
  --qop-soft-strong: rgba(var(--v-theme-primary), 0.24);
  --qop-success-soft: rgba(var(--v-theme-success), 0.18);
  --qop-warning-soft: rgba(var(--v-theme-warning), 0.18);
  --qop-error-soft: rgba(var(--v-theme-error), 0.18);
}

.qop-shell {
  max-width: 1520px;
  margin: 0 auto;
  padding: 16px 20px 36px;
  color: var(--qop-text);
}

.mono {
  font-family: ui-monospace, "Cascadia Code", "JetBrains Mono", Consolas, monospace;
  font-variant-numeric: tabular-nums;
}

.page-topbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
  margin-bottom: 18px;
}

.page-topbar__left,
.page-topbar__right {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
}

.plugin-tabs {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 4px;
  border-radius: var(--qop-radius-control);
  background: var(--qop-card);
  border: 1px solid var(--qop-card-border);
  box-shadow: var(--qop-card-shadow);
}

.plugin-tab {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 7px 13px;
  border: none;
  border-radius: 8px;
  background: transparent;
  color: var(--qop-muted);
  font-size: 13px;
  font-weight: 500;
  cursor: pointer;
  transition: background 0.15s ease, color 0.15s ease;
}

.plugin-tab:hover {
  color: var(--qop-text);
  background: var(--qop-soft);
}

.plugin-tab--active {
  color: rgb(var(--v-theme-primary));
  background: var(--qop-soft-strong);
  font-weight: 600;
}

.bot-picker {
  position: relative;
  display: inline-flex;
  align-items: center;
  gap: 8px;
  padding: 0 12px;
  height: 36px;
  border-radius: var(--qop-radius-control);
  background: var(--qop-card);
  border: 1px solid var(--qop-card-border);
  box-shadow: var(--qop-card-shadow);
}

.bot-picker__select {
  appearance: none;
  border: none;
  background: transparent;
  color: var(--qop-text);
  font-size: 13px;
  font-weight: 500;
  padding-right: 18px;
  cursor: pointer;
  outline: none;
}

.bot-picker__select option {
  background: rgb(var(--v-theme-surface));
  color: rgb(var(--v-theme-on-surface));
}

.bot-picker__chevron {
  position: absolute;
  right: 10px;
  width: 14px;
  height: 14px;
  color: var(--qop-muted);
  pointer-events: none;
}

.status-dot {
  width: 8px;
  height: 8px;
  border-radius: 50%;
  background: var(--qop-subtle);
  flex-shrink: 0;
}

.status-dot--ok {
  background: rgb(var(--v-theme-success));
}

.status-dot--err {
  background: rgb(var(--v-theme-error));
}

.status-dot--warn {
  background: rgb(var(--v-theme-warning));
}

.status-pill {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 4px 10px;
  border-radius: var(--qop-radius-pill);
  font-size: 12px;
  font-weight: 500;
  background: var(--qop-card);
  border: 1px solid var(--qop-card-border);
}

.status-pill--muted {
  color: var(--qop-muted);
}

.status-pill--ok {
  background: var(--qop-success-soft);
  color: rgb(var(--v-theme-success));
  border-color: transparent;
}

.status-pill--warn {
  background: var(--qop-warning-soft);
  color: rgb(var(--v-theme-warning));
  border-color: transparent;
}

.status-pill--err {
  background: var(--qop-error-soft);
  color: rgb(var(--v-theme-error));
  border-color: transparent;
}

.action-btn {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  height: 36px;
  padding: 0 13px;
  border-radius: var(--qop-radius-control);
  border: 1px solid var(--qop-border);
  background: var(--qop-card);
  color: var(--qop-text);
  font-size: 13px;
  font-weight: 500;
  cursor: pointer;
  transition: background 0.15s ease, border-color 0.15s ease, opacity 0.15s ease;
}

.action-btn:hover:not(:disabled) {
  border-color: var(--qop-border-strong);
  background: var(--qop-soft);
}

.action-btn--primary {
  background: rgb(var(--v-theme-primary));
  border-color: transparent;
  color: #ffffff;
}

.action-btn--primary:hover:not(:disabled) {
  background: rgb(var(--v-theme-secondary));
  color: #ffffff;
}

.action-btn--sm {
  height: 30px;
  padding: 0 10px;
  font-size: 12px;
}

.action-btn:disabled {
  opacity: 0.52;
  cursor: not-allowed;
}

.panel-card {
  background: var(--qop-card);
  border: 1px solid var(--qop-card-border);
  border-radius: var(--qop-radius-card);
  box-shadow: var(--qop-card-shadow);
  padding: 18px 20px;
}

.section-toolbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
  margin-bottom: 14px;
}

.section-title {
  margin: 0;
  font-size: 18px;
  font-weight: 600;
  letter-spacing: -0.01em;
}

.section-subtitle {
  margin-top: 2px;
  font-size: 12.5px;
  color: var(--qop-muted);
}

.toolbar-controls {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}

.stats-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(170px, 1fr));
  gap: 12px;
  margin-bottom: 16px;
}

.kpi-card {
  background: var(--qop-card);
  border: 1px solid var(--qop-card-border);
  border-radius: var(--qop-radius-card);
  padding: 14px 16px;
  box-shadow: var(--qop-card-shadow);
}

.kpi-card__label {
  font-size: 12px;
  color: var(--qop-muted);
}

.kpi-card__value {
  margin-top: 6px;
  font-size: 24px;
  font-weight: 650;
  font-variant-numeric: tabular-nums;
}

.range-switch {
  display: inline-flex;
  padding: 3px;
  gap: 3px;
  border-radius: var(--qop-radius-control);
  background: var(--qop-card);
  border: 1px solid var(--qop-card-border);
}

.range-chip {
  padding: 5px 11px;
  border: none;
  border-radius: 8px;
  background: transparent;
  color: var(--qop-muted);
  font-size: 12.5px;
  font-weight: 500;
  cursor: pointer;
}

.range-chip.active {
  background: var(--qop-soft-strong);
  color: rgb(var(--v-theme-primary));
  font-weight: 600;
}

.table-wrap {
  width: 100%;
  overflow-x: auto;
}

.data-table {
  width: 100%;
  border-collapse: collapse;
  font-size: 13px;
}

.data-table th {
  text-align: left;
  font-weight: 600;
  font-size: 12px;
  color: var(--qop-muted);
  padding: 10px 12px;
  border-bottom: 1px solid var(--qop-border);
  white-space: nowrap;
}

.data-table td {
  padding: 10px 12px;
  border-bottom: 1px solid var(--qop-border);
  vertical-align: middle;
}

.data-table tbody tr:last-child td {
  border-bottom: none;
}

.empty-cell {
  text-align: center;
  padding: 36px 12px !important;
  color: var(--qop-muted);
}

.loading-wrap {
  display: flex;
  justify-content: center;
  padding: 56px 0;
}

.json-box {
  font-family: ui-monospace, "Cascadia Code", Consolas, monospace;
  font-size: 12px;
  line-height: 1.5;
  padding: 12px;
  border-radius: 10px;
  background: rgba(var(--v-theme-on-surface), 0.05);
  overflow-x: auto;
  max-height: 360px;
  white-space: pre-wrap;
  word-break: break-all;
}

.spin-icon {
  animation: qop-spin 0.9s linear infinite;
}

@keyframes qop-spin {
  to {
    transform: rotate(360deg);
  }
}
</style>
