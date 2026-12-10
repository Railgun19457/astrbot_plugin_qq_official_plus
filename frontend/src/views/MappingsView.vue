<template>
  <div>
    <div class="stats-grid">
      <div class="kpi-card">
        <div class="kpi-card__label">已确认映射</div>
        <div class="kpi-card__value">{{ stats.confirmed_mappings }}</div>
      </div>
      <div class="kpi-card">
        <div class="kpi-card__label">待确认候选</div>
        <div class="kpi-card__value">{{ stats.candidate_mappings }}</div>
      </div>
      <div class="kpi-card">
        <div class="kpi-card__label">已观察未映射</div>
        <div class="kpi-card__value">{{ stats.unmapped_observed }}</div>
      </div>
      <div class="kpi-card">
        <div class="kpi-card__label">已配对 / 已登记群</div>
        <div class="kpi-card__value">
          {{ stats.paired_groups }} / {{ stats.total_groups }}
        </div>
      </div>
    </div>

    <div class="section-toolbar">
      <div>
        <h2 class="section-title">身份映射表</h2>
        <div class="section-subtitle">
          <template v-if="filters.status === 'observed'">
            共 {{ observedItems.length }} 位发过消息或被 @ 但尚未映射的用户
          </template>
          <template v-else>
            共 {{ total }} 条记录 · 第 {{ page }} / {{ totalPages }} 页（按 AppID 隔离）
          </template>
        </div>
      </div>

      <div class="toolbar-controls">
        <div class="range-switch" role="group">
          <button
            v-for="opt in statusOptions"
            :key="opt.value"
            type="button"
            class="range-chip"
            :class="{ active: filters.status === opt.value }"
            @click="selectStatus(opt.value)"
          >
            {{ opt.title }}
            <span
              v-if="opt.value === 'observed' && stats.unmapped_observed > 0"
              class="chip-badge"
            >
              {{ stats.unmapped_observed }}
            </span>
          </button>
        </div>

        <button
          v-if="filters.status === 'observed' && observedItems.length > 0"
          type="button"
          class="action-btn action-btn--primary"
          :disabled="busy"
          @click="avatarMatchObserved(null)"
        >
          <v-icon icon="$autofix" size="16" :class="{ 'spin-icon': busy }" />
          <span>头像比对自动匹配</span>
        </button>

        <button
          v-if="filters.status === 'observed' && observedItems.length > 0"
          type="button"
          class="action-btn"
          :disabled="busy"
          @click="enrichObserved(null)"
        >
          <v-icon icon="$sync" size="16" :class="{ 'spin-icon': busy }" />
          <span>批量查 /v2/users/info</span>
        </button>

        <button
          v-if="filters.status !== 'observed' && stats.candidate_mappings > 0"
          type="button"
          class="action-btn"
          :disabled="busy"
          @click="confirmHighConfidence"
        >
          <v-icon icon="$checkAll" size="16" />
          <span>确认高置信候选</span>
        </button>

        <button type="button" class="action-btn" @click="openImportDialog">
          <v-icon icon="$upload" size="16" />
          <span>导入</span>
        </button>

        <button type="button" class="action-btn" @click="exportJson">
          <v-icon icon="$download" size="16" />
          <span>导出</span>
        </button>

        <button
          type="button"
          class="action-btn action-btn--primary"
          @click="openEditDialog(null)"
        >
          <v-icon icon="$plus" size="16" />
          <span>手动新增</span>
        </button>
      </div>
    </div>

    <section class="panel-card">
      <div class="filter-row">
        <div class="filter-row__search">
          <v-text-field
            v-model="filters.keyword"
            placeholder="搜索 OpenID / QQ 号 / 昵称 / 群名片 / 备注"
            prepend-inner-icon="$search"
            density="compact"
            variant="outlined"
            hide-details
            clearable
            @keyup.enter="search"
            @click:clear="search"
          />
        </div>
        <button type="button" class="action-btn" @click="search">搜索</button>
      </div>

      <div v-if="loading && !items.length && !observedItems.length" class="loading-wrap">
        <v-progress-circular indeterminate color="primary" />
      </div>

      <!-- Observed Unmapped Users Table -->
      <div v-else-if="filters.status === 'observed'" class="table-wrap">
        <table class="data-table">
          <thead>
            <tr>
              <th>头像 / 昵称</th>
              <th>OpenID</th>
              <th>群名片</th>
              <th>所在群</th>
              <th>最近发言</th>
              <th class="text-right">操作</th>
            </tr>
          </thead>
          <tbody>
            <tr v-if="!observedItems.length">
              <td colspan="6" class="empty-cell">
                暂无未映射的观察用户（群内或私聊发过消息的成员会自动出现在这里）
              </td>
            </tr>
            <tr v-for="obs in observedItems" :key="obs.openid">
              <td>
                <div class="user-cell">
                  <img
                    :src="obs.avatar || officialAvatarUrl(obs.openid)"
                    alt=""
                    class="mini-avatar"
                  />
                  <span>{{ obs.username || "—" }}</span>
                </div>
              </td>
              <td>
                <div class="id-cell">
                  <span class="mono" :title="obs.openid">{{ shortId(obs.openid) }}</span>
                  <button
                    type="button"
                    class="icon-mini"
                    title="复制完整 OpenID"
                    @click="copyText(obs.openid)"
                  >
                    <v-icon icon="$copy" size="14" />
                  </button>
                </div>
              </td>
              <td>{{ obs.member_nickname || "—" }}</td>
              <td>
                <div v-if="obs.group_openid">
                  <div>{{ obs.group_name || shortId(obs.group_openid) }}</div>
                  <div v-if="obs.group_qq" class="mono cell-sub">群号: {{ obs.group_qq }}</div>
                </div>
                <span v-else class="cell-sub">私聊 (C2C)</span>
              </td>
              <td class="mono cell-sub">{{ formatTime(obs.last_seen_at) }}</td>
              <td class="text-right">
                <div class="row-actions">
                  <button
                    type="button"
                    class="action-btn action-btn--sm"
                    :disabled="busy"
                    @click="avatarMatchObserved(obs)"
                  >
                    <v-icon icon="$autofix" size="14" />
                    <span>头像匹配</span>
                  </button>
                  <button
                    type="button"
                    class="action-btn action-btn--sm"
                    :disabled="busy"
                    @click="enrichObserved(obs)"
                  >
                    <v-icon icon="$sync" size="14" />
                    <span>查资料</span>
                  </button>
                  <button
                    type="button"
                    class="action-btn action-btn--sm action-btn--primary"
                    @click="bindFromObserved(obs)"
                  >
                    <v-icon icon="$plus" size="14" />
                    <span>绑定 QQ</span>
                  </button>
                </div>
              </td>
            </tr>
          </tbody>
        </table>
      </div>

      <!-- Mapped Users Table -->
      <div v-else class="table-wrap">
        <table class="data-table">
          <thead>
            <tr>
              <th>用户 / QQ 号</th>
              <th>OpenID</th>
              <th>状态</th>
              <th>来源 / 置信度</th>
              <th>备注</th>
              <th>更新时间</th>
              <th class="text-right">操作</th>
            </tr>
          </thead>
          <tbody>
            <tr v-if="!items.length">
              <td colspan="7" class="empty-cell">
                {{
                  loading
                    ? "加载中…"
                    : stats.unmapped_observed > 0
                      ? `暂无已写入映射，当前有 ${stats.unmapped_observed} 位已观察发言用户，可切换到「已观察未映射」使用头像比对匹配，或先到「群配对与同步」抓取网页成员快照`
                      : "暂无映射记录，可点击右上角「手动新增」或在「群配对与同步」中导入"
                }}
              </td>
            </tr>
            <tr v-for="row in items" :key="row.openid">
              <td>
                <div class="user-cell">
                  <v-tooltip location="right" content-class="qop-avatar-tooltip">
                    <template #activator="{ props: tipProps }">
                      <img
                        v-bind="tipProps"
                        :src="qqAvatarUrl(row.qq)"
                        alt=""
                        class="user-avatar"
                      />
                    </template>
                    <div class="avatar-compare-card">
                      <div class="avatar-compare-card__side">
                        <img :src="officialAvatarUrl(row.openid)" alt="" class="compare-avatar" />
                        <span>官机头像</span>
                      </div>
                      <v-icon icon="$swap" size="16" class="compare-connector" />
                      <div class="avatar-compare-card__side">
                        <img :src="qqAvatarUrl(row.qq)" alt="" class="compare-avatar" />
                        <span>QQ 头像</span>
                      </div>
                    </div>
                  </v-tooltip>
                  <div>
                    <div class="d-flex align-center ga-2">
                      <span class="mono font-weight-medium">{{ row.qq }}</span>
                      <span v-if="row.nickname" class="cell-sub">{{ row.nickname }}</span>
                    </div>
                    <div v-if="row.group_card" class="cell-sub">
                      名片: {{ row.group_card }}
                    </div>
                  </div>
                </div>
              </td>
              <td>
                <div class="id-cell">
                  <span class="mono" :title="row.openid">{{ shortId(row.openid) }}</span>
                  <button
                    type="button"
                    class="icon-mini"
                    title="复制完整 OpenID"
                    @click="copyText(row.openid)"
                  >
                    <v-icon icon="$copy" size="14" />
                  </button>
                </div>
              </td>
              <td>
                <span
                  class="status-pill"
                  :class="row.status === 'confirmed' ? 'status-pill--ok' : 'status-pill--warn'"
                >
                  {{ row.status === "confirmed" ? "已确认" : "待确认" }}
                </span>
              </td>
              <td>
                <div>{{ sourceLabel(row.source) }}</div>
                <div class="cell-sub mono">{{ Math.round((row.confidence || 0) * 100) }}%</div>
              </td>
              <td>{{ row.remark || "—" }}</td>
              <td class="mono cell-sub">{{ formatTime(row.updated_at) }}</td>
              <td class="text-right">
                <div class="row-actions">
                  <button
                    v-if="row.status !== 'confirmed'"
                    type="button"
                    class="action-btn action-btn--sm"
                    @click="confirmOne(row)"
                  >
                    <v-icon icon="$check" size="14" />
                    <span>确认</span>
                  </button>
                  <button
                    type="button"
                    class="action-btn action-btn--sm"
                    @click="openEditDialog(row)"
                  >
                    <v-icon icon="$edit" size="14" />
                    <span>编辑</span>
                  </button>
                  <button
                    type="button"
                    class="action-btn action-btn--sm"
                    @click="removeOne(row)"
                  >
                    <v-icon icon="$delete" size="14" />
                  </button>
                </div>
              </td>
            </tr>
          </tbody>
        </table>
      </div>

      <div v-if="filters.status !== 'observed' && totalPages > 1" class="pager-bar">
        <button
          type="button"
          class="action-btn action-btn--sm"
          :disabled="page <= 1"
          @click="goPage(page - 1)"
        >
          上一页
        </button>
        <span class="mono cell-sub">{{ page }} / {{ totalPages }}</span>
        <button
          type="button"
          class="action-btn action-btn--sm"
          :disabled="page >= totalPages"
          @click="goPage(page + 1)"
        >
          下一页
        </button>
      </div>
    </section>

    <!-- Add / Edit Dialog -->
    <v-dialog v-model="editDialog.open" max-width="520">
      <v-card>
        <v-card-title class="text-h3 pa-4 pb-0 pl-6">
          {{ editDialog.isNew ? "新增身份映射" : "编辑身份映射" }}
        </v-card-title>
        <v-card-text class="pt-4">
          <div
            v-if="editDialog.form.openid.trim() && /^\d{5,15}$/.test(editDialog.form.qq.trim())"
            class="dialog-avatar-verify mb-4"
          >
            <div class="dialog-avatar-verify__side">
              <img
                :src="officialAvatarUrl(editDialog.form.openid.trim())"
                alt=""
                class="compare-avatar"
              />
              <div>
                <div class="dialog-avatar-verify__label">官机 OpenID 头像</div>
                <div class="mono cell-sub">{{ shortId(editDialog.form.openid.trim()) }}</div>
              </div>
            </div>
            <v-icon icon="$swap" size="18" class="compare-connector" />
            <div class="dialog-avatar-verify__side">
              <img
                :src="qqAvatarUrl(editDialog.form.qq.trim())"
                alt=""
                class="compare-avatar"
              />
              <div>
                <div class="dialog-avatar-verify__label">真实 QQ 头像</div>
                <div class="mono cell-sub">{{ editDialog.form.qq.trim() }}</div>
              </div>
            </div>
          </div>

          <v-text-field
            v-model="editDialog.form.openid"
            label="用户 OpenID"
            :disabled="!editDialog.isNew"
            variant="outlined"
            density="comfortable"
            class="mb-3"
          />
          <v-text-field
            v-model="editDialog.form.qq"
            label="真实 QQ 号"
            variant="outlined"
            density="comfortable"
            class="mb-3"
          />
          <v-select
            v-if="bindingCandidates.length"
            :model-value="selectedBindingCandidate"
            :items="bindingCandidates"
            label="群内匹配候选"
            variant="outlined"
            density="comfortable"
            hide-details
            class="mb-3"
            @update:model-value="editDialog.form.qq = $event"
          />
          <p
            v-else-if="candidateLookupMessage"
            class="text-body-2 text-medium-emphasis mb-3"
            role="status"
          >
            {{ candidateLookupMessage }}
          </p>
          <v-select
            v-model="editDialog.form.status"
            label="状态"
            :items="[
              { title: '已确认（可供插件和聊天注入使用）', value: 'confirmed' },
              { title: '待确认候选', value: 'candidate' },
            ]"
            variant="outlined"
            density="comfortable"
            class="mb-3"
          />
          <v-text-field
            v-model="editDialog.form.nickname"
            label="QQ 昵称（可选）"
            variant="outlined"
            density="comfortable"
            class="mb-3"
          />
          <v-text-field
            v-model="editDialog.form.group_card"
            label="群名片（可选）"
            variant="outlined"
            density="comfortable"
            class="mb-3"
          />
          <v-text-field
            v-model="editDialog.form.remark"
            label="备注（可选）"
            variant="outlined"
            density="comfortable"
          />
        </v-card-text>
        <v-card-actions class="pa-4 pt-0">
          <v-spacer />
          <v-btn variant="text" @click="editDialog.open = false">取消</v-btn>
          <v-btn variant="tonal" color="primary" :loading="busy" @click="saveEdit">
            保存
          </v-btn>
        </v-card-actions>
      </v-card>
    </v-dialog>

    <!-- Batch Import Dialog -->
    <v-dialog v-model="importDialog.open" max-width="620">
      <v-card>
        <v-card-title class="text-h3 pa-4 pb-0 pl-6">批量导入映射 (JSON)</v-card-title>
        <v-card-text class="pt-4">
          <div class="cell-sub mb-2">
            支持粘贴对象数组或导出的 JSON（每项包含 openid、qq，可选 status / nickname / remark）。
          </div>
          <v-textarea
            v-model="importDialog.text"
            rows="8"
            variant="outlined"
            placeholder='[{"openid": "CA24BFB0...", "qq": "1655889660", "status": "confirmed"}]'
          />
          <v-checkbox
            v-model="importDialog.overwriteConfirmed"
            label="允许覆盖已有「已确认」映射"
            density="compact"
            hide-details
          />
        </v-card-text>
        <v-card-actions class="pa-4 pt-0">
          <v-spacer />
          <v-btn variant="text" @click="importDialog.open = false">取消</v-btn>
          <v-btn variant="tonal" color="primary" :loading="busy" @click="submitImport">
            执行导入
          </v-btn>
        </v-card-actions>
      </v-card>
    </v-dialog>
  </div>
