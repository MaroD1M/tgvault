<script setup lang="ts">
import { computed, onMounted, reactive, ref, watch } from "vue";
import {
  api,
  type AboutInfo,
  type BackupItem,
  type StorageInfo,
} from "../lib/api";
import { useI18n, type Locale } from "../lib/i18n";
import {
  currentSubscription,
  disablePush,
  enablePush,
  pushSecure,
  pushSupported,
  PushError,
  testPush,
} from "../lib/push";
import { useTheme, type ThemeMode } from "../lib/theme";

type Tab = "general" | "telegram" | "media" | "storage" | "about";

const { t, setLocale } = useI18n();
const { mode: themeMode, setTheme } = useTheme();

const active = ref<Tab>("general");
const tabButtons = ref<HTMLButtonElement[]>([]);
const tabs = computed<{ key: Tab; label: string }[]>(() => [
  { key: "general", label: t("settings.tabGeneral") },
  { key: "telegram", label: t("settings.tabTelegram") },
  { key: "media", label: t("settings.tabMedia") },
  { key: "storage", label: t("settings.tabStorage") },
  { key: "about", label: t("settings.tabAbout") },
]);

const notice = ref("");
const noticeType = ref<"ok" | "error">("ok");
let noticeTimer: number | undefined;

function showNotice(message: string, type: "ok" | "error" = "ok") {
  notice.value = message;
  noticeType.value = type;
  window.clearTimeout(noticeTimer);
  noticeTimer = window.setTimeout(() => (notice.value = ""), 3600);
}

function setTabButton(el: any, index: number) {
  if (el instanceof HTMLButtonElement) tabButtons.value[index] = el;
}

function onTabKeydown(event: KeyboardEvent, index: number) {
  const last = tabs.value.length - 1;
  let next: number | null = null;
  if (event.key === "ArrowRight") next = index === last ? 0 : index + 1;
  else if (event.key === "ArrowLeft") next = index === 0 ? last : index - 1;
  else if (event.key === "Home") next = 0;
  else if (event.key === "End") next = last;
  if (next == null) return;
  event.preventDefault();
  const target = next;
  active.value = tabs.value[target].key;
  void Promise.resolve().then(() => tabButtons.value[target]?.focus());
}

function num(value: unknown, fallback: number): number {
  const parsed = Number(value);
  return Number.isFinite(parsed) ? parsed : fallback;
}

const plain = reactive({
  language: "zh" as Locale,
  timezone: "",
  page_size: 50,
  max_file_size_mb: 0,
  thumb_max_px: 320,
  sticker_format: "webp",
  download_concurrency: 2,
  transcode_concurrency: 1,
  max_disk_mb: 0,
  tmp_ttl_hours: 24,
  backup_interval_hours: 0,
  backup_keep: 7,
  web_push_on_ingest: false,
});
const secrets = reactive({ bot_token: "", api_id: "", api_hash: "" });
const proxyUrl = ref("");
const masked = ref<any>({});
const testResult = ref<any>(null);

const pushSupportedNow = ref(pushSupported());
const pushSecureNow = ref(pushSecure());
const pushPermission = ref(
  typeof Notification !== "undefined" ? Notification.permission : "unsupported",
);
const pushSubscribed = ref(false);
const pushBusy = ref(false);
const pushMessage = ref("");

const timezonePresets = [
  { value: "UTC", label: "UTC" },
  { value: "Asia/Shanghai", label: "Asia/Shanghai (UTC+8)" },
  { value: "Asia/Hong_Kong", label: "Asia/Hong_Kong (UTC+8)" },
  { value: "Asia/Taipei", label: "Asia/Taipei (UTC+8)" },
  { value: "Asia/Tokyo", label: "Asia/Tokyo (UTC+9)" },
  { value: "Asia/Singapore", label: "Asia/Singapore (UTC+8)" },
  { value: "Europe/London", label: "Europe/London" },
  { value: "Europe/Berlin", label: "Europe/Berlin" },
  { value: "Europe/Paris", label: "Europe/Paris" },
  { value: "America/New_York", label: "America/New_York" },
  { value: "America/Chicago", label: "America/Chicago" },
  { value: "America/Los_Angeles", label: "America/Los_Angeles" },
  { value: "Australia/Sydney", label: "Australia/Sydney" },
];
const timezoneOptions = computed(() => {
  const values = new Set(timezonePresets.map((item) => item.value));
  const options = [...timezonePresets];
  if (plain.timezone && !values.has(plain.timezone)) {
    options.unshift({ value: plain.timezone, label: plain.timezone });
  }
  return options;
});

const savingGeneral = ref(false);
const savingSecrets = ref(false);
const savingProxy = ref(false);
const savingMedia = ref(false);
const savingBackupSettings = ref(false);
const backupBusy = ref(false);
const exporting = ref(false);
const importing = ref(false);
const fileInput = ref<HTMLInputElement | null>(null);

