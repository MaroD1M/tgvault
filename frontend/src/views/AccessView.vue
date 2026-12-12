<script setup lang="ts">
import { computed, onMounted, reactive, ref } from "vue";
import { api } from "../lib/api";
import { useI18n } from "../lib/i18n";

const { t } = useI18n();
const mode = ref("personal");
const pending = ref<any[]>([]);
const rules = ref<any[]>([]);
const audit = ref<any[]>([]);
const notice = ref("");
const form = reactive({ kind: "user", tg_id: "", action: "allow" });
const adminId = ref("");
const ratePerMin = ref<number | string>(30);
const notifyOnIngest = ref(false);
const ruleFilter = reactive({ q: "", action: "all", scope: "all" });
const selectedRules = ref<number[]>([]);
const filteredRules = computed(() => {
  const q = ruleFilter.q.trim().toLowerCase();
  return rules.value.filter((r) => {
    if (ruleFilter.action !== "all" && r.action !== ruleFilter.action) return false;
    if (ruleFilter.scope !== "all" && r.scope !== ruleFilter.scope) return false;
    if (!q) return true;
    return [r.kind, r.tg_id, r.username, r.title, r.action, r.scope]
      .filter((v) => v != null)
      .some((v) => String(v).toLowerCase().includes(q));
  });
});

function asBool(value: unknown): boolean {
  return value === true || value === 1 || value === "1" || value === "true";
}

async function load() {
  selectedRules.value = [];
  mode.value = (await api.getMode()).mode;
  pending.value = (await api.getPending()).items;
  rules.value = (await api.getRules()).items;
  audit.value = (await api.getAudit()).items;
  const settings = await api.getSettings();
  const ids = Array.isArray(settings.admin_tg_ids)
    ? settings.admin_tg_ids
    : settings.admin_tg_id
      ? [settings.admin_tg_id]
      : [];
  adminId.value = ids.join(", ");
  ratePerMin.value = settings.ingest_rate_per_min || 30;
  notifyOnIngest.value = asBool(settings.notify_admin_on_ingest);
}

async function saveAdmin() {
  notice.value = "";
  try {
    await api.putSettings({ admin_tg_id: adminId.value.trim() });
    notice.value = t("common.save");
  } catch (e: any) {
    notice.value = e?.message;
  }
}

async function saveRate() {
  notice.value = "";
  try {
    await api.putSettings({ ingest_rate_per_min: ratePerMin.value });
    notice.value = t("common.save");
  } catch (e: any) {
    notice.value = e?.message;
  }
}

async function saveNotify() {
  notice.value = "";
  try {
    await api.putSettings({ notify_admin_on_ingest: notifyOnIngest.value });
    notice.value = t("access.notifySaved");
  } catch (e: any) {
    notice.value = e?.message;
  }
}

async function setMode(m: string) {
  mode.value = (await api.setMode(m)).mode;
  notice.value = t("access.modeSet", { mode: mode.value });
}

async function approve(id: number) {
  await api.approve(id);
  await load();
}

async function deny(id: number) {
  await api.deny(id);
  await load();
}

async function addRule() {
  notice.value = "";
  try {
    await api.addRule({
      kind: form.kind,
      tg_id: form.tg_id ? Number(form.tg_id) : null,
      action: form.action,
    });
    form.tg_id = "";
    await load();
  } catch (e: any) {
    notice.value = e?.message;
  }
}

async function delRule(id: number) {
  await api.delRule(id);
  selectedRules.value = selectedRules.value.filter((v) => v !== id);
  await load();
}

function toggleRule(id: number) {
  selectedRules.value = selectedRules.value.includes(id)
    ? selectedRules.value.filter((v) => v !== id)
    : [...selectedRules.value, id];
}

function toggleAllRules() {
  const ids = filteredRules.value.map((r) => r.id);
  const allSelected = ids.length > 0 && ids.every((id) => selectedRules.value.includes(id));
  selectedRules.value = allSelected ? [] : ids;
}