</template>

<script setup>
import { computed, reactive, ref, watch } from "vue";
import { apiGet, apiPost } from "../api";
import { formatTime } from "../i18n";

const props = defineProps({
  appid: { type: String, required: true },
  refreshKey: { type: Number, default: 0 },
});
const emit = defineEmits(["toast"]);

const loading = ref(false);
const busy = ref(false);
const items = ref([]);
const observedItems = ref([]);
const total = ref(0);
const page = ref(1);
const pageSize = 20;
const stats = reactive({
  confirmed_mappings: 0,
  candidate_mappings: 0,
  unmapped_observed: 0,
  total_groups: 0,
  paired_groups: 0,
  web_synced_groups: 0,
});

const filters = reactive({ status: "all", keyword: "" });
const statusOptions = [
  { title: "全部", value: "all" },
  { title: "已确认", value: "confirmed" },
  { title: "待确认", value: "candidate" },
  { title: "已观察未映射", value: "observed" },
];

const totalPages = computed(() => Math.max(1, Math.ceil(total.value / pageSize)));

const editDialog = reactive({
  open: false,
  isNew: true,
  observedMember: null,
  form: {
    openid: "",
    qq: "",
    status: "confirmed",
    nickname: "",
    group_card: "",
    remark: "",
  },
});

