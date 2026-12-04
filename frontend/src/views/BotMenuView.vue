<template>
  <div>
    <!-- Bot Profile Card -->
    <section class="panel-card mb-4">
      <div class="section-toolbar mb-3">
        <div class="d-flex align-center ga-3">
          <img
            v-if="overviewBot.bot_avatar"
            :src="overviewBot.bot_avatar"
            alt="Bot 头像"
            class="bot-avatar"
          />
          <div v-else class="bot-avatar bot-avatar--placeholder">
            <v-icon icon="$bot" size="26" />
          </div>
          <div>
            <h2 class="section-title">
              {{ overviewBot.bot_name || overviewBot.platform_id || appid }}
            </h2>
            <div class="section-subtitle mono">
              AppID: {{ appid }} · Platform: {{ overviewBot.platform_id || "—" }} ·
              {{ overviewBot.adapter_type || "—" }}
            </div>
          </div>
        </div>

        <div class="toolbar-controls">
          <span
            class="status-pill"
            :class="overviewBot.online ? 'status-pill--ok' : 'status-pill--err'"
          >
            {{ overviewBot.online ? "适配器在线" : "适配器离线" }}
          </span>
          <button
            type="button"
            class="action-btn action-btn--primary"
            :disabled="loadingOverview || !overviewBot.online"
            @click="loadOverview(true)"
          >
            <v-icon icon="$refresh" size="16" :class="{ 'spin-icon': loadingOverview }" />
            <span>拉取实时资料 (/users/@me)</span>
          </button>
        </div>
      </div>

      <div class="bot-qq-row">
        <div class="bot-qq-row__input">
          <v-text-field
            v-model="botQqInput"
            label="Bot 真实 QQ 号（可选，填写后可在群配对时直接按 Bot QQ 精准匹配所在群）"
            placeholder="例如 3889702509"
            density="compact"
            variant="outlined"
            hide-details
          />
        </div>
        <button
          type="button"
          class="action-btn"
          :disabled="savingBotQq"
          @click="saveBotQq"
        >
          保存 Bot QQ
        </button>
      </div>

      <div v-if="liveGuilds && liveGuilds.ok && Array.isArray(liveGuilds.data)" class="mt-3">
        <div class="cell-sub mb-1">
          已加入频道（{{ liveGuilds.data.length }}）：
        </div>
        <div class="d-flex flex-wrap ga-2">
          <span
            v-for="g in liveGuilds.data"
            :key="g.id"
            class="status-pill status-pill--muted"
          >
            {{ g.name }} ({{ g.id }})
          </span>
          <span v-if="!liveGuilds.data.length" class="cell-sub">无频道记录</span>
        </div>
      </div>
    </section>

    <!-- C2C Custom Menu Card -->
    <section class="panel-card mb-4">
      <div class="section-toolbar">
        <div>
          <h3 class="section-title">单聊自定义菜单（/v2/menu）</h3>
          <div class="section-subtitle">
            读取或覆盖当前官机的单聊全局菜单 JSON（PUT /v2/menu）
          </div>
        </div>
        <div class="toolbar-controls">
          <button
            type="button"
            class="action-btn"
            :disabled="loadingMenu || !overviewBot.online"
            @click="loadMenu"
          >
            <v-icon icon="$refresh" size="16" :class="{ 'spin-icon': loadingMenu }" />
            <span>拉取当前菜单</span>
          </button>
          <button
            type="button"
            class="action-btn action-btn--primary"
            :disabled="savingMenu || !overviewBot.online"
            @click="saveMenu"
          >
            保存菜单
          </button>
        </div>
      </div>

      <v-alert
        v-if="menuStatus"
        :type="menuStatus.ok ? 'success' : 'warning'"
        variant="tonal"
        density="compact"
        rounded="lg"
        class="mb-3"
      >
        {{ menuStatus.text }}
      </v-alert>

      <v-textarea
        v-model="menuJson"
        rows="7"
        variant="outlined"
        class="mono"
        placeholder='{"menu": {"buttons": []}}'
        hide-details
      />
    </section>

    <!-- Command Panels Card -->
    <section class="panel-card">
      <div class="section-toolbar">
        <div>
          <h3 class="section-title">指令面板管理（/v2/panels）</h3>
          <div class="section-subtitle">
            按场景查看、创建、编辑、删除指令面板及管理关联对象
          </div>
        </div>
        <div class="toolbar-controls">
          <div class="range-switch" role="group">
            <button
              v-for="sc in scopeOptions"
              :key="sc.value"
              type="button"
              class="range-chip"
              :class="{ active: panelScope === sc.value }"
              @click="selectPanelScope(sc.value)"
            >
              {{ sc.title }}
            </button>
          </div>
          <button
            type="button"
            class="action-btn"
            :disabled="loadingPanels || !overviewBot.online"
            @click="loadPanels"
          >
            <v-icon icon="$refresh" size="16" :class="{ 'spin-icon': loadingPanels }" />
            <span>查询</span>
          </button>
          <button
            type="button"
            class="action-btn action-btn--primary"
            :disabled="!overviewBot.online"
            @click="openPanelEditor(null)"
          >
            <v-icon icon="$plus" size="16" />
            <span>新建面板</span>
          </button>
        </div>
      </div>

      <v-alert
        v-if="panelError"
        type="warning"
        variant="tonal"
        density="compact"
        rounded="lg"
        class="mb-3"
        :text="panelError"
      />

      <div v-if="loadingPanels" class="loading-wrap">
        <v-progress-circular indeterminate color="primary" />
      </div>
      <div v-else class="table-wrap">
        <table class="data-table">
          <thead>
            <tr>
              <th>Panel ID</th>
              <th>作用范围</th>
              <th>备注 / 内容预览</th>
              <th class="text-right">操作</th>
            </tr>
          </thead>
          <tbody>
            <tr v-if="!panels.length">
              <td colspan="4" class="empty-cell">
                当前场景（{{ panelScope }}）暂无面板或尚未查询
              </td>
            </tr>
            <tr v-for="p in panels" :key="p.panel_id || p.id">
              <td class="mono">{{ p.panel_id || p.id }}</td>
              <td>{{ p.target_type || "—" }}</td>
              <td class="mono cell-sub">
                {{ JSON.stringify(p.panel || p).slice(0, 120) }}
              </td>
              <td class="text-right">
                <div class="row-actions">
                  <button
                    type="button"
                    class="action-btn action-btn--sm"
                    @click="openPanelEditor(p)"
                  >
                    <v-icon icon="$edit" size="14" />
                    <span>编辑</span>
                  </button>
                  <button
                    v-if="p.target_type === 'specific'"
                    type="button"
                    class="action-btn action-btn--sm"
                    @click="openTargetDialog(p)"
                  >
                    <span>目标</span>
                  </button>
                  <button
                    type="button"
                    class="action-btn action-btn--sm"
                    @click="deletePanel(p)"
                  >
                    <v-icon icon="$delete" size="14" />
                  </button>
                </div>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
    </section>

    <!-- Panel Create/Edit Dialog -->
    <v-dialog v-model="panelDialog.open" max-width="640">
      <v-card>
        <v-card-title class="text-h3 pa-4 pb-0 pl-6">
          {{ panelDialog.isNew ? "创建指令面板" : `编辑指令面板 ${panelDialog.panelId}` }}
        </v-card-title>
        <v-card-text class="pt-4">
          <div class="cell-sub mb-2">
            {{
              panelDialog.isNew
                ? "按 POST /v2/panels 文档格式填写 JSON（含 scope、target_type、panel）。"
                : "按 PUT /v2/panels/{panel_id} 文档格式填写 panel 配置 JSON。"
            }}
          </div>
          <v-textarea
            v-model="panelDialog.jsonText"
            rows="12"
            variant="outlined"
            class="mono"
          />
        </v-card-text>
        <v-card-actions class="pa-4 pt-0">
          <v-spacer />
          <v-btn variant="text" @click="panelDialog.open = false">取消</v-btn>
          <v-btn variant="tonal" color="primary" :loading="savingPanel" @click="savePanel">
            提交
          </v-btn>
        </v-card-actions>
      </v-card>
    </v-dialog>

    <!-- Panel Target Dialog -->
    <v-dialog v-model="targetDialog.open" max-width="520">
      <v-card>
        <v-card-title class="text-h3 pa-4 pb-0 pl-6">
          修改面板关联对象
        </v-card-title>
        <v-card-text class="pt-4">
          <v-select
            v-model="targetDialog.op"
            label="操作"
            :items="[
              { title: '添加 (add)', value: 'add' },
              { title: '移除 (del)', value: 'del' },
            ]"
            variant="outlined"
            density="comfortable"
            class="mb-3"
          />
          <v-textarea
            v-model="targetDialog.openidsText"
            :label="panelScope === 'c2c' ? 'user_openids（每行一个，最多 20 个）' : 'group_openids（每行一个，最多 20 个）'"
            rows="5"
            variant="outlined"
            class="mono"
          />
        </v-card-text>
        <v-card-actions class="pa-4 pt-0">
          <v-spacer />
          <v-btn variant="text" @click="targetDialog.open = false">取消</v-btn>
          <v-btn variant="tonal" color="primary" :loading="savingPanel" @click="submitPanelTarget">
            执行
          </v-btn>
        </v-card-actions>
      </v-card>
    </v-dialog>
  </div>
