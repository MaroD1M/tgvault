<script setup lang="ts">
import { onMounted, reactive, ref } from "vue";
import { api } from "../lib/api";
import { useI18n, type Locale } from "../lib/i18n";
import { useTheme, type ThemeMode } from "../lib/theme";

const { t, setLocale } = useI18n();
const { mode: themeMode, setTheme } = useTheme();
const notice = ref("");
const busy = ref(false);
const plain = reactive({
  language: "zh" as Locale,
  timezone: "",
  page_size: 50,
  max_file_size_mb: 0,
});
const secrets = reactive({ bot_token: "", api_id: "", api_hash: "" });
const proxyUrl = ref("");
const masked = ref<any>({});
const testResult = ref<any>(null);

function onLanguageChange(value: Locale) {
  plain.language = value;
  setLocale(value);
}

async function load() {
  const s = await api.getSettings();
  masked.value = s;
  plain.language = (s.language === "en" ? "en" : "zh") as Locale;
  setLocale(plain.language);
  plain.timezone = s.timezone || "UTC";
  plain.page_size = s.page_size || 50;
  plain.max_file_size_mb = s.max_file_size_mb || 0;
}

async function savePlain() {
  busy.value = true;
  notice.value = "";
  try {
    await api.putSettings({ ...plain });
    notice.value = t("settings.saved");
  } catch (e: any) {
    notice.value = e?.message;
  } finally {
    busy.value = false;
  }
}

async function saveSecrets() {
  busy.value = true;
  notice.value = "";
  try {
    const body: Record<string, unknown> = {};
    for (const [k, v] of Object.entries(secrets)) if (v) body[k] = v;
    masked.value = await api.putSecrets(body);
    secrets.bot_token = secrets.api_id = secrets.api_hash = "";
    notice.value = t("settings.credsSaved");
  } catch (e: any) {
    notice.value = e?.message;
  } finally {
    busy.value = false;
  }
}

async function saveProxy() {
  busy.value = true;
  notice.value = "";
  try {
    masked.value = await api.setProxy(proxyUrl.value.trim());
    proxyUrl.value = "";
    notice.value = t("settings.proxySaved");
  } catch (e: any) {
    notice.value = e?.message;
  } finally {
    busy.value = false;
  }
}

async function clearProxy() {
  busy.value = true;
  notice.value = "";
  try {
    masked.value = await api.clearProxy();
    notice.value = t("settings.proxyCleared");
  } catch (e: any) {
    notice.value = e?.message;
  } finally {
    busy.value = false;
  }
}

async function runTest() {
  testResult.value = await api.testSettings();
}

onMounted(load);
</script>

<template>
  <div class="h-full overflow-y-auto px-6 py-6">
    <h2 class="mb-4 text-lg font-semibold">{{ t("settings.title") }}</h2>
    <p v-if="notice" class="mb-4 rounded-lg bg-panel2 px-3 py-2 text-sm text-slate-200">{{ notice }}</p>

    <div class="grid max-w-3xl gap-4 md:grid-cols-2">
      <section class="card space-y-3">
        <h3 class="text-sm font-semibold">{{ t("settings.general") }}</h3>
        <div>
          <label class="label">{{ t("settings.language") }}</label>
          <select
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
          <label class="label">{{ t("settings.timezone") }}</label>
          <input v-model="plain.timezone" class="input" />
        </div>
        <div>
          <label class="label">{{ t("settings.pageSize") }}</label>
          <input v-model.number="plain.page_size" type="number" class="input" />
        </div>
        <div>
          <label class="label">{{ t("settings.maxFile") }}</label>
          <input v-model.number="plain.max_file_size_mb" type="number" class="input" />
        </div>
        <button class="btn-primary" :disabled="busy" @click="savePlain">{{ t("settings.save") }}</button>
      </section>

      <section class="card space-y-3">
        <h3 class="text-sm font-semibold">{{ t("settings.credentials") }}</h3>
        <div>
          <label class="label">Bot Token ({{ t("settings.current") }}: {{ masked.bot_token || t("common.unset") }})</label>
          <input v-model="secrets.bot_token" class="input" :placeholder="t('common.keepBlank')" />
        </div>
        <div>
          <label class="label">api_id ({{ t("settings.current") }}: {{ masked.api_id || t("common.unset") }})</label>
          <input v-model="secrets.api_id" class="input" :placeholder="t('common.keepBlank')" />
        </div>
        <div>
          <label class="label">api_hash ({{ t("settings.current") }}: {{ masked.api_hash || t("common.unset") }})</label>
          <input v-model="secrets.api_hash" class="input" :placeholder="t('common.keepBlank')" />
        </div>
        <div class="flex gap-2">
          <button class="btn-primary" :disabled="busy" @click="saveSecrets">{{ t("settings.saveSecrets") }}</button>
          <button class="btn-ghost" @click="runTest">{{ t("settings.test") }}</button>
        </div>
        <div class="space-y-2 border-t border-slate-800 pt-3">
          <label class="label">
            {{ t("settings.proxy") }} ({{ t("settings.current") }}: {{ masked.proxy_url || t("common.unset") }})
          </label>
          <input v-model="proxyUrl" class="input" :placeholder="t('settings.proxyPlaceholder')" />
          <p class="text-xs text-muted">{{ t("settings.proxyHint") }}</p>
          <div class="flex gap-2">
            <button class="btn-primary" :disabled="busy" @click="saveProxy">{{ t("settings.saveProxy") }}</button>
            <button class="btn-ghost" :disabled="busy" @click="clearProxy">{{ t("settings.clearProxy") }}</button>
          </div>
        </div>
        <pre v-if="testResult" class="overflow-x-auto rounded bg-bg p-2 text-xs text-muted">{{ testResult }}</pre>
      </section>
    </div>

  </div>
</template>