const bindingCandidates = ref([]);
const candidateLookupMessage = ref("");
const selectedBindingCandidate = computed(() => {
  const qq = editDialog.form.qq.trim();
  return bindingCandidates.value.some((item) => item.value === qq) ? qq : null;
});
const candidateLookupMember = computed(() => {
  const obs = editDialog.observedMember;
  if (!editDialog.open || !obs?.group_openid || !obs.group_qq) {
    return null;
  }
  return editDialog.form.openid.trim() === obs.openid ? obs : null;
});

const importDialog = reactive({
  open: false,
  text: "",
  overwriteConfirmed: false,
});

function shortId(value) {
  const s = String(value || "");
  return s.length > 16 ? `${s.slice(0, 10)}…${s.slice(-6)}` : s;
}

function officialAvatarUrl(openid) {
  return `https://q.qlogo.cn/qqapp/${props.appid}/${openid}/100`;
}

function qqAvatarUrl(qq) {
  return `https://q1.qlogo.cn/g?b=qq&nk=${qq}&s=100`;
}

function sourceLabel(src) {
  const map = {
    manual: "手动录入",
    official_members_sync: "官机对表",
    avatar_match: "头像比对匹配",
    speak_time_match: "发言时间匹配",
    event_match: "事件匹配",
    event_auto_match: "发言自动匹配",
    import: "批量导入",
    plugin: "插件写入",
  };
  return map[src] || src || "未知";
}