const storage = ref<StorageInfo | null>(null);
const storageLoading = ref(false);
const storageLoaded = ref(false);
const storageFailed = ref(false);
const backups = ref<BackupItem[]>([]);
const backupsLoading = ref(false);
const backupsLoaded = ref(false);
const backupsFailed = ref(false);

const about = ref<AboutInfo | null>(null);
const aboutLoading = ref(false);
const aboutFailed = ref(false);
const aboutLoaded = ref(false);

const DOCS_BASE = "https://github.com/MaroD1M/tgvault/blob/main";
const docsLinks = [
  { key: "settings.docsManual", href: `${DOCS_BASE}/manual/README.md` },
  { key: "settings.docsReadme", href: `${DOCS_BASE}/README.md` },
];

function formatBytes(bytes: number | null | undefined): string {
  if (bytes == null || !Number.isFinite(bytes) || bytes < 0) {
    return t("common.unknown");
  }
  if (bytes < 1024) return `${Math.round(bytes)} B`;
  const units = ["KB", "MB", "GB", "TB"];
  let value = bytes / 1024;
  let index = 0;
  while (value >= 1024 && index < units.length - 1) {
    value /= 1024;
    index += 1;
  }
  const digits = value >= 100 ? 0 : value >= 10 ? 1 : 2;
  return `${value.toFixed(digits)} ${units[index]}`;
}

function storageTotal(info: StorageInfo): number | undefined {
  return info.disk_total ?? info.disk?.total;
}

function storageFree(info: StorageInfo): number | undefined {
  return info.disk_free ?? info.disk?.free;
}

function backupBytes(backup: BackupItem): number | undefined {
  return backup.size_bytes ?? backup.size;
}

function formatMtime(value: number | string | null): string {
  if (value == null || value === "") return "";
  let ms: number;
  if (typeof value === "number") {
    ms = value < 1e12 ? value * 1000 : value;
  } else {
    const asNumber = Number(value);
    if (String(value).trim() !== "" && Number.isFinite(asNumber)) {
      ms = asNumber < 1e12 ? asNumber * 1000 : asNumber;
    } else {
      ms = Date.parse(value);
    }
  }
  if (!Number.isFinite(ms)) return String(value);
  return new Date(ms).toLocaleString();
}

function onLanguageChange(value: Locale) {
  plain.language = value;
  setLocale(value);
}

async function load() {
  try {
    const s = await api.getSettings();
    masked.value = s;
    plain.language = (s.language === "en" ? "en" : "zh") as Locale;
    setLocale(plain.language);
    plain.timezone = s.timezone || "UTC";
    plain.page_size = num(s.page_size, 50);
    plain.max_file_size_mb = num(s.max_file_size_mb, 0);
    plain.thumb_max_px = num(s.thumb_max_px, 320);
    plain.sticker_format = s.sticker_format === "gif" ? "gif" : "webp";
    plain.download_concurrency = num(s.download_concurrency, 2);
    plain.transcode_concurrency = num(s.transcode_concurrency, 1);
    plain.max_disk_mb = num(s.max_disk_mb, 0);
    plain.tmp_ttl_hours = num(s.tmp_ttl_hours, 24);
    plain.backup_interval_hours = num(s.backup_interval_hours, 0);
    plain.backup_keep = num(s.backup_keep, 7);
    plain.web_push_on_ingest = s.web_push_on_ingest === true;
    await refreshPushState();
  } catch (e: any) {
    showNotice(e?.message || t("settings.loadFailed"), "error");
  }
}

async function saveGeneral() {
  savingGeneral.value = true;
  try {
    await api.putSettings({
      language: plain.language,
      timezone: plain.timezone,
      page_size: plain.page_size,
    });
    showNotice(t("settings.saved"));
  } catch (e: any) {
    showNotice(e?.message || t("common.failed"), "error");
  } finally {
    savingGeneral.value = false;
  }
}

async function saveMedia() {
  savingMedia.value = true;
  try {
    await api.putSettings({
      max_file_size_mb: plain.max_file_size_mb,
      thumb_max_px: plain.thumb_max_px,
      sticker_format: plain.sticker_format,
      download_concurrency: plain.download_concurrency,
      transcode_concurrency: plain.transcode_concurrency,
      max_disk_mb: plain.max_disk_mb,
      tmp_ttl_hours: plain.tmp_ttl_hours,
    });
    showNotice(t("settings.mediaSaved"));
  } catch (e: any) {
    showNotice(e?.message || t("common.failed"), "error");
  } finally {
    savingMedia.value = false;
  }
}

async function saveBackupSettings() {
  savingBackupSettings.value = true;
  try {
    await api.putSettings({
      backup_interval_hours: plain.backup_interval_hours,
      backup_keep: plain.backup_keep,
    });
    showNotice(t("settings.backupSaved"));
  } catch (e: any) {
    showNotice(e?.message || t("common.failed"), "error");
  } finally {
    savingBackupSettings.value = false;
  }
}

