<template>
  <div>
    <!-- Web Admin QR Session Card -->
    <section class="panel-card mb-4">
      <div class="section-toolbar mb-2">
        <div>
          <h2 class="section-title">网页登录与群成员同步</h2>
          <div class="section-subtitle">
            通过纯 HTTPS 扫码登录 qun.qq.com 同步群列表、完整群资料与群成员名单（支持群主、管理员及普通成员群）；登录失效后仍可使用已有快照匹配。
          </div>
        </div>

        <div class="toolbar-controls">
          <span
            class="status-pill"
            :class="{
              'status-pill--ok': localWebSession.logged_in,
              'status-pill--warn': localWebSession.auth_expired,
              'status-pill--muted': !localWebSession.logged_in && !localWebSession.auth_expired,
            }"
            role="status"
          >
            <span
              class="status-dot"
              :class="localWebSession.logged_in ? 'status-dot--ok' : ''"
            />
            <span v-if="localWebSession.logged_in">
              已登录 {{ localWebSession.account_nick || localWebSession.account_uin || "QQ 网页" }}
              <template v-if="localWebSession.account_uin">
                ({{ localWebSession.account_uin }})
              </template>
            </span>
            <span v-else-if="localWebSession.auth_expired">登录已失效，请重新扫码</span>
            <span v-else>未登录</span>
          </span>

          <button
            type="button"
            class="action-btn action-btn--primary"
            @click="startQrLogin"
          >
            <v-icon icon="$qr" size="16" />
            <span>{{ localWebSession.logged_in ? "重新扫码" : "扫码登录" }}</span>
          </button>

          <button
            v-if="localWebSession.logged_in"
            type="button"
            class="action-btn"
            :disabled="loadingWebGroups"
            @click="fetchWebGroups"
          >
            <v-icon icon="$refresh" size="16" :class="{ 'spin-icon': loadingWebGroups }" />
            <span>刷新群列表</span>
          </button>

          <button
            v-if="localWebSession.logged_in"
            type="button"
            class="action-btn"
            :disabled="syncingFriends"
            @click="syncWebFriends"
          >
            <v-icon icon="$sync" size="16" :class="{ 'spin-icon': syncingFriends }" />
            <span>同步好友列表</span>
          </button>

          <button
            v-if="localWebSession.logged_in"
            type="button"
            class="action-btn"
            @click="logoutWeb"
          >
            退出登录
          </button>
        </div>
      </div>

      <p v-if="localWebSession.logged_in && (sync?.running || sync?.finished_at)" class="section-subtitle mt-3" role="status">
        <template v-if="sync.running">正在同步好友与群成员 · 已同步 {{ sync.completed }} / {{ sync.total }} 个群</template>
        <template v-else>最近全量同步 {{ new Date(sync.finished_at * 1000).toLocaleString() }} · 成功 {{ sync.completed }} 个群</template>
        <span v-if="sync.skipped"> · 无管理权限，跳过 {{ sync.skipped }} 个群</span>
        <span v-if="sync.errors"> · {{ sync.errors }} 个群同步失败</span>
        <span v-if="sync.friends_failed"> · 好友同步失败</span>
        <span v-if="sync.failed"> · 同步中断，请查看日志</span>
      </p>
      <p v-if="!localWebSession.logged_in && (webGroups.length || webSnapshots.length || webFriendCount)" class="section-subtitle mt-3">
        当前使用本地缓存 · {{ webGroups.length }} 个网页群 · {{ webSnapshots.length }} 份成员快照 · {{ webFriendCount }} 位好友。重新扫码后可更新。
      </p>
      <div v-if="localWebSession.logged_in && webGroups.length" class="web-groups-bar mt-3">
        <div class="web-groups-bar__select">
          <v-autocomplete
            v-model="selectedWebGroupQqs"
            :items="webGroupSelectItems"
            label="按群号或群名选择要同步的群"
            multiple
            chips
            closable-chips
            clearable
            density="compact"
            variant="outlined"
            hide-details
          />
        </div>
        <button
          type="button"
          class="action-btn"
          :class="{ 'action-btn--primary': onlyManagedWebGroups }"
          @click="onlyManagedWebGroups = !onlyManagedWebGroups"
        >
          <span>仅我创建/管理</span>
        </button>
        <button
          type="button"
          class="action-btn action-btn--primary"
          :disabled="syncingWeb || !selectedWebGroupQqs.length"
          @click="syncSelectedWebMembers"
        >
          <v-icon icon="$sync" size="16" :class="{ 'spin-icon': syncingWeb }" />
          <span>抓取所选群成员</span>
        </button>
      </div>

      <div v-if="webSnapshots.length || webFriendCount > 0" class="snapshot-chips mt-3">
        <span class="cell-sub">已缓存快照：</span>
        <span
          v-if="webFriendCount > 0"
          class="status-pill status-pill--ok mono"
        >
          QQ好友 · {{ webFriendCount }}人
        </span>
        <span
          v-for="snap in webSnapshots"
          :key="snap.group_qq"
          class="status-pill status-pill--muted mono"
        >
          {{ snap.group_qq }} · {{ snap.member_count }}人
        </span>
      </div>
    </section>

    <!-- Official Groups List -->
    <div class="section-toolbar">
      <div>
        <h2 class="section-title">官机群配对与成员对表</h2>
        <div class="section-subtitle">
          结合 Bot 在群列表中的 QQ 号、管理员身份、群名与人数自动匹配群号，再做成员对表预览
        </div>
      </div>

      <div class="toolbar-controls">
        <button
          type="button"
          class="action-btn"
          :disabled="busy || !groups.length"
          @click="openAutoMatchGroups"
        >
          <v-icon icon="$autofix" size="16" />
          <span>自动匹配群号</span>
        </button>

        <button
          type="button"
          class="action-btn action-btn--primary"
          @click="openGroupDialog(null)"
        >
          <v-icon icon="$plus" size="16" />
          <span>登记群 OpenID</span>
        </button>
      </div>
    </div>

    <section class="panel-card">
      <div v-if="loading && !groups.length" class="loading-wrap">
        <v-progress-circular indeterminate color="primary" />
      </div>
      <div v-else class="table-wrap">
        <table class="data-table">
          <thead>
            <tr>
              <th>群 OpenID</th>
              <th>群名称</th>
              <th>配对 QQ 群号</th>
              <th>Bot 群内状态</th>
              <th>官机成员 / 观察数</th>
              <th>网页快照</th>
              <th class="text-right">操作</th>
            </tr>
          </thead>
          <tbody>
            <tr v-if="!groups.length">
              <td colspan="7" class="empty-cell">
                暂无已登记的官机群。群内 @ 机器人后会自动登记，也可点击右上角手动登记 group_openid
              </td>
            </tr>
            <tr v-for="grp in groups" :key="grp.group_openid">
              <td class="mono" :title="grp.group_openid">{{ shortId(grp.group_openid) }}</td>
              <td>
                <div>{{ grp.group_name || "—" }}</div>
                <div v-if="grp.member_count != null || grp.group_class_text" class="cell-sub">
                  <span v-if="grp.member_count != null">官方人数: {{ grp.member_count }}</span>
                  <span v-if="grp.group_class_text"> · {{ grp.group_class_text }}</span>
                </div>
                <div v-if="grp.group_finger_memo" class="cell-sub" :title="grp.group_finger_memo">
                  {{ grp.group_finger_memo.slice(0, 28) }}{{ grp.group_finger_memo.length > 28 ? "…" : "" }}
                </div>
              </td>
              <td class="mono font-weight-medium">
                <span v-if="grp.group_qq">{{ grp.group_qq }}</span>
                <span v-else class="cell-sub">未配对</span>
              </td>
              <td>
                <span
                  v-if="grp.bot_is_admin === true"
                  class="status-pill status-pill--ok"
                >
                  群管理员
                </span>
                <span
                  v-else-if="grp.bot_is_admin === false"
                  class="status-pill status-pill--muted"
                >
                  普通成员
                </span>
                <span v-else class="cell-sub">未知</span>
              </td>
              <td class="mono">
                {{ grp.official_api_count }} / {{ grp.observed_count }}
              </td>
              <td class="mono">
                <span v-if="grp.web_member_count">
                  {{ grp.web_member_count }} 人
                </span>
                <span v-else class="cell-sub">未抓取</span>
                <div v-if="localWebSession.logged_in && restrictedGroups.has(grp.group_qq)" class="cell-sub">
                  扫码账号无管理权限
                </div>
              </td>
              <td class="text-right">
                <div class="row-actions">
                  <button
                    v-if="grp.group_qq && localWebSession.logged_in && !restrictedGroups.has(grp.group_qq)"
                    type="button"
                    class="action-btn action-btn--sm"
                    :disabled="syncingWeb"
                    @click="syncSingleGroupWebMembers(grp)"
                  >
                    <v-icon icon="$sync" size="14" />
                    <span>抓网页名单</span>
                  </button>
                  <button
                    type="button"
                    class="action-btn action-btn--sm"
                    :disabled="busy"
                    @click="refreshOfficialGroup(grp)"
                  >
                    <v-icon icon="$sync" size="14" />
                    <span>拉取官机</span>
                  </button>
                  <button
                    type="button"
                    class="action-btn action-btn--sm"
                    :disabled="busy || !grp.group_qq"
                    @click="openMemberMatchPreview(grp)"
                  >
                    <v-icon icon="$autofix" size="14" />
                    <span>成员对表</span>
                  </button>
                  <button
                    type="button"
                    class="action-btn action-btn--sm"
                    @click="openGroupDialog(grp)"
                  >
                    <v-icon icon="$edit" size="14" />
                  </button>
                  <button
                    type="button"
                    class="action-btn action-btn--sm"
                    @click="deleteGroup(grp)"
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

    <!-- QR Login Dialog -->
    <v-dialog v-model="qrDialog.open" max-width="420" @update:model-value="onQrDialogToggle">
      <v-card>
        <v-card-title class="text-h3 pa-4 pb-0 pl-6">手机 QQ 扫码登录</v-card-title>
        <v-card-text class="pt-4 text-center">
          <div v-if="qrDialog.loading" class="loading-wrap">
            <v-progress-circular indeterminate color="primary" />
          </div>
          <template v-else>
            <img
              v-if="qrDialog.qrDataUrl"
              :src="qrDialog.qrDataUrl"
              alt="QQ 登录二维码"
              class="qr-image"
            />
            <div class="mt-3 font-weight-medium">{{ qrDialog.message }}</div>
            <div class="cell-sub mt-1">
              请使用与官机 Bot 在同一群内的 QQ 账号扫码确认（支持群主、管理员及普通成员群）。
            </div>
          </template>
        </v-card-text>
        <v-card-actions class="pa-4 pt-0">
          <v-btn variant="text" @click="startQrLogin">刷新二维码</v-btn>
          <v-spacer />
          <v-btn variant="tonal" @click="closeQrDialog">关闭</v-btn>
        </v-card-actions>
      </v-card>
    </v-dialog>

    <!-- Add / Edit Group Dialog -->
    <v-dialog v-model="groupDialog.open" max-width="500">
      <v-card>
        <v-card-title class="text-h3 pa-4 pb-0 pl-6">
          {{ groupDialog.isNew ? "登记官机群" : "编辑群配对" }}
        </v-card-title>
        <v-card-text class="pt-4">
          <v-text-field
            v-model="groupDialog.form.group_openid"
            label="群 OpenID"
            :disabled="!groupDialog.isNew"
            variant="outlined"
            density="comfortable"
            class="mb-3"
          />
          <v-text-field
            v-model="groupDialog.form.group_qq"
            label="对应真实 QQ 群号（纯数字，可留空）"
            variant="outlined"
            density="comfortable"
            class="mb-3"
          />
          <v-text-field
            v-model="groupDialog.form.group_name"
            label="群名称备注（可选）"
            variant="outlined"
            density="comfortable"
          />
        </v-card-text>
        <v-card-actions class="pa-4 pt-0">
          <v-spacer />
          <v-btn variant="text" @click="groupDialog.open = false">取消</v-btn>
          <v-btn variant="tonal" color="primary" :loading="busy" @click="saveGroup">
            保存
          </v-btn>
        </v-card-actions>
      </v-card>
    </v-dialog>

    <!-- Auto Group Match Dialog -->
    <v-dialog v-model="autoMatchDialog.open" max-width="780">
      <v-card>
        <v-card-title class="text-h3 pa-4 pb-0 pl-6">自动匹配群号预览</v-card-title>
        <v-card-text class="pt-4">
          <div class="d-flex align-center justify-space-between flex-wrap ga-2 mb-3">
            <div class="cell-sub">
              利用群名称、群人数、Bot 管理员状态及 Bot QQ 在网页成员列表中的存在情况进行评分匹配
            </div>
            <button
              type="button"
              class="action-btn action-btn--sm"
              :disabled="autoMatchDialog.loading"
              @click="runAutoMatchGroups(true)"
            >
              <v-icon icon="$refresh" size="14" />
              <span>刷新官机群状态后重算</span>
            </button>
          </div>

          <v-alert
            v-if="autoMatchDialog.detectedBotQqs.length && !bot?.bot_qq"
            type="info"
            variant="tonal"
            density="compact"
            rounded="lg"
            class="mb-3"
          >
            <div>根据 Bot 昵称在网页名单中发现疑似 Bot QQ 号，点击可设为当前官机的 Bot QQ：</div>
            <div class="d-flex flex-wrap ga-2 mt-2">
              <button
                v-for="cand in autoMatchDialog.detectedBotQqs"
                :key="cand.uin"
                type="button"
                class="action-btn action-btn--sm"
                @click="applyDetectedBotQq(cand.uin)"
              >
                {{ cand.uin }} ({{ cand.nick }} · 见于 {{ cand.groups.length }} 个群)
              </button>
            </div>
          </v-alert>

          <div v-if="autoMatchDialog.loading" class="loading-wrap">
            <v-progress-circular indeterminate color="primary" />
          </div>
          <div v-else-if="!autoMatchDialog.suggestions.length" class="empty-cell">
            暂未找到可自动匹配的候选群。请先刷新群列表并抓取网页成员快照，或先刷新官机群信息。
          </div>
          <div v-else class="table-wrap">
            <table class="data-table">
              <thead>
                <tr>
                  <th style="width: 36px">选</th>
                  <th>官机群</th>
                  <th>推荐 QQ 群号</th>
                  <th>置信度 / 依据</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="item in autoMatchDialog.suggestions" :key="item.group_openid">
                  <td>
                    <input
                      v-model="item.selected"
                      type="checkbox"
                    />
                  </td>
                  <td>
                    <div>{{ item.official_group_name || "—" }}</div>
                    <div class="mono cell-sub">{{ shortId(item.group_openid) }}</div>
                  </td>
                  <td>
                    <div class="mono font-weight-medium">{{ item.suggested_group_qq }}</div>
                    <div class="cell-sub">{{ item.web_group_name || "—" }}</div>
                  </td>
                  <td>
                    <div class="d-flex flex-wrap align-center ga-1 mb-1">
                      <span
                        class="status-pill"
                        :class="
                          item.confidence === 'verified' || item.confidence === 'high'
                            ? 'status-pill--ok'
                            : item.confidence === 'conflict'
                              ? 'status-pill--err'
                              : 'status-pill--warn'
                        "
                      >
                        {{ groupConfidenceLabel(item.confidence) }} ({{ item.score }})
                      </span>
                      <span
                        v-for="chk in item.checks || []"
                        :key="chk.key"
                        class="status-pill"
                        :class="
                          chk.status === 'pass'
                            ? 'status-pill--ok'
                            : chk.status === 'fail'
                              ? 'status-pill--err'
                              : 'status-pill--warn'
                        "
                      >
                        {{ chk.label }}{{ chk.detail ? `: ${chk.detail}` : "" }}
                      </span>
                    </div>
                    <div v-if="!item.checks?.length" class="cell-sub">
                      {{ item.reasons.join(" · ") }}
                    </div>
                  </td>
                </tr>
              </tbody>
            </table>
          </div>
        </v-card-text>
        <v-card-actions class="pa-4 pt-0">
          <v-spacer />
          <v-btn variant="text" @click="autoMatchDialog.open = false">取消</v-btn>
          <v-btn
            variant="tonal"
            color="primary"
            :disabled="!selectedGroupPairingsCount"
            :loading="busy"
            @click="applyGroupAutoMatch"
          >
            应用所选配对 ({{ selectedGroupPairingsCount }})
          </v-btn>
        </v-card-actions>
      </v-card>
    </v-dialog>

    <!-- Member Cross-Match Preview Dialog -->
    <v-dialog v-model="memberMatchDialog.open" max-width="880">
      <v-card>
        <v-card-title class="text-h3 pa-4 pb-0 pl-6">
          成员对表预览（群 {{ memberMatchDialog.groupQq }}）
        </v-card-title>
        <v-card-text class="pt-4">
          <div v-if="memberMatchDialog.loading" class="loading-wrap">
            <v-progress-circular indeterminate color="primary" />
          </div>
          <template v-else>
            <div class="d-flex align-center justify-space-between flex-wrap ga-2 mb-3">
              <div class="d-flex flex-wrap ga-2">
                <span class="status-pill status-pill--muted">
                  官机侧 {{ memberMatchDialog.summary.observed_total }} 人
                </span>
                <span class="status-pill status-pill--muted">
                  网页快照 {{ memberMatchDialog.summary.web_total }} 人
                </span>
                <span class="status-pill status-pill--ok">
                  可导入 {{ memberMatchDialog.summary.matched }} 人
                </span>
                <span class="status-pill status-pill--warn">
                  冲突 {{ memberMatchDialog.summary.conflicts }} 人
                </span>
                <span class="status-pill status-pill--muted">
                  已有确认 {{ memberMatchDialog.summary.already_confirmed }} 人
                </span>
                <span
                  v-if="memberMatchDialog.avatarStats"
                  class="status-pill status-pill--ok"
                >
                  头像命中 {{ memberMatchDialog.avatarStats.avatar_matches }} 对
                </span>
              </div>
              <div class="d-flex ga-2">
                <button
                  type="button"
                  class="action-btn action-btn--sm"
                  :disabled="memberMatchDialog.loading"
                  @click="reloadMemberMatchPreview(false, true)"
                >
                  <v-icon icon="$autofix" size="14" />
                  <span>刷新头像重算</span>
                </button>
                <button
                  type="button"
                  class="action-btn action-btn--sm"
                  :disabled="memberMatchDialog.loading"
                  @click="reloadMemberMatchPreview(true, false)"
                >
                  <v-icon icon="$sync" size="14" />
                  <span>补全 /v2/users/info</span>
                </button>
              </div>
            </div>

            <div v-if="memberMatchDialog.matches.length" class="table-wrap mb-4">
              <table class="data-table">
                <thead>
                  <tr>
                    <th style="width: 36px">选</th>
                    <th>头像对照</th>
                    <th>OpenID</th>
                    <th>匹配 QQ</th>
                    <th>昵称 / 群名片</th>
                    <th>规则 / 置信度</th>
                    <th>落库状态</th>
                  </tr>
                </thead>
                <tbody>
                  <tr v-for="m in memberMatchDialog.matches" :key="m.openid">
                    <td><input v-model="m.selected" type="checkbox" /></td>
                    <td>
                      <div
                        class="avatar-compare-pill"
                        :class="{ 'avatar-compare-pill--matched': m.avatar_matched }"
                      >
                        <div class="tagged-avatar" title="官机 OpenID 头像">
                          <img
                            :src="m.official_avatar || officialAvatarUrl(m.openid)"
                            alt=""
                            class="mini-avatar"
                          />
                          <span class="tagged-avatar__tag tagged-avatar__tag--oid">官</span>
                        </div>
                        <v-icon
                          :icon="m.avatar_matched ? '$check' : '$swap'"
                          size="14"
                          :class="m.avatar_matched ? 'compare-ok' : 'compare-muted'"
                        />
                        <div class="tagged-avatar" title="真实 QQ 头像">
                          <img
                            :src="`https://q1.qlogo.cn/g?b=qq&nk=${m.qq}&s=100`"
                            alt=""
                            class="mini-avatar"
                          />
                          <span class="tagged-avatar__tag tagged-avatar__tag--qq">Q</span>
                        </div>
                      </div>
                    </td>
                    <td class="mono" :title="m.openid">{{ shortId(m.openid) }}</td>
                    <td class="mono font-weight-medium">{{ m.qq }}</td>
                    <td>
                      <div>{{ m.nickname || "—" }}</div>
                      <div v-if="m.group_card" class="cell-sub">{{ m.group_card }}</div>
                    </td>
                    <td>
                      <div class="d-flex flex-wrap align-center ga-1 mb-1">
                        <span
                          class="status-pill"
                          :class="
                            m.verification_level === 'strong' || m.verification_level === 'high'
                              ? 'status-pill--ok'
                              : m.verification_level === 'weak'
                                ? 'status-pill--err'
                                : 'status-pill--warn'
                          "
                        >
                          {{ verificationLevelLabel(m.verification_level) }} {{ Math.round(m.confidence * 100) }}%
                        </span>
                        <span
                          v-for="(ev, idx) in m.evidence || []"
                          :key="`${ev.signal}-${idx}`"
                          class="status-pill"
                          :class="
                            ev.status === 'pass'
                              ? 'status-pill--ok'
                              : ev.status === 'fail'
                                ? 'status-pill--err'
                                : 'status-pill--muted'
                          "
                          :title="ev.detail"
                        >
                          {{ ev.label }}
                        </span>
                      </div>
                      <div class="cell-sub">{{ m.rule }}</div>
                    </td>
                    <td>
                      <select v-model="m.target_status" class="mini-select">
                        <option value="candidate">待确认候选</option>
                        <option value="confirmed">直接确认</option>
                      </select>
                    </td>
                  </tr>
                </tbody>
              </table>
            </div>
            <div v-else class="empty-cell">
              没有新增的可匹配成员（请确认已拉取官机成员或网页快照，且未全部确认）。
            </div>

            <div v-if="memberMatchDialog.conflicts.length" class="mt-3">
              <div class="font-weight-medium mb-2">需人工核对的冲突项</div>
              <div
                v-for="c in memberMatchDialog.conflicts"
                :key="c.openid"
                class="conflict-item"
              >
                <div class="d-flex align-center flex-wrap ga-2">
                  <img
                    :src="officialAvatarUrl(c.openid)"
                    title="官机 OpenID 头像"
                    alt=""
                    class="mini-avatar"
                  />
                  <span class="mono">{{ shortId(c.openid) }}</span>
                  <span>({{ c.username || c.member_nickname || "无昵称" }})：</span>
                  <span>{{ c.reason }}</span>
                </div>
                <div v-if="c.candidates?.length" class="d-flex flex-wrap ga-2 mt-2">
                  <span
                    v-for="cand in c.candidates"
                    :key="cand.qq"
                    class="status-pill status-pill--muted"
                  >
                    <img
                      :src="`https://q1.qlogo.cn/g?b=qq&nk=${cand.qq}&s=100`"
                      alt=""
                      class="mini-avatar"
                    />
                    <span class="mono">{{ cand.qq }}</span>
                    <span>{{ cand.nick || cand.card || "" }}</span>
                  </span>
                </div>
              </div>
            </div>
          </template>
        </v-card-text>
        <v-card-actions class="pa-4 pt-0">
          <v-spacer />
          <v-btn variant="text" @click="memberMatchDialog.open = false">取消</v-btn>
          <v-btn
            variant="tonal"
            color="primary"
            :disabled="!selectedMemberMatchesCount"
            :loading="busy"
            @click="applyMemberMatches"
          >
            写入选中映射 ({{ selectedMemberMatchesCount }})
          </v-btn>
        </v-card-actions>
      </v-card>
    </v-dialog>
  </div>