function copyText(text) {
  // The plugin iframe's sandbox blocks the async Clipboard API.
  const previousFocus = document.activeElement;
  const textarea = document.createElement("textarea");
  textarea.value = text;
  textarea.readOnly = true;
  Object.assign(textarea.style, {
    position: "fixed",
    top: "0",
    left: "-9999px",
    opacity: "0",
  });
  document.body.append(textarea);

  let copied;
  try {
    textarea.focus({ preventScroll: true });
    textarea.select();
    textarea.setSelectionRange(0, text.length);
    copied = document.execCommand("copy");
  } catch {
    copied = false;
  } finally {
    textarea.remove();
    previousFocus?.focus?.({ preventScroll: true });
  }

  if (copied) {
    emit("toast", "已复制到剪贴板", "success");
  } else {
    emit("toast", "复制失败", "warning");
  }
}

async function load() {
  loading.value = true;
  try {
    if (filters.status === "observed") {
      const res = await apiGet("page/observed", {
        appid: props.appid,
        keyword: filters.keyword,
      });
      observedItems.value = res.items || [];
      Object.assign(stats, res.stats || {});
    } else {
      const res = await apiGet("page/mappings", {
        appid: props.appid,
        status: filters.status,
        keyword: filters.keyword,
        page: page.value,
        page_size: pageSize,
      });
      items.value = res.items || [];
      total.value = res.total || 0;
      Object.assign(stats, res.stats || {});
    }
  } catch (error) {
    emit("toast", error?.message || "加载数据失败", "error");
  } finally {
    loading.value = false;
  }
}