</template>

<script setup>
import { reactive, ref, watch } from "vue";
import { apiGet, apiPost } from "../api";

const props = defineProps({
  appid: { type: String, required: true },
  bot: { type: Object, default: null },
  refreshKey: { type: Number, default: 0 },
});
const emit = defineEmits(["toast", "state-changed"]);

const loadingOverview = ref(false);
const savingBotQq = ref(false);
const overviewBot = reactive({
  appid: props.appid,
  platform_id: "",
  adapter_type: "",
  online: false,
  bot_name: "",
  bot_avatar: "",
  bot_qq: "",
});
const botQqInput = ref("");
const liveGuilds = ref(null);

const loadingMenu = ref(false);
const savingMenu = ref(false);
const menuJson = ref('{\n  "menu": {\n    "buttons": []\n  }\n}');
const menuStatus = ref(null);

const scopeOptions = [
  { title: "群聊 (group)", value: "group" },
  { title: "单聊 (c2c)", value: "c2c" },
  { title: "频道 (channel)", value: "channel" },
  { title: "频道私信 (dm)", value: "dm" },
];
const panelScope = ref("group");
const loadingPanels = ref(false);
const savingPanel = ref(false);
const panels = ref([]);
const panelError = ref("");

const panelDialog = reactive({
  open: false,
  isNew: true,
  panelId: "",
  jsonText: "",
});