</template>

<script setup>
import { computed, onBeforeUnmount, onMounted, reactive, ref, watch } from "vue";
import { apiGet, apiPost } from "../api";

const props = defineProps({
  appid: { type: String, required: true },
  bot: { type: Object, default: null },
  refreshKey: { type: Number, default: 0 },
});
const emit = defineEmits(["toast", "state-changed"]);

const loading = ref(false);
const busy = ref(false);
const loadingWebGroups = ref(false);
const syncingWeb = ref(false);
const syncingFriends = ref(false);
const groups = ref([]);
const webSnapshots = ref([]);
const webFriendCount = ref(0);
const webGroups = ref([]);
const selectedWebGroupQqs = ref([]);
const onlyManagedWebGroups = ref(false);
const localWebSession = reactive({
  logged_in: false,
  auth_expired: false,
  account_uin: "",
  account_nick: "",
});
let webSessionTimer;
let webSessionRequest = 0;
let checkingWebSession = false;
let promptForLogin = true;

const sync = computed(() => localWebSession.sync);
const restrictedGroups = computed(() => new Set(
  webGroups.value
    .filter((g) => g.can_sync_members === false)
    .map((g) => g.group_qq),
));
watch(restrictedGroups, (blocked) => {
  selectedWebGroupQqs.value = selectedWebGroupQqs.value.filter((gc) => !blocked.has(gc));
});
const webGroupSelectItems = computed(() =>
  webGroups.value
    .filter(
      (g) =>
        !onlyManagedWebGroups.value ||
        g.relation === "create" ||
        g.relation === "manage",
    )
    .map((g) => {
      const disabled = restrictedGroups.value.has(g.group_qq);
      const role = disabled
        ? "无权同步"
        : g.relation === "create"
          ? "群主"
          : g.relation === "manage"
            ? "管理员"
            : "成员";
      return {
        title: `${g.group_name || "未命名群"} (${g.group_qq}) · ${role}`,
        value: g.group_qq,
        props: { disabled },
      };
    }),
);