function selectStatus(status) {
  filters.status = status;
  page.value = 1;
  load();
}

function search() {
  page.value = 1;
  load();
}

function goPage(nextPage) {
  page.value = nextPage;
  load();
}

function openEditDialog(row) {
  editDialog.observedMember = null;
  if (row) {
    editDialog.isNew = false;
    editDialog.form = {
      openid: row.openid,
      qq: row.qq,
      status: row.status,
      nickname: row.nickname || "",
      group_card: row.group_card || "",
      remark: row.remark || "",
    };
  } else {
    editDialog.isNew = true;
    editDialog.form = {
      openid: "",
      qq: "",
      status: "confirmed",
      nickname: "",
      group_card: "",
      remark: "",
    };
  }
  editDialog.open = true;
}

function bindFromObserved(obs) {
  editDialog.isNew = true;
  editDialog.observedMember = obs;
  editDialog.form = {
    openid: obs.openid,
    qq: "",
    status: "confirmed",
    nickname: obs.username || "",
    group_card: obs.member_nickname || "",
    remark: obs.group_name ? `来自群 ${obs.group_name}` : "",
  };
  editDialog.open = true;
}

watch(candidateLookupMember, async (obs, _, onCleanup) => {
  bindingCandidates.value = [];
  candidateLookupMessage.value = "";
  if (!obs) return;

  let active = true;
  onCleanup(() => {
    active = false;
  });

  candidateLookupMessage.value = "正在查找群内匹配候选…";
  try {
    const preview = await apiPost("page/groups/member-match-preview", {
      appid: props.appid,
      group_openid: obs.group_openid,
      member_openid: obs.openid,
    });
    if (!active) return;

    const conflict = preview.conflicts?.find((item) => item.openid === obs.openid);
    const match = preview.matches?.find((item) => item.openid === obs.openid);
    const candidates = [...(conflict?.candidates || [])];
    if (match) {
      candidates.push({
        qq: match.qq,
        nick: match.nickname,
        card: match.group_card,
        rule: match.rule,
      });
    }
    bindingCandidates.value = candidates.map((candidate) => {
      const names = [...new Set([candidate.card, candidate.nick].filter(Boolean))];
      return {
        title: [candidate.qq, ...names].join(" · "),
        value: candidate.qq,
        props: {
          prependAvatar: qqAvatarUrl(candidate.qq),
          subtitle: conflict && candidates.length === 1 ? conflict.reason : candidate.rule,
        },
      };
    });
    candidateLookupMessage.value = bindingCandidates.value.length ? "" : "暂无群内匹配候选";
  } catch {
    if (active) candidateLookupMessage.value = "群内匹配候选加载失败";
  }
});