async function saveSecrets() {
  savingSecrets.value = true;
  try {
    const body: Record<string, unknown> = {};
    for (const [k, v] of Object.entries(secrets)) if (v) body[k] = v;
    masked.value = await api.putSecrets(body);
    secrets.bot_token = secrets.api_id = secrets.api_hash = "";
    showNotice(t("settings.credsSaved"));
    await runTest();
  } catch (e: any) {
    showNotice(e?.message || t("common.failed"), "error");
  } finally {
    savingSecrets.value = false;
  }
}

async function saveProxy() {
  savingProxy.value = true;
  try {
    masked.value = await api.setProxy(proxyUrl.value.trim());
    proxyUrl.value = "";
    showNotice(t("settings.proxySaved"));
    await runTest();
  } catch (e: any) {
    showNotice(e?.message || t("common.failed"), "error");
  } finally {
    savingProxy.value = false;
  }
}

async function clearProxy() {
  savingProxy.value = true;
  try {
    masked.value = await api.clearProxy();
    showNotice(t("settings.proxyCleared"));
    await runTest();
  } catch (e: any) {
    showNotice(e?.message || t("common.failed"), "error");
  } finally {
    savingProxy.value = false;
  }
}

async function runTest() {
  try {
    testResult.value = await api.testSettings();
  } catch (e: any) {
    testResult.value = { error: e?.message || "test failed" };
  }
}

async function refreshPushState() {
  pushSupportedNow.value = pushSupported();
  pushSecureNow.value = pushSecure();
  if (typeof Notification !== "undefined") {
    pushPermission.value = Notification.permission;
  }
  pushSubscribed.value = (await currentSubscription()) !== null;
}

function pushErrorMessage(error: unknown): string {
  if (error instanceof PushError) {
    if (error.code === "unsupported") return t("settings.webPushUnsupported");
    if (error.code === "insecure") return t("settings.webPushInsecure");
    if (error.code === "denied") return t("settings.webPushDenied");
  }
  const message = (error as any)?.message;
  return message || t("settings.webPushFailed");
}

async function saveWebPushToggle() {
  try {
    await api.putSettings({ web_push_on_ingest: plain.web_push_on_ingest });
    showNotice(t("settings.webPushSaved"));
  } catch (e: any) {
    showNotice(e?.message || t("common.failed"), "error");
  }
}

async function doEnablePush() {
  pushBusy.value = true;
  pushMessage.value = "";
  try {
    await enablePush();
    pushMessage.value = t("settings.webPushEnabled");
  } catch (error) {
    pushMessage.value = pushErrorMessage(error);
  } finally {
    pushBusy.value = false;
    await refreshPushState();
  }
}

async function doDisablePush() {
  pushBusy.value = true;
  pushMessage.value = "";
  try {
    await disablePush();
    pushMessage.value = t("settings.webPushDisabled");
  } catch (error) {
    pushMessage.value = pushErrorMessage(error);
  } finally {
    pushBusy.value = false;
    await refreshPushState();
  }
}

async function doTestPush() {
  pushBusy.value = true;
  pushMessage.value = "";
  try {
    const result = await testPush();
    pushMessage.value = t("settings.webPushTestResult", {
      sent: result.sent,
      failed: result.failed,
      total: result.total,
    });
  } catch (error) {
    pushMessage.value = pushErrorMessage(error);
  } finally {
    pushBusy.value = false;
  }
}

async function loadStorage() {
  storageLoading.value = true;
  storageFailed.value = false;
  try {
    storage.value = await api.getStorage();
  } catch {
    storageFailed.value = true;
  } finally {
    storageLoading.value = false;
    storageLoaded.value = true;
  }
}

async function loadBackups() {
  backupsLoading.value = true;
  backupsFailed.value = false;
  try {
    const data = await api.listBackups();
    backups.value = data.items || [];
  } catch {
    backupsFailed.value = true;
  } finally {
    backupsLoading.value = false;
    backupsLoaded.value = true;
  }
}

async function loadAbout() {
  aboutLoading.value = true;
  aboutFailed.value = false;
  try {
    about.value = await api.getAbout();
  } catch {
    aboutFailed.value = true;
  } finally {
    aboutLoading.value = false;
    aboutLoaded.value = true;
  }
}

async function ensureStorage() {
  if (!storageLoaded.value) await loadStorage();
  if (!backupsLoaded.value) await loadBackups();
}

async function ensureAbout() {
  if (!aboutLoaded.value) await loadAbout();
}

async function createBackup() {
  backupBusy.value = true;
  try {
    const res = await api.createBackup();
    showNotice(
      t("settings.backupCreated", {
        size: formatBytes(res.size_bytes ?? res.size),
      }),
    );
    backupsLoaded.value = false;
    storageLoaded.value = false;
    await ensureStorage();
  } catch (e: any) {
    showNotice(e?.message || t("settings.backupFailed"), "error");
  } finally {
    backupBusy.value = false;
  }
}

