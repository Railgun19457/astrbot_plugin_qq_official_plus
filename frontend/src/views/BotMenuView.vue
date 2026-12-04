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
            <span>刷新实时资料</span>
          </button>
        </div>
      </div>

      <div class="bot-qq-row">
        <div class="bot-qq-row__input">
          <v-text-field
            v-model="botQqInput"
            label="Bot 真实 QQ 号（自动从官方 /users/@me 获取，亦可手动覆盖）"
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
            配置单聊底部菜单（最多 10 个一级项，支持发送消息、跳转链接、折叠子菜单与开关；也可切至 JSON 进阶编辑）
          </div>
        </div>
        <div class="toolbar-controls">
          <div class="range-switch" role="group">
            <button
              type="button"
              class="range-chip"
              :class="{ active: menuMode === 'visual' }"
              @click="switchMenuMode('visual')"
            >
              <v-icon icon="$visual" size="14" class="mr-1" />
              可视化编辑
            </button>
            <button
              type="button"
              class="range-chip"
              :class="{ active: menuMode === 'json' }"
              @click="switchMenuMode('json')"
            >
              <v-icon icon="$codeJson" size="14" class="mr-1" />
              JSON 源码
            </button>
          </div>
          <button
            type="button"
            class="action-btn"
            :disabled="loadingMenu || !overviewBot.online"
            @click="loadMenu"
          >
            <v-icon icon="$refresh" size="16" :class="{ 'spin-icon': loadingMenu }" />
            <span>重新拉取</span>
          </button>
          <button
            type="button"
            class="action-btn action-btn--primary"
            :disabled="savingMenu || !overviewBot.online"
            @click="saveMenu"
          >
            <v-icon icon="$save" size="15" />
            <span>{{ savingMenu ? "提交中…" : "保存菜单" }}</span>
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
        <div>{{ menuStatus.text }}</div>
        <div v-if="menuStatus.detail" class="mono cell-sub mt-1">
          {{ menuStatus.detail }}
        </div>
      </v-alert>

      <!-- Visual Menu Builder -->
      <div v-if="menuMode === 'visual'">
        <div v-if="menuItems.length" class="menu-preview-bar mb-3">
          <span class="cell-sub">底部菜单预览：</span>
          <div class="menu-preview-bar__chips">
            <span
              v-for="(item, idx) in menuItems"
              :key="`prev-${idx}`"
              class="menu-preview-btn"
            >
              <span>{{ item.name || `菜单 ${idx + 1}` }}</span>
              <span v-if="item.type === 'menu'" class="cell-sub">▾</span>
            </span>
          </div>
        </div>

        <div v-if="!menuItems.length" class="empty-editor-box mb-3">
          当前暂无菜单项，点击下方按钮添加菜单项（保存空列表会清空底部菜单）。
        </div>

        <div v-else class="editor-list mb-3">
          <div
            v-for="(item, idx) in menuItems"
            :key="`menu-${idx}`"
            class="editor-item"
          >
            <div class="editor-item__header">
              <span class="status-pill status-pill--muted mono">#{{ idx + 1 }}</span>
              <div class="row-actions">
                <button
                  type="button"
                  class="icon-mini"
                  title="上移"
                  :disabled="idx === 0"
                  @click="moveListItem(menuItems, idx, -1)"
                >
                  <v-icon icon="$up" size="15" />
                </button>
                <button
                  type="button"
                  class="icon-mini"
                  title="下移"
                  :disabled="idx === menuItems.length - 1"
                  @click="moveListItem(menuItems, idx, 1)"
                >
                  <v-icon icon="$down" size="15" />
                </button>
                <button
                  type="button"
                  class="icon-mini"
                  title="删除"
                  @click="menuItems.splice(idx, 1)"
                >
                  <v-icon icon="$delete" size="15" />
                </button>
              </div>
            </div>

            <div class="editor-grid">
              <v-text-field
                v-model="item.name"
                label="菜单名称（≤10字符 / 5汉字）"
                placeholder="例如 帮助"
                density="compact"
                variant="outlined"
                hide-details
              />
              <v-select
                v-model="item.type"
                label="交互类型"
                :items="menuItemTypeOptions"
                density="compact"
                variant="outlined"
                hide-details
                @update:model-value="onMenuTypeChange(item)"
              />
              <v-text-field
                v-if="item.type === 'send_message'"
                v-model="item.send_message"
                label="填入输入框内容"
                placeholder="例如 /help"
                density="compact"
                variant="outlined"
                hide-details
              />
              <v-text-field
                v-else-if="item.type === 'link'"
                v-model="item.link"
                label="跳转链接 (必须 https:// 开头)"
                placeholder="https://example.com"
                density="compact"
                variant="outlined"
                hide-details
              />
              <div
                v-else-if="item.type === 'switch'"
                class="d-flex align-center ga-3"
              >
                <v-text-field
                  v-model="item.switch.switch_id"
                  label="开关标识 (switch_id)"
                  placeholder="例如 search"
                  density="compact"
                  variant="outlined"
                  hide-details
                  style="flex: 1 1 auto; min-width: 140px"
                />
                <v-switch
                  v-model="item.switch.default"
                  label="默认开"
                  color="primary"
                  density="compact"
                  hide-details
                  inset
                />
              </div>
            </div>

            <!-- Sub-menu items when type === 'menu' -->
            <div v-if="item.type === 'menu'" class="submenu-box mt-3">
              <div class="d-flex align-center justify-space-between mb-2">
                <span class="cell-sub">
                  二级子菜单（{{ item.sub_menu_items.length }} / 5，仅支持发送消息或链接）
                </span>
                <button
                  type="button"
                  class="action-btn action-btn--sm"
                  :disabled="item.sub_menu_items.length >= 5"
                  @click="addSubMenuItem(item)"
                >
                  <v-icon icon="$plus" size="14" />
                  <span>添加子项</span>
                </button>
              </div>
              <div
                v-for="(sub, sIdx) in item.sub_menu_items"
                :key="`sub-${idx}-${sIdx}`"
                class="submenu-row"
              >
                <v-text-field
                  v-model="sub.name"
                  label="子项名称（≤14字符）"
                  density="compact"
                  variant="outlined"
                  hide-details
                />
                <v-select
                  v-model="sub.type"
                  label="类型"
                  :items="subMenuTypeOptions"
                  density="compact"
                  variant="outlined"
                  hide-details
                />
                <v-text-field
                  v-if="sub.type === 'send_message'"
                  v-model="sub.send_message"
                  label="填入输入框内容"
                  placeholder="/sign"
                  density="compact"
                  variant="outlined"
                  hide-details
                />
                <v-text-field
                  v-else
                  v-model="sub.link"
                  label="跳转链接 (https://)"
                  placeholder="https://example.com"
                  density="compact"
                  variant="outlined"
                  hide-details
                />
                <button
                  type="button"
                  class="icon-mini"
                  title="删除子项"
                  @click="item.sub_menu_items.splice(sIdx, 1)"
                >
                  <v-icon icon="$delete" size="15" />
                </button>
              </div>
            </div>
          </div>
        </div>

        <div class="d-flex align-center justify-space-between flex-wrap ga-2">
          <button
            type="button"
            class="action-btn"
            :disabled="menuItems.length >= 10"
            @click="addMenuItem"
          >
            <v-icon icon="$plus" size="16" />
            <span>添加菜单项（{{ menuItems.length }} / 10）</span>
          </button>
          <span class="cell-sub">
            提交时自动组装标准 PUT /v2/menu 载荷（仅单聊生效，频率上限 5 QPM）
          </span>
        </div>
      </div>

      <!-- Advanced JSON Editor -->
      <div v-else>
        <v-textarea
          v-model="menuJson"
          rows="10"
          variant="outlined"
          class="mono"
          placeholder='{"menu": {"items": []}}'
          hide-details
        />
      </div>
    </section>

    <!-- Command Panels Card -->
    <section class="panel-card">
      <div class="section-toolbar">
        <div>
          <h3 class="section-title">指令面板管理（/v2/panels）</h3>
          <div class="section-subtitle">
            按场景自动拉取并可视化管理指令面板（支持最多 20 个指令/外链项与指定群/用户目标）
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
            <span>刷新</span>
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
              <th>备注与指令项</th>
              <th class="text-right">操作</th>
            </tr>
          </thead>
          <tbody>
            <tr v-if="!panels.length">
              <td colspan="4" class="empty-cell">
                当前场景（{{ panelScope }}）暂无已配置的指令面板
              </td>
            </tr>
            <tr v-for="p in panels" :key="p.panel_id || p.id">
              <td class="mono">{{ p.panel_id || p.id }}</td>
              <td>
                <span class="status-pill status-pill--muted">
                  {{ p.target_type === "specific" ? "指定对象" : "全部生效" }}
                </span>
              </td>
              <td>
                <div v-if="p.panel?.remark" class="font-weight-medium mb-1">
                  {{ p.panel.remark }}
                </div>
                <div class="d-flex flex-wrap ga-1">
                  <span
                    v-for="(el, i) in extractPanelItems(p).slice(0, 8)"
                    :key="`${p.panel_id || p.id}-${i}`"
                    class="status-pill status-pill--muted"
                  >
                    {{ el.name || el.type }}
                  </span>
                  <span
                    v-if="extractPanelItems(p).length > 8"
                    class="cell-sub"
                  >
                    +{{ extractPanelItems(p).length - 8 }} 项
                  </span>
                  <span
                    v-if="!extractPanelItems(p).length && !p.panel?.remark"
                    class="cell-sub"
                  >
                    空面板
                  </span>
                </div>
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

    <!-- Panel Create/Edit Dialog (Visual + JSON Dual Mode) -->
    <v-dialog v-model="panelDialog.open" max-width="780" scrollable>
      <v-card>
        <v-card-title class="text-h3 pa-4 pb-0 pl-6 d-flex align-center justify-space-between flex-wrap ga-2">
          <span>
            {{ panelDialog.isNew ? "创建指令面板" : `编辑指令面板 ${panelDialog.panelId}` }}
          </span>
          <div class="range-switch" role="group">
            <button
              type="button"
              class="range-chip"
              :class="{ active: panelDialog.mode === 'visual' }"
              @click="switchPanelDialogMode('visual')"
            >
              <v-icon icon="$visual" size="14" class="mr-1" />
              可视化编辑
            </button>
            <button
              type="button"
              class="range-chip"
              :class="{ active: panelDialog.mode === 'json' }"
              @click="switchPanelDialogMode('json')"
            >
              <v-icon icon="$codeJson" size="14" class="mr-1" />
              JSON 源码
            </button>
          </div>
        </v-card-title>
        <v-card-text class="pt-4">
          <div v-if="panelDialog.mode === 'visual'">
            <div class="editor-grid mb-3">
              <v-select
                v-if="panelDialog.isNew"
                v-model="panelDialog.form.scope"
                label="生效场景 (scope)"
                :items="scopeOptions"
                density="compact"
                variant="outlined"
                hide-details
                @update:model-value="onPanelScopeChange"
              />
              <v-select
                v-if="panelDialog.isNew"
                v-model="panelDialog.form.target_type"
                label="作用范围 (target_type)"
                :items="availableTargetTypes"
                density="compact"
                variant="outlined"
                hide-details
              />
              <v-text-field
                v-model="panelDialog.form.remark"
                label="面板备注（仅后台可见，≤255字符）"
                placeholder="例如：群聊常用功能面板"
                density="compact"
                variant="outlined"
                hide-details
              />
            </div>

            <v-textarea
              v-if="panelDialog.isNew && panelDialog.form.target_type === 'specific'"
              v-model="panelDialog.form.targetOpenidsText"
              :label="
                panelDialog.form.scope === 'c2c'
                  ? '初始生效 user_openids（每行一个，最多 20 个，可选）'
                  : '初始生效 group_openids（每行一个，最多 20 个，可选）'
              "
              rows="3"
              density="compact"
              variant="outlined"
              class="mono mb-3"
              hide-details
            />

            <div class="d-flex align-center justify-space-between mb-2">
              <span class="cell-sub">
                面板元素列表（{{ panelDialog.form.items.length }} / 20）
              </span>
              <button
                type="button"
                class="action-btn action-btn--sm"
                :disabled="panelDialog.form.items.length >= 20"
                @click="addPanelItem"
              >
                <v-icon icon="$plus" size="14" />
                <span>添加指令/链接</span>
              </button>
            </div>

            <div v-if="!panelDialog.form.items.length" class="empty-editor-box">
              暂未配置面板元素，点击右上角「添加指令/链接」开始配置。
            </div>

            <div v-else class="editor-list">
              <div
                v-for="(el, idx) in panelDialog.form.items"
                :key="`pel-${idx}`"
                class="editor-item"
              >
                <div class="editor-item__header">
                  <span class="status-pill status-pill--muted mono">#{{ idx + 1 }}</span>
                  <div class="d-flex align-center ga-2">
                    <v-switch
                      v-model="el.only_admin"
                      label="仅管理员"
                      color="primary"
                      density="compact"
                      hide-details
                      inset
                    />
                    <button
                      type="button"
                      class="icon-mini"
                      title="上移"
                      :disabled="idx === 0"
                      @click="moveListItem(panelDialog.form.items, idx, -1)"
                    >
                      <v-icon icon="$up" size="15" />
                    </button>
                    <button
                      type="button"
                      class="icon-mini"
                      title="下移"
                      :disabled="idx === panelDialog.form.items.length - 1"
                      @click="moveListItem(panelDialog.form.items, idx, 1)"
                    >
                      <v-icon icon="$down" size="15" />
                    </button>
                    <button
                      type="button"
                      class="icon-mini"
                      title="删除"
                      @click="panelDialog.form.items.splice(idx, 1)"
                    >
                      <v-icon icon="$delete" size="15" />
                    </button>
                  </div>
                </div>

                <div class="editor-grid">
                  <v-select
                    v-model="el.type"
                    label="元素类型"
                    :items="panelItemTypeOptions"
                    density="compact"
                    variant="outlined"
                    hide-details
                  />
                  <v-text-field
                    v-model="el.name"
                    :label="el.type === 'command' ? '指令文本（如 /help，≤14字）' : '展示名称（≤7汉字）'"
                    density="compact"
                    variant="outlined"
                    hide-details
                  />
                  <v-text-field
                    v-model="el.desc"
                    label="功能描述（≤30字符）"
                    placeholder="简短说明该按钮用途"
                    density="compact"
                    variant="outlined"
                    hide-details
                  />
                  <v-text-field
                    v-if="el.type === 'link'"
                    v-model="el.link"
                    label="跳转链接 (必须 https:// 开头)"
                    placeholder="https://bot.q.qq.com"
                    density="compact"
                    variant="outlined"
                    hide-details
                  />
                </div>
              </div>
            </div>
          </div>

          <div v-else>
            <div class="cell-sub mb-2">
              {{
                panelDialog.isNew
                  ? "按 POST /v2/panels 文档格式直接编辑 JSON（含 scope、target_type、panel）。"
                  : "按 PUT /v2/panels/{panel_id} 文档格式直接编辑 panel JSON。"
              }}
            </div>
            <v-textarea
              v-model="panelDialog.jsonText"
              rows="14"
              variant="outlined"
              class="mono"
              hide-details
            />
          </div>
        </v-card-text>
        <v-card-actions class="pa-4 pt-2">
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
import { computed, reactive, ref, watch } from "vue";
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