const qrDialog = reactive({
  open: false,
  loading: false,
  qrDataUrl: "",
  message: "",
});
let qrPollTimer = null;
let qrAttempt = 0;

const groupDialog = reactive({
  open: false,
  isNew: true,
  form: { group_openid: "", group_qq: "", group_name: "" },
});

const autoMatchDialog = reactive({
  open: false,
  loading: false,
  suggestions: [],
  detectedBotQqs: [],
});

const memberMatchDialog = reactive({
  open: false,
  loading: false,
  groupOpenid: "",
  groupQq: "",
  matches: [],
  conflicts: [],
  avatarStats: null,
  summary: {
    observed_total: 0,
    web_total: 0,
    matched: 0,
    conflicts: 0,
    already_confirmed: 0,
  },
});

function officialAvatarUrl(openid) {
  return `https://q.qlogo.cn/qqapp/${props.appid}/${openid}/100`;
}

function groupConfidenceLabel(level) {
  const map = {
    verified: "多重强验证",
    high: "高置信",
    medium: "中置信",
    conflict: "冲突待核对",
  };
  return map[level] || level || "未知";
}

function verificationLevelLabel(level) {
  const map = {
    strong: "强验证",
    high: "高置信",
    medium: "中置信",
    weak: "需核对",
  };
  return map[level] || "候选";
}