async function exportSettings() {
  exporting.value = true;
  try {
    const data = await api.exportSettings();
    const blob = new Blob([JSON.stringify(data, null, 2)], {
      type: "application/json",
    });
    const url = URL.createObjectURL(blob);
    const anchor = document.createElement("a");
    anchor.href = url;
    anchor.download = `tgvault-settings-${new Date().toISOString().slice(0, 10)}.json`;
    document.body.appendChild(anchor);
    anchor.click();
    anchor.remove();
    URL.revokeObjectURL(url);
    showNotice(t("settings.exported"));
  } catch (e: any) {
    showNotice(e?.message || t("settings.exportFailed"), "error");
  } finally {
    exporting.value = false;
  }
}

function pickImport() {
  fileInput.value?.click();
}

async function onImportFile(event: Event) {
  const input = event.target as HTMLInputElement;
  const file = input.files?.[0];
  input.value = "";
  if (!file) return;
  importing.value = true;
  try {
    const text = await file.text();
    let parsed: unknown;
    try {
      parsed = JSON.parse(text);
    } catch {
      throw new Error(t("settings.invalidFile"));
    }
    if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) {
      throw new Error(t("settings.invalidFile"));
    }
    const res = await api.importSettings(parsed as Record<string, unknown>);
    showNotice(
      t("settings.imported", {
        applied: res?.applied ?? 0,
        skipped: res?.skipped ?? 0,
      }),
    );
    await load();
    if (storageLoaded.value) {
      storageLoaded.value = false;
      await ensureStorage();
    }
  } catch (e: any) {
    showNotice(e?.message || t("settings.importFailed"), "error");
  } finally {
    importing.value = false;
  }
}

watch(active, (tab) => {
  if (tab === "telegram") void refreshPushState();
  if (tab === "storage") void ensureStorage();
  if (tab === "about") void ensureAbout();
});

onMounted(load);
</script>