// ---- C2C Menu State ----
const loadingMenu = ref(false);
const savingMenu = ref(false);
const menuMode = ref("visual");
const menuItems = ref([]);
const menuJson = ref('{\n  "menu": {\n    "items": []\n  }\n}');
const menuStatus = ref(null);

// Official Tencent /v2/menu types: send_message, link, menu (with sub_menu_items), switch.
const menuItemTypeOptions = [
  { title: "发送消息 (send_message)", value: "send_message" },
  { title: "跳转链接 (link)", value: "link" },
  { title: "折叠子菜单 (menu)", value: "menu" },
  { title: "开关控制 (switch)", value: "switch" },
];

const subMenuTypeOptions = [
  { title: "发送消息 (send_message)", value: "send_message" },
  { title: "跳转链接 (link)", value: "link" },
];

// ---- Panels State ----
const scopeOptions = [
  { title: "群聊 (group)", value: "group" },
  { title: "单聊 (c2c)", value: "c2c" },
  { title: "频道 (channel)", value: "channel" },
  { title: "频道私信 (dm)", value: "dm" },
];
const panelItemTypeOptions = [
  { title: "指令 (command)", value: "command" },
  { title: "跳转链接 (link)", value: "link" },
];
const panelScope = ref("group");
const loadingPanels = ref(false);
const savingPanel = ref(false);
const panels = ref([]);
const panelError = ref("");