const selectedGroupPairingsCount = computed(
  () => autoMatchDialog.suggestions.filter((s) => s.selected).length,
);

const selectedMemberMatchesCount = computed(
  () => memberMatchDialog.matches.filter((m) => m.selected).length,
);

function shortId(value) {
  const s = String(value || "");
  return s.length > 16 ? `${s.slice(0, 10)}…${s.slice(-6)}` : s;
}

function stopQrPoll() {
  if (qrPollTimer) {
    clearTimeout(qrPollTimer);
    qrPollTimer = null;
  }
}

function closeQrDialog() {
  qrAttempt += 1;
  stopQrPoll();
  qrDialog.open = false;
}

function onQrDialogToggle(open) {
  if (!open) {
    closeQrDialog();
  }
}

function applyWebSession(session) {
  if (typeof session?.logged_in !== "boolean") return;
  Object.assign(localWebSession, session);
  if (!session.logged_in) {
    if (!session.cached_group_count) webGroups.value = [];
    selectedWebGroupQqs.value = [];
  }
  if (promptForLogin) {
    promptForLogin = false;
    if (!session.logged_in) void startQrLogin();
  }
}

async function refreshWebSession(verify = false) {
  const request = ++webSessionRequest;
  try {
    const res = verify
      ? await apiGet("page/web/session", { verify: "1" }).catch(() => apiGet("page/web/session"))
      : await apiGet("page/web/session");
    if (request === webSessionRequest) {
      const previous = localWebSession.sync;
      applyWebSession(res.web_session);
      if (res.web_session?.logged_in && (res.web_session.cached_group_count !== webGroups.value.length ||
        res.web_session.sync?.finished_at !== previous?.finished_at)) await load();
    }
  } catch {
    // Retry the status read on the next poll or action.
  }
}

