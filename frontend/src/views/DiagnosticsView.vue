<template>
  <div>
    <div class="section-toolbar">
      <div>
        <h2 class="section-title">官机 API v2 接口诊断</h2>
        <div class="section-subtitle">
          逐项探测当前 AppID 与目标群的实际接口权限、HTTP 状态码、腾讯业务错误码与原始响应
        </div>
      </div>

      <div class="toolbar-controls">
        <button
          type="button"
          class="action-btn action-btn--primary"
          :disabled="running || !bot?.online"
          @click="runProbes(null)"
        >
          <v-icon icon="$play" size="16" />
          <span>全量只读探测</span>
        </button>
      </div>
    </div>

    <section class="panel-card mb-4">
      <div class="probe-target-row">
        <div class="probe-target-row__select">
          <v-select
            v-model="selectedGroupOpenid"
            :items="groupOptions"
            label="选择测试群（用于群接口探测，可留空仅测 Bot/全局接口）"
            clearable
            density="compact"
            variant="outlined"
            hide-details
          />
        </div>
        <div class="probe-target-row__manual">
          <v-text-field
            v-model="selectedGroupOpenid"
            label="或直接输入 group_openid"
            density="compact"
            variant="outlined"
            hide-details
          />
        </div>
      </div>
    </section>

    <section class="panel-card">
      <div class="table-wrap">
        <table class="data-table">
          <thead>
            <tr>
              <th>接口</th>
              <th>路径</th>
              <th>结果状态</th>
              <th>HTTP / 腾讯码</th>
              <th>说明 / Trace ID</th>
              <th class="text-right">操作</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="probe in catalog" :key="probe.id">
              <td class="font-weight-medium">{{ probe.label }}</td>
              <td class="mono cell-sub">{{ probe.method }} {{ probe.path }}</td>
              <td>
                <template v-if="resultsById[probe.id]">
                  <span
                    v-if="resultsById[probe.id].skipped"
                    class="status-pill status-pill--muted"
                  >
                    已跳过
                  </span>
                  <span
                    v-else-if="resultsById[probe.id].ok"
                    class="status-pill status-pill--ok"
                  >
                    可用 (ok)
                  </span>
                  <span
                    v-else-if="resultsById[probe.id].code === 'no_permission' || resultsById[probe.id].code === 'group_permission_disabled'"
                    class="status-pill status-pill--warn"
                  >
                    {{ resultsById[probe.id].code }}
                  </span>
                  <span v-else class="status-pill status-pill--err">
                    {{ resultsById[probe.id].code }}
                  </span>
                </template>
                <span v-else class="cell-sub">未测试</span>
              </td>
              <td class="mono cell-sub">
                <template v-if="resultsById[probe.id] && !resultsById[probe.id].skipped">
                  {{ resultsById[probe.id].http_status ?? "—" }}
                  /
                  {{ resultsById[probe.id].qq_code ?? "—" }}
                </template>
                <span v-else>—</span>
              </td>
              <td>
                <template v-if="resultsById[probe.id]">
                  <div>
                    {{
                      resultsById[probe.id].skipped
                        ? resultsById[probe.id].reason
                        : resultsById[probe.id].message
                    }}
                  </div>
                  <div v-if="resultsById[probe.id].trace_id" class="mono cell-sub">
                    trace: {{ resultsById[probe.id].trace_id }}
                  </div>
                </template>
                <span v-else class="cell-sub">—</span>
              </td>
              <td class="text-right">
                <div class="row-actions">
                  <button
                    type="button"
                    class="action-btn action-btn--sm"
                    :disabled="running || !bot?.online"
                    @click="runProbes([probe.id])"
                  >
                    <v-icon icon="$play" size="14" />
                    <span>单测</span>
                  </button>
                  <button
                    v-if="resultsById[probe.id] && !resultsById[probe.id].skipped"
                    type="button"
                    class="action-btn action-btn--sm"
                    @click="inspectResult(probe, resultsById[probe.id])"
                  >
                    详情
                  </button>
                </div>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
    </section>

    <v-dialog v-model="detailDialog.open" max-width="720">
      <v-card>
        <v-card-title class="text-h3 pa-4 pb-0 pl-6">
          {{ detailDialog.title }}
        </v-card-title>
        <v-card-text class="pt-4">
          <pre class="json-box">{{ detailDialog.json }}</pre>
        </v-card-text>
        <v-card-actions class="pa-4 pt-0">
          <v-spacer />
          <v-btn variant="tonal" @click="detailDialog.open = false">关闭</v-btn>
        </v-card-actions>
      </v-card>
    </v-dialog>
  </div>
</template>

<script setup>
import { computed, reactive, ref, watch } from "vue";
import { apiGet, apiPost } from "../api";

const props = defineProps({
  appid: { type: String, required: true },
  bot: { type: Object, default: null },
  refreshKey: { type: Number, default: 0 },
});
const emit = defineEmits(["toast"]);

const catalog = ref([]);
const groups = ref([]);
const selectedGroupOpenid = ref("");
const running = ref(false);
const resultsById = reactive({});

const detailDialog = reactive({
  open: false,
  title: "",
  json: "",
});

const groupOptions = computed(() =>
  groups.value.map((g) => ({
    title: `${g.group_name || g.group_openid}${g.group_qq ? ` (${g.group_qq})` : ""}`,
    value: g.group_openid,
  })),
);

async function loadMeta() {
  try {
    const [catRes, grpRes] = await Promise.all([
      apiGet("page/diagnostics/catalog"),
      apiGet("page/groups", { appid: props.appid }),
    ]);
    catalog.value = catRes.probes || [];
    groups.value = grpRes.groups || [];
    if (!selectedGroupOpenid.value && groups.value.length) {
      selectedGroupOpenid.value = groups.value[0].group_openid;
    }
  } catch (error) {
    emit("toast", error?.message || "加载诊断配置失败", "error");
  }
}

async function runProbes(probeIds) {
  running.value = true;
  try {
    const res = await apiPost("page/diagnostics/probe", {
      appid: props.appid,
      group_openid: selectedGroupOpenid.value || "",
      probe_ids: probeIds,
    });
    for (const item of res.results || []) {
      resultsById[item.id] = item;
    }
    emit("toast", `已完成 ${(res.results || []).length} 项接口探测`, "success");
  } catch (error) {
    emit("toast", error?.message || "接口探测失败", "error");
  } finally {
    running.value = false;
  }
}

function inspectResult(probe, result) {
  detailDialog.title = `${probe.label} (${probe.path})`;
  detailDialog.json = JSON.stringify(result, null, 2);
  detailDialog.open = true;
}

watch(() => [props.appid, props.refreshKey], loadMeta, { immediate: true });
</script>

<style scoped>
.probe-target-row {
  display: flex;
  align-items: center;
  gap: 12px;
  flex-wrap: wrap;
}

.probe-target-row__select,
.probe-target-row__manual {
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