const panelDialog = reactive({
  open: false,
  isNew: true,
  mode: "visual",
  panelId: "",
  jsonText: "",
  form: {
    scope: "group",
    target_type: "all",
    remark: "",
    targetOpenidsText: "",
    items: [],
  },
});

const targetDialog = reactive({
  open: false,
  panelId: "",
  op: "add",
  openidsText: "",
});

const availableTargetTypes = computed(() => {
  if (panelDialog.form.scope === "channel" || panelDialog.form.scope === "dm") {
    return [{ title: "全部生效 (all)", value: "all" }];
  }
  return [
    { title: "全部生效 (all)", value: "all" },
    { title: "指定群/用户 (specific)", value: "specific" },
  ];
});

function moveListItem(list, idx, delta) {
  const next = idx + delta;
  if (next < 0 || next >= list.length) {
    return;
  }
  const [moved] = list.splice(idx, 1);
  list.splice(next, 0, moved);
}

function formatApiErrorDetail(res) {
  const parts = [];
  if (res.http_status != null) parts.push(`HTTP ${res.http_status}`);
  if (res.qq_code != null) parts.push(`qq_code=${res.qq_code}`);
  if (res.trace_id) parts.push(`trace=${res.trace_id}`);
  if (res.data && typeof res.data === "object") {
    const raw = JSON.stringify(res.data);
    if (raw && raw !== "{}") {
      parts.push(raw.slice(0, 260));
    }
  }
  return parts.join(" · ");
}