async function pollWebSession() {
  if (document.hidden || checkingWebSession) return;
  checkingWebSession = true;
  await refreshWebSession(true);
  checkingWebSession = false;
}

async function load() {
  loading.value = true;
  try {
    const res = await apiGet("page/groups", { appid: props.appid });
    groups.value = res.groups || [];
    webSnapshots.value = res.web_snapshots || [];
    webFriendCount.value = res.web_friend_count || 0;
    webGroups.value = res.web_groups || [];
  } catch (error) {
    emit("toast", error?.message || "加载群列表失败", "error");
  } finally {
    loading.value = false;
  }
}

async function startQrLogin() {
  promptForLogin = false;
  stopQrPoll();
  const attempt = ++qrAttempt;
  qrDialog.open = true;
  qrDialog.loading = true;
  qrDialog.qrDataUrl = "";
  qrDialog.message = "正在向腾讯申请二维码…";
  try {
    const res = await apiPost("page/web/qr/create", {});
    if (attempt !== qrAttempt) return;
    qrDialog.qrDataUrl = res.qr_data_url;
    qrDialog.message = res.message || "请使用手机 QQ 扫描二维码";
    qrDialog.loading = false;
    scheduleQrPoll(attempt, res.session_id);
  } catch (error) {
    if (attempt !== qrAttempt) return;
    qrDialog.loading = false;
    qrDialog.message = error?.message || "生成二维码失败";
  }
}