async function avatarMatchObserved(obs) {
  busy.value = true;
  try {
    const payload = { appid: props.appid, force_refresh: Boolean(obs) };
    if (obs) {
      payload.openids = [obs.openid];
    }
    const res = await apiPost("page/observed/avatar-match", payload);
    const matched = res.matched || 0;
    const conflicts = res.conflicts || 0;
    const tip = conflicts ? `，冲突 ${conflicts} 人需人工核对` : "";
    emit(
      "toast",
      matched
        ? `头像比对完成：已匹配 ${matched} 条候选映射${tip}`
        : `已核对 ${res.checked || 0} 人，暂无新增唯一命中（请先确保已抓取网页群成员快照）${tip}`,
      matched ? "success" : "warning",
    );
    await load();
  } catch (error) {
    emit("toast", error?.message || "头像比对匹配失败", "error");
  } finally {
    busy.value = false;
  }
}

async function enrichObserved(obs) {
  busy.value = true;
  try {
    const payload = { appid: props.appid, force: true };
    if (obs) {
      payload.openids = [obs.openid];
      if (obs.group_openid) {
        payload.group_openid = obs.group_openid;
      }
    }
    const res = await apiPost("page/observed/enrich", payload);
    const parts = [`成功 ${res.enriched || 0}`];
    if (res.no_friend) {
      parts.push(`无好友关系(40184001) ${res.no_friend}`);
    }
    if (res.failed) {
      parts.push(`失败 ${res.failed}`);
    }
    if (res.auto_matched) {
      parts.push(`自动匹配候选 ${res.auto_matched}`);
    }
    emit("toast", `用户资料查询完成：${parts.join("，")}`, res.enriched ? "success" : "warning");
    await load();
  } catch (error) {
    emit("toast", error?.message || "查询用户资料失败", "error");
  } finally {
    busy.value = false;
  }
}

async function saveEdit() {
  busy.value = true;
  try {
    await apiPost("page/mappings/upsert", {
      appid: props.appid,
      ...editDialog.form,
    });
    editDialog.open = false;
    emit("toast", "映射已保存", "success");
    await load();
  } catch (error) {
    emit("toast", error?.message || "保存失败", "error");
  } finally {
    busy.value = false;
  }
}

async function confirmOne(row) {
  busy.value = true;
  try {
    await apiPost("page/mappings/confirm", {
      appid: props.appid,
      openid: row.openid,
    });
    emit("toast", `已确认 ${row.qq}`, "success");
    await load();
  } catch (error) {
    emit("toast", error?.message || "确认失败", "error");
  } finally {
    busy.value = false;
  }
}

async function confirmHighConfidence() {
  busy.value = true;
  try {
    const res = await apiPost("page/mappings/confirm-high", {
      appid: props.appid,
    });
    const pct = Math.round((res.threshold ?? 0.8) * 100);
    emit(
      "toast",
      `已批量确认 ${res.confirmed_count || 0} 条高置信候选（阈值 ≥ ${pct}%）`,
      "success",
    );
    await load();
  } catch (error) {
    emit("toast", error?.message || "批量确认失败", "error");
  } finally {
    busy.value = false;
  }
}