// ---- Menu Serialization Helpers ----

function normalizeSubMenuItem(raw) {
  const type = raw?.type === "link" ? "link" : "send_message";
  return {
    name: String(raw?.name || ""),
    type,
    send_message: String(raw?.send_message || ""),
    link: String(raw?.link || ""),
  };
}

function normalizeMenuItem(raw) {
  const allowed = new Set(["send_message", "link", "menu", "switch"]);
  const type = allowed.has(raw?.type) ? raw.type : "send_message";
  return {
    name: String(raw?.name || ""),
    type,
    send_message: String(raw?.send_message || ""),
    link: String(raw?.link || ""),
    switch: {
      switch_id: String(raw?.switch?.switch_id || raw?.switch?.id || ""),
      default: Boolean(
        raw?.switch?.default !== undefined
          ? raw.switch.default
          : raw?.switch?.status,
      ),
    },
    sub_menu_items: Array.isArray(raw?.sub_menu_items)
      ? raw.sub_menu_items.map(normalizeSubMenuItem)
      : [],
  };
}

function validateVisualMenu() {
  for (let i = 0; i < menuItems.value.length; i += 1) {
    const item = menuItems.value[i];
    const idx = i + 1;
    if (!item.name.trim()) {
      return `第 ${idx} 个菜单项缺少名称`;
    }
    if (item.type === "send_message" && !item.send_message.trim()) {
      return `第 ${idx} 个菜单项（发送消息）缺少发送内容`;
    }
    if (item.type === "link" && !item.link.trim().startsWith("https://")) {
      return `第 ${idx} 个菜单项（跳转链接）的 URL 必须以 https:// 开头`;
    }
    if (item.type === "switch" && !item.switch.switch_id.trim()) {
      return `第 ${idx} 个菜单项（开关）缺少 switch_id`;
    }
    if (item.type === "menu") {
      if (!item.sub_menu_items?.length) {
        return `第 ${idx} 个折叠子菜单至少需要 1 个子项`;
      }
      for (let j = 0; j < item.sub_menu_items.length; j += 1) {
        const sub = item.sub_menu_items[j];
        if (!sub.name.trim()) {
          return `第 ${idx} 个菜单的第 ${j + 1} 个子项缺少名称`;
        }
        if (sub.type === "send_message" && !sub.send_message.trim()) {
          return `第 ${idx} 个菜单的第 ${j + 1} 个子项缺少发送内容`;
        }
        if (sub.type === "link" && !sub.link.trim().startsWith("https://")) {
          return `第 ${idx} 个菜单的第 ${j + 1} 个子项链接必须以 https:// 开头`;
        }
      }
    }
  }
  return "";
}