function scheduleQrPoll(attempt, sessionId) {
  qrPollTimer = setTimeout(() => pollQrOnce(attempt, sessionId), 2000);
}

async function pollQrOnce(attempt, sessionId) {
  if (attempt !== qrAttempt) return;
  try {
    const res = await apiGet("page/web/qr/poll", {
      session_id: sessionId,
    });
    if (attempt !== qrAttempt) return;
    qrDialog.message = res.message || "";
    if (res.status === "success") {
      closeQrDialog();
      webSessionRequest += 1;
      localWebSession.sync = {};
      applyWebSession(res.session);
      emit("toast", "网页扫码登录成功", "success");
      if (res.auto_sync) await refreshWebSession();
      else await fetchWebGroups();
    } else if (res.status === "waiting" || res.status === "scanned") {
      scheduleQrPoll(attempt, sessionId);
    }
  } catch (error) {
    if (attempt !== qrAttempt) return;
    qrDialog.message = error?.message || "轮询状态失败";
  }
}

async function logoutWeb() {
  try {
    const res = await apiPost("page/web/logout", {});
    webSessionRequest += 1;
    applyWebSession(res.web_session);
    emit("toast", "已清除网页登录态", "success");
  } catch (error) {
    emit("toast", error?.message || "退出失败", "error");
  }
}

async function fetchWebGroups() {
  loadingWebGroups.value = true;
  try {
    const res = await apiGet("page/web/groups", { refresh: "1" });
    webGroups.value = res.web_session?.logged_in ? res.groups || [] : [];
    const pairedTip = res.auto_paired ? `，自动配对 ${res.auto_paired} 个群` : "";
    const matchedTip = res.auto_matched ? `，自动匹配 ${res.auto_matched} 位成员` : "";
    emit(
      "toast",
      `已拉取 ${webGroups.value.length} 个网页群${pairedTip}${matchedTip}`,
      "success",
    );
    if (res.auto_paired || res.auto_matched) {
      await load();
    }
  } catch (error) {
    emit("toast", error?.message || "拉取网页群列表失败", "error");
  } finally {
    await refreshWebSession();
    loadingWebGroups.value = false;
  }
}

async function syncWebFriends() {
  syncingFriends.value = true;
  try {
    const res = await apiPost("page/web/sync-friends", {});
    emit("toast", `已缓存 ${res.saved || 0} 位 QQ 好友（可用于私聊头像比对）`, "success");
    await load();
  } catch (error) {
    emit("toast", error?.message || "同步网页好友失败", "error");
  } finally {
    await refreshWebSession();
    syncingFriends.value = false;
  }
}