<template>
  <div class="h-full overflow-y-auto px-6 py-6">
    <h2 class="mb-4 text-lg font-semibold">{{ t("settings.title") }}</h2>

    <div
      role="tablist"
      :aria-label="t('settings.tabsLabel')"
      class="mb-4 flex flex-wrap gap-1 border-b border-slate-800"
    >
      <button
        v-for="(tab, index) in tabs"
        :key="tab.key"
        :ref="(el) => setTabButton(el, index)"
        type="button"
        role="tab"
        class="settings-tab"
        :class="active === tab.key ? 'settings-tab-active' : ''"
        :aria-selected="active === tab.key"
        :tabindex="active === tab.key ? 0 : -1"
        @click="active = tab.key"
        @keydown="onTabKeydown($event, index)"
      >
        {{ tab.label }}
      </button>
    </div>

    <p
      v-if="notice"
      class="mb-4 max-w-3xl rounded-lg px-3 py-2 text-sm"
      :class="
        noticeType === 'error'
          ? 'bg-red-500/15 text-red-300'
          : 'bg-panel2 text-slate-200'
      "
      aria-live="polite"
    >
      {{ notice }}
    </p>

    <section
      v-if="active === 'general'"
      role="tabpanel"
      :aria-label="t('settings.tabGeneral')"
      class="max-w-3xl"
    >
      <div class="card space-y-3">
        <h3 class="text-sm font-semibold">{{ t("settings.general") }}</h3>
        <div>
          <label class="label" for="settings-language">{{ t("settings.language") }}</label>
          <select
            id="settings-language"
            :value="plain.language"
            class="input"
            @change="onLanguageChange(($event.target as HTMLSelectElement).value as Locale)"
          >
            <option value="zh">中文</option>
            <option value="en">English</option>
          </select>
        </div>
        <div>
          <label class="label" for="settings-theme">{{ t("settings.theme") }}</label>
          <select
            id="settings-theme"
            :value="themeMode"
            class="input"
            @change="setTheme(($event.target as HTMLSelectElement).value as ThemeMode)"
          >
            <option value="system">{{ t("settings.themeSystem") }}</option>
            <option value="dark">{{ t("settings.themeDark") }}</option>
            <option value="light">{{ t("settings.themeLight") }}</option>
          </select>
        </div>
        <div>
          <label class="label" for="settings-timezone">{{ t("settings.timezone") }}</label>
          <select id="settings-timezone" v-model="plain.timezone" class="input">
            <option v-for="zone in timezoneOptions" :key="zone.value" :value="zone.value">
              {{ zone.label }}
            </option>
          </select>
        </div>
        <div>
          <label class="label" for="settings-page-size">{{ t("settings.pageSize") }}</label>
          <input
            id="settings-page-size"
            v-model.number="plain.page_size"
            type="number"
            min="1"
            class="input"
          />
        </div>
        <button class="btn-primary" :disabled="savingGeneral" @click="saveGeneral">
          {{ savingGeneral ? t("common.saving") : t("settings.save") }}
        </button>
      </div>
    </section>

    <section
      v-else-if="active === 'telegram'"
      role="tabpanel"
      :aria-label="t('settings.tabTelegram')"
      class="grid max-w-3xl gap-4"
    >
      <div class="card space-y-3">
        <h3 class="text-sm font-semibold">{{ t("settings.credentials") }}</h3>
        <p class="text-xs text-muted">{{ t("settings.secretsHint") }}</p>
        <div>
          <label class="label" for="settings-bot-token">
            Bot Token ({{ t("settings.current") }}: {{ masked.bot_token || t("common.unset") }})
          </label>
          <input
            id="settings-bot-token"
            v-model="secrets.bot_token"
            class="input"
            :placeholder="t('common.keepBlank')"
          />
        </div>
        <div>
          <label class="label" for="settings-api-id">
            api_id ({{ t("settings.current") }}: {{ masked.api_id || t("common.unset") }})
          </label>
          <input
            id="settings-api-id"
            v-model="secrets.api_id"
            class="input"
            :placeholder="t('common.keepBlank')"
          />
        </div>
        <div>
          <label class="label" for="settings-api-hash">
            api_hash ({{ t("settings.current") }}: {{ masked.api_hash || t("common.unset") }})
          </label>
          <input
            id="settings-api-hash"
            v-model="secrets.api_hash"
            class="input"
            :placeholder="t('common.keepBlank')"
          />
        </div>
        <div class="flex gap-2">
          <button class="btn-primary" :disabled="savingSecrets" @click="saveSecrets">
            {{ savingSecrets ? t("common.saving") : t("settings.saveSecrets") }}
          </button>
          <button class="btn-ghost" @click="runTest">{{ t("settings.test") }}</button>
        </div>
      </div>

      <div class="card space-y-3">
        <h3 class="text-sm font-semibold">{{ t("settings.proxy") }}</h3>
        <label class="label" for="settings-proxy">
          {{ t("settings.proxy") }} ({{ t("settings.current") }}:
          {{ masked.proxy_display || masked.proxy_url || t("common.unset") }})
        </label>
        <input
          id="settings-proxy"
          v-model="proxyUrl"
          class="input"
          :placeholder="t('settings.proxyPlaceholder')"
        />
        <p class="text-xs text-muted">{{ t("settings.proxyHint") }}</p>
        <div class="flex gap-2">
          <button class="btn-primary" :disabled="savingProxy" @click="saveProxy">
            {{ t("settings.saveProxy") }}
          </button>
          <button class="btn-ghost" :disabled="savingProxy" @click="clearProxy">
            {{ t("settings.clearProxy") }}
          </button>
        </div>
        <div v-if="testResult" class="space-y-1 rounded-lg bg-bg p-2 text-xs">
          <div class="flex justify-between gap-2">
            <span class="text-muted">{{ t("settings.testToken") }}</span>
            <span :class="testResult.bot_token ? 'text-emerald-400' : 'text-red-400'">
              {{ testResult.bot_token ? t("settings.testConfigured") : t("settings.testMissing") }}
            </span>
          </div>
          <div class="flex justify-between gap-2">
            <span class="text-muted">{{ t("settings.testApi") }}</span>
            <span :class="testResult.api_credentials ? 'text-emerald-400' : 'text-red-400'">
              {{ testResult.api_credentials ? t("settings.testConfigured") : t("settings.testMissing") }}
            </span>
          </div>
          <div class="flex justify-between gap-2">
            <span class="text-muted">{{ t("settings.testBotApi") }}</span>
            <span :class="testResult.bot_api_running ? 'text-emerald-400' : 'text-red-400'">
              {{ testResult.bot_api_running ? t("settings.testOk") : t("settings.testFail") }}
            </span>
          </div>
          <div class="flex justify-between gap-2">
            <span class="text-muted">{{ t("settings.testProxy") }}</span>
            <span :class="testResult.proxy_configured ? 'text-emerald-400' : 'text-muted'">
              {{ testResult.proxy_configured ? t("settings.testConfigured") : t("settings.testMissing") }}
            </span>
          </div>
          <div class="flex justify-between gap-2">
            <span class="text-muted">{{ t("settings.testProxychains") }}</span>
            <span :class="testResult.proxychains_present ? 'text-emerald-400' : 'text-red-400'">
              {{ testResult.proxychains_present ? t("settings.testOk") : t("settings.testMissing") }}
            </span>
          </div>
          <div class="flex justify-between gap-2 border-t border-slate-800 pt-1">
            <span class="text-muted">{{ t("settings.testTelegram") }}</span>
            <span :class="testResult.telegram_ok ? 'text-emerald-400' : 'text-red-400'">
              {{ testResult.telegram_ok ? t("settings.testOk") : t("settings.testFail") }}
            </span>
          </div>
          <div v-if="testResult.bot_username" class="text-muted">
            {{ t("settings.testUsername") }}: @{{ testResult.bot_username }}
          </div>
          <div v-if="testResult.telegram_error" class="break-words text-red-400">
            {{ testResult.telegram_error }}
          </div>
          <div v-if="testResult.error" class="break-words text-red-400">{{ testResult.error }}</div>
        </div>
      </div>

      <div class="card space-y-3">
        <h3 class="text-sm font-semibold">{{ t("settings.webPushTitle") }}</h3>
        <label class="flex items-center gap-2 text-sm" for="settings-web-push-ingest">
          <input
            id="settings-web-push-ingest"
            v-model="plain.web_push_on_ingest"
            type="checkbox"
            :disabled="pushBusy"
            @change="saveWebPushToggle"
          />
          <span>{{ t("settings.webPushOnIngest") }}</span>
        </label>
        <p class="text-xs text-muted">{{ t("settings.webPushHint") }}</p>
        <p v-if="!pushSupportedNow" class="text-xs text-amber-300">
          {{ t("settings.webPushUnsupported") }}
        </p>
        <p v-else-if="!pushSecureNow" class="text-xs text-amber-300">
          {{ t("settings.webPushInsecure") }}
        </p>
        <div v-else class="space-y-2">
          <p class="text-xs text-muted">
            {{ t("settings.webPushPermission", { state: pushPermission }) }} ·
            {{
              pushSubscribed
                ? t("settings.webPushStateOn")
                : t("settings.webPushStateOff")
            }}
          </p>
          <div class="flex flex-wrap gap-2">
            <button
              type="button"
              class="btn-primary"
              :disabled="pushBusy || pushSubscribed"
              @click="doEnablePush"
            >
              {{ pushBusy ? t("settings.webPushBusy") : t("settings.webPushEnable") }}
            </button>
            <button
              type="button"
              class="btn-ghost"
              :disabled="pushBusy || !pushSubscribed"
              @click="doTestPush"
            >
              {{ t("settings.webPushTest") }}
            </button>
            <button
              type="button"
              class="btn-ghost"
              :disabled="pushBusy || !pushSubscribed"
              @click="doDisablePush"
            >
              {{ t("settings.webPushDisable") }}
            </button>
          </div>
        </div>
        <p v-if="pushMessage" class="break-words text-xs text-slate-300" aria-live="polite">
          {{ pushMessage }}
        </p>
      </div>
    </section>

    <section
      v-else-if="active === 'media'"
      role="tabpanel"
      :aria-label="t('settings.tabMedia')"
      class="max-w-3xl"
    >
      <div class="card space-y-4">
        <h3 class="text-sm font-semibold">{{ t("settings.mediaTitle") }}</h3>
        <div class="grid gap-3 md:grid-cols-2">
          <div>
            <label class="label" for="settings-max-file">{{ t("settings.maxFile") }}</label>
            <input
              id="settings-max-file"
              v-model.number="plain.max_file_size_mb"
              type="number"
              min="0"
              class="input"
            />
            <p class="mt-1 text-xs text-muted">{{ t("settings.maxFileHint") }}</p>
          </div>
          <div>
            <label class="label" for="settings-thumb-max">{{ t("settings.thumbMaxPx") }}</label>
            <input
              id="settings-thumb-max"
              v-model.number="plain.thumb_max_px"
              type="number"
              min="0"
              class="input"
            />
          </div>
          <div>
            <label class="label" for="settings-sticker-format">{{ t("settings.stickerFormat") }}</label>
            <select id="settings-sticker-format" v-model="plain.sticker_format" class="input">
              <option value="webp">{{ t("settings.stickerWebp") }}</option>
              <option value="gif">{{ t("settings.stickerGif") }}</option>
            </select>
          </div>
          <div>
            <label class="label" for="settings-download-concurrency">
              {{ t("settings.downloadConcurrency") }}
            </label>
            <input
              id="settings-download-concurrency"
              v-model.number="plain.download_concurrency"
              type="number"
              min="1"
              class="input"
            />
          </div>
          <div>
            <label class="label" for="settings-transcode-concurrency">
              {{ t("settings.transcodeConcurrency") }}
            </label>
            <input
              id="settings-transcode-concurrency"
              v-model.number="plain.transcode_concurrency"
              type="number"
              min="1"
              class="input"
            />
          </div>
          <div>
            <label class="label" for="settings-max-disk">{{ t("settings.maxDiskMb") }}</label>
            <input
              id="settings-max-disk"
              v-model.number="plain.max_disk_mb"
              type="number"
              min="0"
              class="input"
            />
          </div>
          <div>
            <label class="label" for="settings-tmp-ttl">{{ t("settings.tmpTtlHours") }}</label>
            <input
              id="settings-tmp-ttl"
              v-model.number="plain.tmp_ttl_hours"
              type="number"
              min="0"
              class="input"
            />
          </div>
        </div>
        <button class="btn-primary" :disabled="savingMedia" @click="saveMedia">
          {{ savingMedia ? t("common.saving") : t("settings.save") }}
        </button>
      </div>
    </section>

    <section
      v-else-if="active === 'storage'"
      role="tabpanel"
      :aria-label="t('settings.tabStorage')"
      class="grid max-w-4xl gap-4 lg:grid-cols-2"
    >
      <div class="card space-y-2">
        <div class="flex items-center justify-between gap-2">
          <h3 class="text-sm font-semibold">{{ t("settings.storageTitle") }}</h3>
          <button
            type="button"
            class="text-xs text-accent hover:underline"
            :disabled="storageLoading"
            @click="loadStorage"
          >
            {{ t("common.refresh") }}
          </button>
        </div>
        <div v-if="storageLoading" class="py-4 text-center text-xs text-muted">
          {{ t("common.loading") }}
        </div>
        <div v-else-if="storageFailed" class="py-4 text-center text-xs">
          <p class="text-red-300">{{ t("settings.storageLoadFailed") }}</p>
          <button type="button" class="btn-ghost mt-2" @click="loadStorage">
            {{ t("common.retry") }}
          </button>
        </div>
        <dl v-else-if="storage" class="space-y-1 text-xs">
          <div class="flex items-center justify-between gap-3 border-b border-slate-800/60 py-1.5">
            <dt class="text-muted">{{ t("settings.storageDataDir") }}</dt>
            <dd class="max-w-[60%] break-all text-right text-slate-200">
              {{ storage.data_dir || t("common.unknown") }}
            </dd>
          </div>
          <div class="flex items-center justify-between gap-3 border-b border-slate-800/60 py-1.5">
            <dt class="text-muted">{{ t("settings.storageDb") }}</dt>
            <dd class="text-right text-slate-200">{{ formatBytes(storage.db_bytes) }}</dd>
          </div>
          <div class="flex items-center justify-between gap-3 border-b border-slate-800/60 py-1.5">
            <dt class="text-muted">{{ t("settings.storageMedia") }}</dt>
            <dd class="text-right text-slate-200">{{ formatBytes(storage.media_bytes) }}</dd>
          </div>
          <div class="flex items-center justify-between gap-3 border-b border-slate-800/60 py-1.5">
            <dt class="text-muted">{{ t("settings.storageMediaCount") }}</dt>
            <dd class="text-right text-slate-200">{{ storage.media_count }}</dd>
          </div>
          <div class="flex items-center justify-between gap-3 border-b border-slate-800/60 py-1.5">
            <dt class="text-muted">{{ t("settings.storageBackups") }}</dt>
            <dd class="text-right text-slate-200">
              {{ formatBytes(storage.backups_bytes) }} · {{ storage.backups_count }}
            </dd>
          </div>
          <div class="flex items-center justify-between gap-3 py-1.5">
            <dt class="text-muted">{{ t("settings.storageDisk") }}</dt>
            <dd class="text-right text-slate-200">
              {{
                t("settings.diskUsage", {
                  free: formatBytes(storageFree(storage)),
                  total: formatBytes(storageTotal(storage)),
                })
              }}
            </dd>
          </div>
        </dl>
      </div>

      <div class="card space-y-2">
        <div class="flex items-center justify-between gap-2">
          <h3 class="text-sm font-semibold">{{ t("settings.backupsTitle") }}</h3>
          <div class="flex items-center gap-2">
            <button
              type="button"
              class="text-xs text-accent hover:underline"
              :disabled="backupsLoading"
              @click="loadBackups"
            >
              {{ t("common.refresh") }}
            </button>
            <button
              type="button"
              class="btn-primary px-2.5 py-1 text-xs"
              :disabled="backupBusy"
              @click="createBackup"
            >
              {{ backupBusy ? t("settings.backupRunning") : t("settings.backupNow") }}
            </button>
          </div>
        </div>
        <div v-if="backupsLoading" class="py-4 text-center text-xs text-muted">
          {{ t("common.loading") }}
        </div>
        <div v-else-if="backupsFailed" class="py-4 text-center text-xs">
          <p class="text-red-300">{{ t("common.failed") }}</p>
          <button type="button" class="btn-ghost mt-2" @click="loadBackups">
            {{ t("common.retry") }}
          </button>
        </div>
        <p v-else-if="backups.length === 0" class="py-4 text-center text-xs text-muted">
          {{ t("settings.backupEmpty") }}
        </p>
        <ul v-else class="max-h-64 divide-y divide-slate-800 overflow-y-auto text-xs">
          <li
            v-for="backup in backups"
            :key="backup.name"
            class="flex items-center justify-between gap-3 py-1.5"
          >
            <span class="min-w-0 flex-1 truncate text-slate-200" :title="backup.name">
              {{ backup.name }}
            </span>
            <span class="shrink-0 text-muted">{{ formatBytes(backupBytes(backup)) }}</span>
            <span v-if="formatMtime(backup.mtime)" class="shrink-0 text-muted">
              {{ formatMtime(backup.mtime) }}
            </span>
          </li>
        </ul>
      </div>

      <div class="card space-y-3 lg:col-span-2">
        <h3 class="text-sm font-semibold">{{ t("settings.backupAutoTitle") }}</h3>
        <div class="grid gap-3 md:grid-cols-2">
          <div>
            <label class="label" for="settings-backup-interval">
              {{ t("settings.backupInterval") }}
            </label>
            <input
              id="settings-backup-interval"
              v-model.number="plain.backup_interval_hours"
              type="number"
              min="0"
              class="input"
            />
          </div>
          <div>
            <label class="label" for="settings-backup-keep">{{ t("settings.backupKeep") }}</label>
            <input
              id="settings-backup-keep"
              v-model.number="plain.backup_keep"
              type="number"
              min="1"
              class="input"
            />
          </div>
        </div>
        <button class="btn-primary" :disabled="savingBackupSettings" @click="saveBackupSettings">
          {{ savingBackupSettings ? t("common.saving") : t("settings.save") }}
        </button>
      </div>

      <div class="card space-y-3 lg:col-span-2">
        <h3 class="text-sm font-semibold">{{ t("settings.exportTitle") }}</h3>
        <p class="text-xs text-muted">{{ t("settings.exportHint") }}</p>
        <div class="flex flex-wrap gap-2">
          <button class="btn-ghost" :disabled="exporting" @click="exportSettings">
            {{ exporting ? t("common.loading") : t("settings.export") }}
          </button>
          <button class="btn-ghost" :disabled="importing" @click="pickImport">
            {{ importing ? t("common.loading") : t("settings.import") }}
          </button>
          <input
            ref="fileInput"
            type="file"
            accept="application/json,.json"
            class="hidden"
            @change="onImportFile"
          />
        </div>
      </div>
    </section>

    <section
      v-else-if="active === 'about'"
      role="tabpanel"
      :aria-label="t('settings.tabAbout')"
      class="grid max-w-3xl gap-4"
    >
      <div class="card space-y-2">
        <h3 class="text-sm font-semibold">{{ t("settings.aboutTitle") }}</h3>
        <div v-if="aboutLoading" class="py-4 text-center text-xs text-muted">
          {{ t("common.loading") }}
        </div>
        <div v-else-if="aboutFailed" class="py-4 text-center text-xs">
          <p class="text-red-300">{{ t("settings.aboutLoadFailed") }}</p>
          <button type="button" class="btn-ghost mt-2" @click="loadAbout">
            {{ t("common.retry") }}
          </button>
        </div>
        <dl v-else-if="about" class="space-y-1 text-xs">
          <div class="flex items-center justify-between gap-3 border-b border-slate-800/60 py-1.5">
            <dt class="text-muted">{{ t("settings.version") }}</dt>
            <dd class="text-right text-slate-200">{{ about.version || t("common.unknown") }}</dd>
          </div>
          <div class="flex items-center justify-between gap-3 border-b border-slate-800/60 py-1.5">
            <dt class="text-muted">{{ t("settings.license") }}</dt>
            <dd class="text-right text-slate-200">{{ about.license || t("common.unknown") }}</dd>
          </div>
          <div class="flex items-center justify-between gap-3 border-b border-slate-800/60 py-1.5">
            <dt class="text-muted">{{ t("settings.python") }}</dt>
            <dd class="text-right text-slate-200">{{ about.python || t("common.unknown") }}</dd>
          </div>
          <div class="flex items-center justify-between gap-3 border-b border-slate-800/60 py-1.5">
            <dt class="text-muted">{{ t("settings.sqlite") }}</dt>
            <dd class="text-right text-slate-200">
              {{ about.sqlite_version || about.sqlite || t("common.unknown") }}
            </dd>
          </div>
          <div class="flex items-center justify-between gap-3 py-1.5">
            <dt class="text-muted">{{ t("settings.dbPath") }}</dt>
            <dd class="max-w-[60%] break-all text-right text-slate-200">
              {{ about.db_path || t("common.unknown") }}
            </dd>
          </div>
        </dl>
      </div>

      <div class="card space-y-2">
        <h3 class="text-sm font-semibold">{{ t("settings.docs") }}</h3>
        <div class="flex flex-wrap gap-3 text-xs">
          <a
            v-for="link in docsLinks"
            :key="link.href"
            :href="link.href"
            target="_blank"
            rel="noopener noreferrer"
            class="text-accent underline decoration-accent/40 underline-offset-2"
          >
            {{ t(link.key) }}
          </a>
        </div>
      </div>
    </section>
  </div>
</template>

<style scoped>
.settings-tab {
  @apply -mb-px rounded-t-lg border-b-2 border-transparent px-3 py-2 text-sm text-muted hover:bg-panel2 hover:text-slate-200;
}
.settings-tab-active {
  @apply border-accent bg-panel2 text-white;
}
</style>