function buildMenuPayloadFromVisual() {
  const items = menuItems.value.map((item) => {
    const out = { name: item.name.trim(), type: item.type };
    if (item.type === "send_message") {
      out.send_message = item.send_message.trim();
    } else if (item.type === "link") {
      out.link = item.link.trim();
    } else if (item.type === "switch") {
      out.switch = {
        switch_id: item.switch.switch_id.trim(),
        default: Boolean(item.switch.default),
      };
    } else if (item.type === "menu") {
      out.sub_menu_items = (item.sub_menu_items || []).map((sub) => {
        const subOut = { name: sub.name.trim(), type: sub.type };
        if (sub.type === "link") {
          subOut.link = sub.link.trim();
        } else {
          subOut.send_message = sub.send_message.trim();
        }
        return subOut;
      });
    }
    return out;
  });
  return { menu: { items } };
}

function hydrateMenuVisualFromPayload(payload) {
  const menuObj =
    payload?.menu && typeof payload.menu === "object" ? payload.menu : payload;
  const rawItems = Array.isArray(menuObj?.items)
    ? menuObj.items
    : Array.isArray(menuObj?.buttons)
      ? menuObj.buttons
      : [];
  menuItems.value = rawItems.map(normalizeMenuItem);
}

function addMenuItem() {
  if (menuItems.value.length >= 10) {
    return;
  }
  menuItems.value.push(
    normalizeMenuItem({ name: "", type: "send_message", send_message: "" }),
  );
}