async function removeOne(row) {
  busy.value = true;
  try {
    await apiPost("page/mappings/delete", {
      appid: props.appid,
      openid: row.openid,
    });
    emit("toast", "已删除映射", "success");
    await load();
  } catch (error) {
    emit("toast", error?.message || "删除失败", "error");
  } finally {
    busy.value = false;
  }
}

function openImportDialog() {
  importDialog.text = "";
  importDialog.overwriteConfirmed = false;
  importDialog.open = true;
}

async function submitImport() {
  let parsed;
  try {
    parsed = JSON.parse(importDialog.text);
  } catch {
    emit("toast", "JSON 格式不正确", "error");
    return;
  }
  const rows = Array.isArray(parsed) ? parsed : parsed?.items;
  if (!Array.isArray(rows) || !rows.length) {
    emit("toast", "未在 JSON 中找到可导入的数组", "warning");
    return;
  }
  busy.value = true;
  try {
    const res = await apiPost("page/mappings/import", {
      appid: props.appid,
      items: rows,
      overwrite_confirmed: importDialog.overwriteConfirmed,
    });
    importDialog.open = false;
    emit(
      "toast",
      `导入完成：成功 ${res.imported} 条，跳过 ${res.skipped} 条`,
      "success",
    );
    await load();
  } catch (error) {
    emit("toast", error?.message || "导入失败", "error");
  } finally {
    busy.value = false;
  }
}

async function exportJson() {
  try {
    const res = await apiGet("page/mappings/export", { appid: props.appid });
    const text = JSON.stringify(res, null, 2);
    const blob = new Blob([text], { type: "application/json;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `qq-official-mappings-${props.appid}.json`;
    a.click();
    URL.revokeObjectURL(url);
    emit("toast", `已导出 ${res.count || 0} 条记录`, "success");
  } catch (error) {
    emit("toast", error?.message || "导出失败", "error");
  }
}

watch(() => [props.appid, props.refreshKey], load, { immediate: true });
</script>

<style scoped>
.filter-row {
  display: flex;
  align-items: center;
  gap: 10px;
  margin-bottom: 14px;
}

.filter-row__search {
  flex: 1;
  min-width: 240px;
}

.id-cell {
  display: inline-flex;
  align-items: center;
  gap: 6px;
}

.user-cell {
  display: inline-flex;
  align-items: center;
  gap: 10px;
}

.user-avatar {
  width: 30px;
  height: 30px;
  border-radius: 50%;
  object-fit: cover;
  border: 1px solid var(--qop-border);
  cursor: zoom-in;
  flex-shrink: 0;
}

.mini-avatar {
  width: 26px;
  height: 26px;
  border-radius: 50%;
  object-fit: cover;
  border: 1px solid var(--qop-border);
  flex-shrink: 0;
}

.avatar-compare-card {
  display: inline-flex;
  align-items: center;
  gap: 10px;
  padding: 4px 2px;
}

.avatar-compare-card__side {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 4px;
  font-size: 11px;
}

.compare-avatar {
  width: 40px;
  height: 40px;
  border-radius: 50%;
  object-fit: cover;
  border: 1px solid var(--qop-border-strong);
  flex-shrink: 0;
}

.compare-connector {
  color: var(--qop-muted);
  flex-shrink: 0;
}

.dialog-avatar-verify {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 10px 14px;
  border-radius: 12px;
  border: 1px solid var(--qop-border);
  background: var(--qop-soft);
}

.dialog-avatar-verify__side {
  display: inline-flex;
  align-items: center;
  gap: 10px;
}

.dialog-avatar-verify__label {
  font-size: 12px;
  font-weight: 600;
}

.chip-badge {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  min-width: 16px;
  height: 16px;
  padding: 0 5px;
  margin-left: 4px;
  border-radius: 999px;
  font-size: 11px;
  background: var(--qop-warning-soft);
  color: rgb(var(--v-theme-warning));
}

.icon-mini {
  border: none;
  background: transparent;
  color: var(--qop-muted);
  cursor: pointer;
  padding: 2px;
  border-radius: 4px;
}

.icon-mini:hover {
  color: var(--qop-text);
  background: var(--qop-soft);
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

.pager-bar {
  display: flex;
  align-items: center;
  justify-content: flex-end;
  gap: 12px;
  margin-top: 14px;
}
</style>