async function syncWebGroupList(groupQqs) {
  syncingWeb.value = true;
  try {
    const res = await apiPost("page/web/sync-members", {
      appid: props.appid,
      group_qqs: groupQqs,
      auto_match: true,
    });
    const results = res.results || [];
    const okList = results.filter((r) => r.ok);
    const skipped = results.filter((r) => r.skipped).length;
    const failures = results.filter((r) => !r.ok && !r.skipped);
    const totalSaved = okList.reduce((acc, r) => acc + (r.saved || 0), 0);
    const profileCount = okList.filter((r) => r.web_profile_source).length;
    const profileTip = profileCount ? `，网页群资料 ${profileCount} 个` : "";
    const matchedTip = res.auto_matched
      ? `，自动匹配 ${res.auto_matched} 条候选映射`
      : "";
    const notes = [];
    if (okList.length) notes.push(`已同步 ${okList.length} 个群，共缓存 ${totalSaved} 名成员${profileTip}${matchedTip}`);
    if (skipped) notes.push(`无管理权限，跳过 ${skipped} 个群`);
    if (failures.length) notes.push(`${failures.length} 个群同步失败，${failures[0].error}`);
    emit("toast", notes.join(" · "), failures.length ? "error" : skipped ? "warning" : "success");
    await load();
  } catch (error) {
    emit("toast", error?.message || "同步网页成员失败", "error");
  } finally {
    await refreshWebSession();
    syncingWeb.value = false;
  }
}

async function syncSelectedWebMembers() {
  await syncWebGroupList(selectedWebGroupQqs.value);
}

async function syncSingleGroupWebMembers(grp) {
  if (!grp.group_qq) {
    return;
  }
  await syncWebGroupList([grp.group_qq]);
}

function openGroupDialog(grp) {
  if (grp) {
    groupDialog.isNew = false;
    groupDialog.form = {
      group_openid: grp.group_openid,
      group_qq: grp.group_qq || "",
      group_name: grp.group_name || "",
    };
  } else {
    groupDialog.isNew = true;
    groupDialog.form = { group_openid: "", group_qq: "", group_name: "" };
  }
  groupDialog.open = true;
}

async function saveGroup() {
  busy.value = true;
  try {
    await apiPost("page/groups/upsert", {
      appid: props.appid,
      ...groupDialog.form,
    });
    groupDialog.open = false;
    emit("toast", "群配对已保存", "success");
    await load();
  } catch (error) {
    emit("toast", error?.message || "保存失败", "error");
  } finally {
    busy.value = false;
  }
}

async function deleteGroup(grp) {
  busy.value = true;
  try {
    await apiPost("page/groups/delete", {
      appid: props.appid,
      group_openid: grp.group_openid,
    });
    emit("toast", "已删除群记录", "success");
    await load();
  } catch (error) {
    emit("toast", error?.message || "删除失败", "error");
  } finally {
    busy.value = false;
  }
}

async function refreshOfficialGroup(grp) {
  busy.value = true;
  try {
    const res = await apiPost("page/groups/refresh-official", {
      appid: props.appid,
      group_openid: grp.group_openid,
      fetch_members: false,
    });
    const g = res.group || {};
    const parts = [];
    if (g.group_name) parts.push(g.group_name);
    if (g.member_count != null) parts.push(`${g.member_count}人`);
    if (g.group_class_text) parts.push(g.group_class_text);
    if (g.bot_is_admin === true) parts.push("Bot为管理员");
    emit(
      "toast",
      parts.length ? `已同步官机群信息：${parts.join(" · ")}` : "已同步官机群信息",
      "success",
    );
    await load();
  } catch (error) {
    emit("toast", error?.message || "拉取官机数据失败", "error");
  } finally {
    busy.value = false;
  }
}

async function openAutoMatchGroups() {
  autoMatchDialog.open = true;
  await runAutoMatchGroups(false);
}

async function runAutoMatchGroups(refreshOfficial) {
  autoMatchDialog.loading = true;
  try {
    const res = await apiPost("page/groups/auto-match", {
      appid: props.appid,
      refresh_official: refreshOfficial,
    });
    autoMatchDialog.detectedBotQqs = res.detected_bot_qqs || [];
    autoMatchDialog.suggestions = (res.suggestions || []).map((item) => ({
      ...item,
      selected:
        (item.confidence === "verified" || item.confidence === "high") &&
        !item.already_paired,
    }));
  } catch (error) {
    emit("toast", error?.message || "自动匹配失败", "error");
  } finally {
    autoMatchDialog.loading = false;
  }
}

async function applyDetectedBotQq(uin) {
  try {
    await apiPost("page/bot/update", { appid: props.appid, bot_qq: uin });
    emit("toast", `已将 Bot QQ 设为 ${uin}，正在重算匹配…`, "success");
    emit("state-changed");
    await runAutoMatchGroups(false);
  } catch (error) {
    emit("toast", error?.message || "更新 Bot QQ 失败", "error");
  }
}