function addSubMenuItem(parent) {
  if (!Array.isArray(parent.sub_menu_items)) {
    parent.sub_menu_items = [];
  }
  if (parent.sub_menu_items.length >= 5) {
    return;
  }
  parent.sub_menu_items.push(
    normalizeSubMenuItem({ name: "", type: "send_message", send_message: "" }),
  );
}

function onMenuTypeChange(item) {
  if (item.type === "menu" && !Array.isArray(item.sub_menu_items)) {
    item.sub_menu_items = [];
  }
  if (item.type === "switch" && (!item.switch || typeof item.switch !== "object")) {
    item.switch = { switch_id: "", default: true };
  }
}

function switchMenuMode(nextMode) {
  if (menuMode.value === nextMode) {
    return;
  }
  if (nextMode === "json") {
    menuJson.value = JSON.stringify(buildMenuPayloadFromVisual(), null, 2);
    menuMode.value = "json";
  } else {
    try {
      const parsed = JSON.parse(menuJson.value);
      hydrateMenuVisualFromPayload(parsed);
      menuMode.value = "visual";
    } catch {
      emit("toast", "当前 JSON 格式无效，请修正后再切换回可视化编辑", "error");
    }
  }
}

// ---- Panel Serialization Helpers ----

function extractPanelItems(record) {
  const panelObj =
    record?.panel && typeof record.panel === "object" ? record.panel : record;
  if (Array.isArray(panelObj?.items)) {
    return panelObj.items;
  }
  if (Array.isArray(panelObj?.elements)) {
    return panelObj.elements;
  }
  return [];
}

function normalizePanelItem(raw) {
  return {
    type: raw?.type === "link" ? "link" : "command",
    name: String(raw?.name || ""),
    desc: String(raw?.desc || ""),
    link: String(raw?.link || ""),
    only_admin: Boolean(raw?.only_admin),
  };
}

function validateVisualPanel() {
  for (let i = 0; i < panelDialog.form.items.length; i += 1) {
    const el = panelDialog.form.items[i];
    const idx = i + 1;
    if (!el.name.trim()) {
      return `第 ${idx} 个面板元素缺少名称`;
    }
    if (el.type === "link" && !el.link.trim().startsWith("https://")) {
      return `第 ${idx} 个面板元素（跳转链接）必须以 https:// 开头`;
    }
  }
  return "";
}

function buildPanelPayloadFromVisual() {
  const items = panelDialog.form.items.map((el) => {
    const out = {
      type: el.type,
      name: el.name.trim(),
      desc: el.desc.trim(),
      only_admin: Boolean(el.only_admin),
    };
    if (el.type === "link") {
      out.link = el.link.trim();
    }
    return out;
  });
  const panelObj = {
    remark: panelDialog.form.remark.trim(),
    items,
  };
  if (panelDialog.isNew) {
    const payload = {
      scope: panelDialog.form.scope,
      target_type: panelDialog.form.target_type,
      panel: panelObj,
    };
    if (panelDialog.form.target_type === "specific") {
      const ids = panelDialog.form.targetOpenidsText
        .split(/\r?\n/)
        .map((line) => line.trim())
        .filter(Boolean)
        .slice(0, 20);
      if (ids.length) {
        if (panelDialog.form.scope === "c2c") {
          payload.user_openids = ids;
        } else {
          payload.group_openids = ids;
        }
      }
    }
    return payload;
  }
  return { panel: panelObj };
}

function hydratePanelVisualFromPayload(parsed) {
  const panelObj =
    parsed?.panel && typeof parsed.panel === "object" ? parsed.panel : parsed;
  if (panelDialog.isNew) {
    if (parsed?.scope) {
      panelDialog.form.scope = parsed.scope;
    }
    if (parsed?.target_type) {
      panelDialog.form.target_type = parsed.target_type;
    }
    const rawIds = parsed?.user_openids || parsed?.group_openids || [];
    panelDialog.form.targetOpenidsText = Array.isArray(rawIds)
      ? rawIds.join("\n")
      : "";
  }
  panelDialog.form.remark = String(panelObj?.remark || "");
  const rawItems = Array.isArray(panelObj?.items)
    ? panelObj.items
    : Array.isArray(panelObj?.elements)
      ? panelObj.elements
      : [];
  panelDialog.form.items = rawItems.map(normalizePanelItem);
}