async function bulkDeleteRules() {
  if (!selectedRules.value.length) return;
  if (!window.confirm(t("access.bulkDeleteConfirm", { count: selectedRules.value.length }))) {
    return;
  }
  try {
    await Promise.all(selectedRules.value.map((id) => api.delRule(id)));
    selectedRules.value = [];
    await load();
  } catch (e: any) {
    notice.value = e?.message || t("common.failed");
  }
}

onMounted(load);
</script>

<template>
  <div class="h-full overflow-y-auto px-6 py-6">
    <h2 class="mb-4 text-lg font-semibold">{{ t("access.title") }}</h2>
    <p v-if="notice" class="mb-4 rounded-lg bg-panel2 px-3 py-2 text-sm">{{ notice }}</p>

    <section class="card mb-4 max-w-3xl">
      <h3 class="mb-2 text-sm font-semibold">{{ t("access.modeTitle") }}</h3>
      <div class="flex flex-wrap gap-2">
        <button
          v-for="m in ['personal', 'allowlist', 'open']"
          :key="m"
          class="btn"
          :class="mode === m ? 'bg-accent text-white' : 'bg-panel2 text-slate-200'"
          @click="setMode(m)"
        >
          {{ m }}
        </button>
      </div>
    </section>

    <section class="card mb-4 max-w-3xl space-y-2">
      <h3 class="text-sm font-semibold">{{ t("access.adminTitle") }}</h3>
      <p class="text-xs text-muted">{{ t("access.adminHint") }}</p>
      <div class="flex flex-wrap items-end gap-2">
        <div>
          <label class="label">{{ t("access.adminId") }}</label>
          <input v-model="adminId" class="input w-48" placeholder="123456789" />
        </div>
        <button class="btn-primary" @click="saveAdmin">{{ t("access.saveAdmin") }}</button>
      </div>
    </section>

    <section class="card mb-4 max-w-3xl space-y-2">
      <h3 class="text-sm font-semibold">{{ t("access.rateTitle") }}</h3>
      <p class="text-xs text-muted">{{ t("access.rateHint") }}</p>
      <div class="flex flex-wrap items-end gap-2">
        <div>
          <label class="label">{{ t("access.ratePerMin") }}</label>
          <input v-model="ratePerMin" type="number" min="1" class="input w-32" />
        </div>
        <button class="btn-primary" @click="saveRate">{{ t("access.saveRate") }}</button>
      </div>
    </section>

    <section class="card mb-4 max-w-3xl space-y-2">
      <h3 class="text-sm font-semibold">{{ t("access.notifyTitle") }}</h3>
      <label class="flex items-center gap-2 text-sm text-slate-200">
        <input
          v-model="notifyOnIngest"
          type="checkbox"
          class="h-4 w-4 accent-accent"
        />
        {{ t("access.notifyLabel") }}
      </label>
      <p class="text-xs text-muted">{{ t("access.notifyHint") }}</p>
      <div>
        <button class="btn-primary" @click="saveNotify">{{ t("common.save") }}</button>
      </div>
    </section>

    <section class="card mb-4 max-w-3xl">
      <h3 class="mb-2 text-sm font-semibold">{{ t("access.pendingTitle") }}</h3>
      <p v-if="pending.length === 0" class="text-sm text-muted">{{ t("access.noPending") }}</p>
      <ul class="divide-y divide-slate-800">
        <li v-for="p in pending" :key="p.id" class="flex items-center gap-3 py-2 text-sm">
          <span class="rounded-full bg-panel2 px-2 py-0.5 text-xs">{{ p.kind }}</span>
          <span class="mr-auto">{{ p.title || p.username || p.tg_id }}</span>
          <span class="text-xs text-muted">{{ new Date(p.last_seen).toLocaleString() }}</span>
          <button class="btn-primary" @click="approve(p.id)">{{ t("access.approve") }}</button>
          <button class="btn-ghost" @click="deny(p.id)">{{ t("access.deny") }}</button>
        </li>
      </ul>
    </section>

    <section class="card mb-4 max-w-3xl space-y-3">
      <h3 class="text-sm font-semibold">{{ t("access.rulesTitle") }}</h3>
      <div class="flex flex-wrap items-end gap-2">
        <div>
          <label class="label">{{ t("access.kind") }}</label>
          <select v-model="form.kind" class="input">
            <option value="user">user</option>
            <option value="chat">chat</option>
            <option value="channel">channel</option>
            <option value="group">group</option>
          </select>
        </div>
        <div>
          <label class="label">{{ t("access.id") }}</label>
          <input v-model="form.tg_id" class="input w-40" placeholder="tg_id" />
        </div>
        <div>
          <label class="label">{{ t("access.action") }}</label>
          <select v-model="form.action" class="input">
            <option value="allow">allow</option>
            <option value="deny">deny</option>
          </select>
        </div>
        <button class="btn-primary" @click="addRule">{{ t("access.add") }}</button>
      </div>
      <div class="flex flex-wrap items-end gap-2">
        <div class="min-w-48 flex-1">
          <label class="label">{{ t("access.search") }}</label>
          <input v-model="ruleFilter.q" class="input" :placeholder="t('access.searchPlaceholder')" />
        </div>
        <div>
          <label class="label">{{ t("access.action") }}</label>
          <select v-model="ruleFilter.action" class="input">
            <option value="all">{{ t("access.all") }}</option>
            <option value="allow">allow</option>
            <option value="deny">deny</option>
          </select>
        </div>
        <div>
          <label class="label">{{ t("access.scope") }}</label>
          <select v-model="ruleFilter.scope" class="input">
            <option value="all">{{ t("access.all") }}</option>
            <option value="ingest">ingest</option>
            <option value="sync">sync</option>
          </select>
        </div>
        <button
          class="rounded-lg border border-red-800 px-3 py-2 text-sm text-red-300 hover:bg-red-500/10 disabled:opacity-40"
          :disabled="selectedRules.length === 0"
          @click="bulkDeleteRules"
        >
          {{ t("access.bulkDelete", { count: selectedRules.length }) }}
        </button>
      </div>
      <table class="w-full text-left text-sm">
        <thead class="text-xs text-muted">
          <tr>
            <th class="w-8 py-1">
              <input
                type="checkbox"
                :checked="filteredRules.length > 0 && filteredRules.every((r) => selectedRules.includes(r.id))"
                :aria-label="t('access.selectAll')"
                @change="toggleAllRules"
              />
            </th>
            <th>{{ t("access.kind") }}</th>
            <th>{{ t("access.id") }}</th>
            <th>{{ t("access.action") }}</th>
            <th>{{ t("access.scope") }}</th>
            <th></th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="r in filteredRules" :key="r.id" class="border-t border-slate-800">
            <td class="py-1">
              <input
                type="checkbox"
                :checked="selectedRules.includes(r.id)"
                :aria-label="`${t('access.selectRule')} ${r.id}`"
                @change="toggleRule(r.id)"
              />
            </td>
            <td>{{ r.kind }}</td>
            <td>
              <div>{{ r.tg_id }}</div>
              <div v-if="r.title || r.username" class="text-xs text-muted">
                {{ r.title || r.username }}
              </div>
            </td>
            <td :class="r.action === 'allow' ? 'text-emerald-400' : 'text-red-400'">{{ r.action }}</td>
            <td>{{ r.scope }}</td>
            <td class="text-right">
              <button class="text-xs text-muted hover:text-red-400" @click="delRule(r.id)">
                {{ t("common.delete") }}
              </button>
            </td>
          </tr>
          <tr v-if="filteredRules.length === 0">
            <td colspan="6" class="py-3 text-center text-xs text-muted">{{ t("access.noRules") }}</td>
          </tr>
        </tbody>
      </table>
    </section>

    <section class="card max-w-3xl">
      <h3 class="mb-2 text-sm font-semibold">{{ t("access.auditTitle") }}</h3>
      <ul class="space-y-1 text-xs text-muted">
        <li v-for="(a, i) in audit.slice(0, 20)" :key="i">
          {{ new Date(a.created_at).toLocaleString() }} · {{ a.action }} · {{ a.target }}
        </li>
      </ul>
    </section>
  </div>
</template>