const targetDialog = reactive({
  open: false,
  panelId: "",
  op: "add",
  openidsText: "",
});

async function loadOverview(refresh = false) {
  loadingOverview.value = true;
  try {
    const res = await apiGet("page/bot/overview", {
      appid: props.appid,
      refresh: refresh ? "1" : "0",
    });
    Object.assign(overviewBot, res.bot || {});
    botQqInput.value = overviewBot.bot_qq || "";
    liveGuilds.value = res.live_guilds || null;
    if (refresh) {
      if (res.live_profile?.ok) {
        emit("toast", "已刷新 Bot 实时资料", "success");
        emit("state-changed");
      } else if (res.live_profile) {
        emit(
          "toast",
          `刷新资料返回 ${res.live_profile.code}: ${res.live_profile.message}`,
          "warning",
        );
      }
    }
  } catch (error) {
    emit("toast", error?.message || "加载 Bot 概览失败", "error");
  } finally {
    loadingOverview.value = false;
  }
}

async function saveBotQq() {
  savingBotQq.value = true;
  try {
    const res = await apiPost("page/bot/update", {
      appid: props.appid,
      bot_qq: botQqInput.value.trim(),
    });
    Object.assign(overviewBot, res.bot || {});
    emit("toast", "Bot QQ 号已保存", "success");
    emit("state-changed");
  } catch (error) {
    emit("toast", error?.message || "保存 Bot QQ 失败", "error");
  } finally {
    savingBotQq.value = false;
  }
}

async function loadMenu() {
  loadingMenu.value = true;
  menuStatus.value = null;
  try {
    const res = await apiGet("page/menu", { appid: props.appid });
    if (res.ok) {
      menuJson.value = JSON.stringify(res.data || {}, null, 2);
      menuStatus.value = { ok: true, text: `拉取成功 (HTTP ${res.http_status || 200})` };
    } else {
      const codeStr = res.qq_code != null ? ` / qq_code=${res.qq_code}` : "";
      menuStatus.value = {
        ok: false,
        text: `${res.code}${codeStr}: ${res.message}`,
      };
    }
  } catch (error) {
    emit("toast", error?.message || "拉取菜单失败", "error");
  } finally {
    loadingMenu.value = false;
  }
}

async function saveMenu() {
  let parsed;
  try {
    parsed = JSON.parse(menuJson.value);
  } catch {
    emit("toast", "菜单 JSON 格式无效", "error");
    return;
  }
  savingMenu.value = true;
  try {
    const res = await apiPost("page/menu/save", {
      appid: props.appid,
      menu: parsed,
    });
    if (res.ok) {
      menuStatus.value = { ok: true, text: "菜单已保存并提交至腾讯接口" };
      emit("toast", "单聊菜单已更新", "success");
    } else {
      const codeStr = res.qq_code != null ? ` / qq_code=${res.qq_code}` : "";
      menuStatus.value = { ok: false, text: `${res.code}${codeStr}: ${res.message}` };
      emit("toast", res.message || "保存菜单失败", "warning");
    }
  } catch (error) {
    emit("toast", error?.message || "保存菜单失败", "error");
  } finally {
    savingMenu.value = false;
  }
}