function addPanelItem() {
  if (panelDialog.form.items.length >= 20) {
    return;
  }
  panelDialog.form.items.push(
    normalizePanelItem({ type: "command", name: "", desc: "", only_admin: false }),
  );
}

function onPanelScopeChange(nextScope) {
  if (nextScope === "channel" || nextScope === "dm") {
    panelDialog.form.target_type = "all";
  }
}

function switchPanelDialogMode(nextMode) {
  if (panelDialog.mode === nextMode) {
    return;
  }
  if (nextMode === "json") {
    panelDialog.jsonText = JSON.stringify(buildPanelPayloadFromVisual(), null, 2);
    panelDialog.mode = "json";
  } else {
    try {
      const parsed = JSON.parse(panelDialog.jsonText);
      hydratePanelVisualFromPayload(parsed);
      panelDialog.mode = "visual";
    } catch {
      emit("toast", "当前 JSON 格式无效，请修正后再切换回可视化编辑", "error");
    }
  }
}

// ---- API Calls ----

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
    const raw = await apiGet("page/menu", { appid: props.appid });
    const res = raw?.result ?? raw;
    if (res?.ok) {
      const payload = res.data || {};
      hydrateMenuVisualFromPayload(payload);
      // Strip version wrapper so JSON editor is directly PUT-compatible.
      menuJson.value = JSON.stringify(
        payload.menu ? { menu: payload.menu } : payload,
        null,
        2,
      );
      menuStatus.value = {
        ok: true,
        text: `已加载当前单聊菜单（共 ${menuItems.value.length} 项）`,
      };
    } else {
      menuStatus.value = {
        ok: false,
        text: `${res?.code || "api_error"}: ${res?.message || "拉取菜单失败"}`,
        detail: formatApiErrorDetail(res || {}),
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
  if (menuMode.value === "visual") {
    const err = validateVisualMenu();
    if (err) {
      emit("toast", err, "warning");
      return;
    }
    parsed = buildMenuPayloadFromVisual();
    menuJson.value = JSON.stringify(parsed, null, 2);
  } else {
    try {
      parsed = JSON.parse(menuJson.value);
    } catch {
      emit("toast", "菜单 JSON 格式无效", "error");
      return;
    }
  }
  savingMenu.value = true;
  try {
    const raw = await apiPost("page/menu/save", {
      appid: props.appid,
      menu: parsed,
    });
    const res = raw?.result ?? raw;
    if (res?.ok) {
      menuStatus.value = { ok: true, text: "菜单已保存并提交至腾讯接口" };
      emit("toast", "单聊菜单已更新", "success");
    } else {
      menuStatus.value = {
        ok: false,
        text: `提交失败 (${res?.code || "api_error"}): ${res?.message || "请求未通过"}`,
        detail: formatApiErrorDetail(res || {}),
      };
      emit("toast", res?.message || "保存菜单失败", "warning");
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
    const raw = await apiGet("page/panels", {
      appid: props.appid,
      scope: panelScope.value,
    });
    const res = raw?.result ?? raw;
    if (res?.ok) {
      const d = res.data || {};
      // Tencent GET /v2/panels returns "records".
      panels.value = d.records || d.panels || d.items || d.list || [];
    } else {
      panels.value = [];
      const detail = formatApiErrorDetail(res || {});
      panelError.value = `${res?.code || "api_error"}: ${res?.message || "查询面板失败"}${detail ? ` (${detail})` : ""}`;
    }
  } catch (error) {
    panelError.value = error?.message || "查询指令面板失败";
  } finally {
    loadingPanels.value = false;
  }
}

function openPanelEditor(item) {
  panelDialog.mode = "visual";
  if (item) {
    panelDialog.isNew = false;
    panelDialog.panelId = item.panel_id || item.id || "";
    const payload = { panel: item.panel || item };
    hydratePanelVisualFromPayload(payload);
    panelDialog.jsonText = JSON.stringify(buildPanelPayloadFromVisual(), null, 2);
  } else {
    panelDialog.isNew = true;
    panelDialog.panelId = "";
    panelDialog.form = {
      scope: panelScope.value,
      target_type: "all",
      remark: "",
      targetOpenidsText: "",
      items: [],
    };
    panelDialog.jsonText = JSON.stringify(buildPanelPayloadFromVisual(), null, 2);
  }
  panelDialog.open = true;
}

async function savePanel() {
  let parsed;
  if (panelDialog.mode === "visual") {
    const err = validateVisualPanel();
    if (err) {
      emit("toast", err, "warning");
      return;
    }
    parsed = buildPanelPayloadFromVisual();
    panelDialog.jsonText = JSON.stringify(parsed, null, 2);
  } else {
    try {
      parsed = JSON.parse(panelDialog.jsonText);
    } catch {
      emit("toast", "面板 JSON 格式无效", "error");
      return;
    }
  }
  savingPanel.value = true;
  try {
    const raw = panelDialog.isNew
      ? await apiPost("page/panels/create", { appid: props.appid, payload: parsed })
      : await apiPost("page/panels/update", {
          appid: props.appid,
          panel_id: panelDialog.panelId,
          panel: parsed,
        });
    const res = raw?.result ?? raw;
    if (res?.ok) {
      panelDialog.open = false;
      emit("toast", panelDialog.isNew ? "指令面板已创建" : "指令面板已更新", "success");
      await loadPanels();
    } else {
      const detail = formatApiErrorDetail(res || {});
      emit(
        "toast",
        `${res?.code || "api_error"}: ${res?.message || "提交面板失败"}${detail ? ` (${detail})` : ""}`,
        "warning",
      );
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
    const raw = await apiPost("page/panels/delete", {
      appid: props.appid,
      panel_id: pid,
    });
    const res = raw?.result ?? raw;
    if (res?.ok) {
      emit("toast", `已删除面板 ${pid}`, "success");
      await loadPanels();
    } else {
      emit("toast", `${res?.code || "api_error"}: ${res?.message || "删除失败"}`, "warning");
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
    const raw = await apiPost("page/panels/target", body);
    const res = raw?.result ?? raw;
    if (res?.ok) {
      targetDialog.open = false;
      emit("toast", "已更新面板关联对象", "success");
    } else {
      emit("toast", `${res?.code || "api_error"}: ${res?.message || "更新失败"}`, "warning");
    }
  } catch (error) {
    emit("toast", error?.message || "更新失败", "error");
  } finally {
    savingPanel.value = false;
  }
}

async function initTab() {
  const shouldRefresh = !props.bot?.bot_name && Boolean(props.bot?.online);
  await loadOverview(shouldRefresh);
  if (overviewBot.online) {
    await Promise.all([loadMenu(), loadPanels()]);
  }
}

watch(
  () => [props.appid, props.refreshKey],
  () => {
    initTab();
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

.menu-preview-bar {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
  padding: 10px 12px;
  border-radius: 12px;
  background: rgba(var(--v-theme-on-surface), 0.03);
  border: 1px solid var(--qop-border);
}

.menu-preview-bar__chips {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}

.menu-preview-btn {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 4px 12px;
  border-radius: 8px;
  font-size: 12.5px;
  font-weight: 500;
  background: var(--qop-card);
  border: 1px solid var(--qop-border);
}

.empty-editor-box {
  padding: 20px;
  text-align: center;
  border-radius: 12px;
  border: 1px dashed var(--qop-border-strong);
  color: var(--qop-muted);
  font-size: 13px;
}

.editor-list {
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.editor-item {
  padding: 12px 14px;
  border-radius: 12px;
  border: 1px solid var(--qop-border);
  background: rgba(var(--v-theme-on-surface), 0.02);
}

.editor-item__header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 10px;
}

.editor-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(190px, 1fr));
  gap: 10px;
}

.submenu-box {
  padding: 10px 12px;
  border-radius: 10px;
  border: 1px solid var(--qop-border);
  background: var(--qop-card);
}

.submenu-row {
  display: grid;
  grid-template-columns: 1fr 1fr 1.2fr auto;
  gap: 8px;
  align-items: center;
  margin-bottom: 8px;
}

.submenu-row:last-child {
  margin-bottom: 0;
}

@media (max-width: 720px) {
  .submenu-row {
    grid-template-columns: 1fr;
  }
}

.icon-mini {
  border: none;
  background: transparent;
  color: var(--qop-muted);
  cursor: pointer;
  padding: 4px;
  border-radius: 6px;
}

.icon-mini:hover:not(:disabled) {
  color: var(--qop-text);
  background: var(--qop-soft);
}

.icon-mini:disabled {
  opacity: 0.35;
  cursor: not-allowed;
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