async function applyGroupAutoMatch() {
  const pairings = autoMatchDialog.suggestions
    .filter((item) => item.selected)
    .map((item) => ({
      group_openid: item.group_openid,
      group_qq: item.suggested_group_qq,
      group_name: item.official_group_name || item.web_group_name || "",
    }));
  busy.value = true;
  try {
    const res = await apiPost("page/groups/apply-match", {
      appid: props.appid,
      pairings,
    });
    autoMatchDialog.open = false;
    const matchTip = res.auto_matched ? `，自动匹配 ${res.auto_matched} 位成员` : "";
    emit("toast", `已应用 ${res.applied} 条群配对${matchTip}`, "success");
    await load();
  } catch (error) {
    emit("toast", error?.message || "应用配对失败", "error");
  } finally {
    busy.value = false;
  }
}

async function openMemberMatchPreview(grp) {
  memberMatchDialog.open = true;
  memberMatchDialog.groupOpenid = grp.group_openid;
  memberMatchDialog.groupQq = grp.group_qq;
  await reloadMemberMatchPreview(false, false);
}

async function reloadMemberMatchPreview(enrichUserInfo, forceRefreshAvatars = false) {
  memberMatchDialog.loading = true;
  try {
    const res = await apiPost("page/groups/member-match-preview", {
      appid: props.appid,
      group_openid: memberMatchDialog.groupOpenid,
      group_qq: memberMatchDialog.groupQq,
      enrich_user_info: enrichUserInfo,
      use_avatar: true,
      force_refresh_avatars: forceRefreshAvatars,
    });
    memberMatchDialog.matches = (res.matches || []).map((item) => ({
      ...item,
      selected: true,
      target_status: item.suggested_status || "candidate",
    }));
    memberMatchDialog.conflicts = res.conflicts || [];
    memberMatchDialog.avatarStats = res.avatar_stats || null;
    Object.assign(memberMatchDialog.summary, res.summary || {});
    if (enrichUserInfo && res.enrich_summary) {
      emit(
        "toast",
        `已补全 ${res.enrich_summary.enriched} 人资料（无好友关系 ${res.enrich_summary.no_friend}）并重新匹配`,
        "success",
      );
    } else if (forceRefreshAvatars && res.avatar_stats) {
      emit(
        "toast",
        `头像刷新完成：已比对 ${res.avatar_stats.observed_avatars} 位官机成员与 ${res.avatar_stats.web_avatars} 位群成员，命中 ${res.avatar_stats.avatar_matches} 对`,
        "success",
      );
    }
  } catch (error) {
    emit("toast", error?.message || "生成对表预览失败", "error");
  } finally {
    memberMatchDialog.loading = false;
  }
}

async function applyMemberMatches() {
  const chosen = memberMatchDialog.matches
    .filter((item) => item.selected)
    .map((item) => ({
      openid: item.openid,
      qq: item.qq,
      status: item.target_status,
      source: item.source,
      confidence: item.confidence,
      nickname: item.nickname,
      group_card: item.group_card,
    }));
  busy.value = true;
  try {
    const res = await apiPost("page/groups/member-match-apply", {
      appid: props.appid,
      items: chosen,
    });
    memberMatchDialog.open = false;
    emit(
      "toast",
      `写入完成：新增/更新 ${res.written} 条，跳过 ${res.skipped} 条`,
      "success",
    );
  } catch (error) {
    emit("toast", error?.message || "写入失败", "error");
  } finally {
    busy.value = false;
  }
}

onMounted(() => {
  pollWebSession();
  webSessionTimer = setInterval(pollWebSession, 15_000);
  document.addEventListener("visibilitychange", pollWebSession);
});
onBeforeUnmount(() => {
  closeQrDialog();
  webSessionRequest += 1;
  clearInterval(webSessionTimer);
  document.removeEventListener("visibilitychange", pollWebSession);
});
watch(() => [props.appid, props.refreshKey], load, { immediate: true });
</script>

<style scoped>
.web-groups-bar {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
}

.web-groups-bar__select {
  flex: 1;
  min-width: 280px;
}

.snapshot-chips {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 6px;
}

.qr-image {
  width: 200px;
  height: 200px;
  border-radius: 12px;
  border: 1px solid var(--qop-border);
  background: #ffffff;
  padding: 6px;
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

.mini-select {
  border: 1px solid var(--qop-border);
  border-radius: 8px;
  padding: 4px 8px;
  background: transparent;
  color: var(--qop-text);
  font-size: 12px;
}

.mini-select option {
  background: rgb(var(--v-theme-surface));
  color: rgb(var(--v-theme-on-surface));
}

.conflict-item {
  font-size: 12.5px;
  padding: 6px 10px;
  border-radius: 8px;
  background: var(--qop-warning-soft);
  margin-bottom: 6px;
}

.avatar-compare-pill {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 4px 8px;
  border-radius: 999px;
  border: 1px solid var(--qop-border);
  background: rgba(var(--v-theme-on-surface), 0.03);
}

.avatar-compare-pill--matched {
  border-color: rgba(0, 200, 83, 0.35);
  background: var(--qop-success-soft);
}

.tagged-avatar {
  position: relative;
  display: inline-flex;
}

.tagged-avatar__tag {
  position: absolute;
  right: -3px;
  bottom: -2px;
  font-size: 9px;
  font-weight: 700;
  line-height: 1;
  padding: 2px 3px;
  border-radius: 4px;
  color: #ffffff;
}

.tagged-avatar__tag--oid {
  background: rgb(var(--v-theme-primary));
}

.tagged-avatar__tag--qq {
  background: rgb(var(--v-theme-success));
}

.compare-ok {
  color: rgb(var(--v-theme-success));
}

.compare-muted {
  color: var(--qop-muted);
}

.mini-avatar {
  width: 28px;
  height: 28px;
  border-radius: 50%;
  object-fit: cover;
  border: 1px solid var(--qop-border);
}
</style>