function selectPanelScope(scope) {
  panelScope.value = scope;
  loadPanels();
}

async function loadPanels() {
  loadingPanels.value = true;
  panelError.value = "";
  try {
    const res = await apiGet("page/panels", {
      appid: props.appid,
      scope: panelScope.value,
    });
    if (res.ok) {
      const d = res.data || {};
      panels.value = d.panels || d.items || d.list || [];
    } else {
      panels.value = [];
      const codeStr = res.qq_code != null ? ` (qq_code=${res.qq_code})` : "";
      panelError.value = `${res.code}${codeStr}: ${res.message}`;
    }
  } catch (error) {
    panelError.value = error?.message || "查询指令面板失败";
  } finally {
    loadingPanels.value = false;
  }
}

function openPanelEditor(item) {
  if (item) {
    panelDialog.isNew = false;
    panelDialog.panelId = item.panel_id || item.id || "";
    panelDialog.jsonText = JSON.stringify({ panel: item.panel || item }, null, 2);
  } else {
    panelDialog.isNew = true;
    panelDialog.panelId = "";
    panelDialog.jsonText = JSON.stringify(
      {
        scope: panelScope.value,
        target_type: "all",
        panel: {
          remark: "",
          elements: [],
        },
      },
      null,
      2,
    );
  }
  panelDialog.open = true;
}

async function savePanel() {
  let parsed;
  try {
    parsed = JSON.parse(panelDialog.jsonText);
  } catch {
    emit("toast", "面板 JSON 格式无效", "error");
    return;
  }
  savingPanel.value = true;
  try {
    const res = panelDialog.isNew
      ? await apiPost("page/panels/create", { appid: props.appid, payload: parsed })
      : await apiPost("page/panels/update", {
          appid: props.appid,
          panel_id: panelDialog.panelId,
          panel: parsed,
        });
    if (res.ok) {
      panelDialog.open = false;
      emit("toast", panelDialog.isNew ? "指令面板已创建" : "指令面板已更新", "success");
      await loadPanels();
    } else {
      emit("toast", `${res.code}: ${res.message}`, "warning");
    }
  } catch (error) {
    emit("toast", error?.message || "提交面板失败", "error");
  } finally {
    savingPanel.value = false;
  }
}

async function deletePanel(item) {
  const pid = item.panel_id || item.id;
  if (!pid) {
    return;
  }
  try {
    const res = await apiPost("page/panels/delete", {
      appid: props.appid,
      panel_id: pid,
    });
    if (res.ok) {
      emit("toast", `已删除面板 ${pid}`, "success");
      await loadPanels();
    } else {
      emit("toast", `${res.code}: ${res.message}`, "warning");
    }
  } catch (error) {
    emit("toast", error?.message || "删除面板失败", "error");
  }
}

function openTargetDialog(item) {
  targetDialog.panelId = item.panel_id || item.id || "";
  targetDialog.op = "add";
  targetDialog.openidsText = "";
  targetDialog.open = true;
}

async function submitPanelTarget() {
  const ids = targetDialog.openidsText
    .split(/\r?\n/)
    .map((line) => line.trim())
    .filter(Boolean);
  if (!ids.length) {
    emit("toast", "请至少输入一个 OpenID", "warning");
    return;
  }
  savingPanel.value = true;
  try {
    const body = {
      appid: props.appid,
      panel_id: targetDialog.panelId,
      op: targetDialog.op,
    };
    if (panelScope.value === "c2c") {
      body.user_openids = ids;
    } else {
      body.group_openids = ids;
    }
    const res = await apiPost("page/panels/target", body);
    if (res.ok) {
      targetDialog.open = false;
      emit("toast", "已更新面板关联对象", "success");
    } else {
      emit("toast", `${res.code}: ${res.message}`, "warning");
    }
  } catch (error) {
    emit("toast", error?.message || "更新失败", "error");
  } finally {
    savingPanel.value = false;
  }
}

watch(
  () => [props.appid, props.refreshKey],
  () => {
    loadOverview(false);
  },
  { immediate: true },
);
</script>

<style scoped>
.bot-avatar {
  width: 48px;
  height: 48px;
  border-radius: 14px;
  object-fit: cover;
  border: 1px solid var(--qop-border);
}

.bot-avatar--placeholder {
  display: flex;
  align-items: center;
  justify-content: center;
  background: var(--qop-soft);
  color: rgb(var(--v-theme-primary));
}

.bot-qq-row {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
}

.bot-qq-row__input {
  flex: 1;
  min-width: 260px;
}

.cell-sub {
  font-size: 12px;
  color: var(--qop-muted);
}

.row-actions {
  display: inline-flex;
  align-items: center;
  gap: 6px;
}
</style>
