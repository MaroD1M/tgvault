<script setup lang="ts">
import { reactive, ref } from "vue";
import { useRouter } from "vue-router";
import { api } from "../lib/api";
import { useI18n, type Locale } from "../lib/i18n";

const router = useRouter();
const { t, locale, setLocale } = useI18n();
const error = ref("");
const busy = ref(false);
const form = reactive({
  token: "",
  admin_username: "",
  admin_password: "",
  bot_token: "",
  api_id: "",
  api_hash: "",
  access_mode: "personal",
  language: locale.value as Locale,
});

function onLanguageChange(value: string) {
  form.language = value as Locale;
  setLocale(form.language);
}

async function submit() {
  error.value = "";
  busy.value = true;
  try {
    await api.setupVerify(form.token);
    await api.setupComplete({ ...form });
    router.push("/login");
  } catch (e: any) {
    error.value = e?.message || t("setup.failed");
  } finally {
    busy.value = false;
  }
}
</script>

<template>
  <div class="grid min-h-full place-items-center p-6">
    <div class="card w-full max-w-xl space-y-4">
      <div>
        <h1 class="text-xl font-semibold">{{ t("setup.title") }}</h1>
        <p class="mt-1 text-sm text-muted">{{ t("setup.tokenHint") }}</p>
      </div>

      <details class="rounded-lg border border-slate-800 bg-panel2/50 px-3 py-2 text-sm">
        <summary class="cursor-pointer select-none text-slate-200">{{ t("setup.prepare") }}</summary>
        <ul class="mt-2 space-y-1 text-xs text-muted">
          <li>
            Bot Token:
            <a class="text-accent underline" href="https://t.me/BotFather" target="_blank" rel="noopener noreferrer">@BotFather</a>
            — {{ t("setup.botTokenHelp") }}
          </li>
          <li>
            api_id / api_hash:
            <a class="text-accent underline" href="https://my.telegram.org/apps" target="_blank" rel="noopener noreferrer">my.telegram.org/apps</a>
            — {{ t("setup.apiHelp") }}
          </li>
          <li>{{ t("setup.tokenHelp") }} <code class="rounded bg-bg px-1">/data/SETUP_TOKEN</code></li>
        </ul>
      </details>

      <div class="grid gap-3 md:grid-cols-2">
        <div class="md:col-span-2">
          <label class="label">{{ t("setup.token") }}</label>
          <input v-model="form.token" class="input" placeholder="SETUP_TOKEN" />
        </div>
        <div>
          <label class="label">{{ t("setup.adminUser") }}</label>
          <input v-model="form.admin_username" class="input" />
        </div>
        <div>
          <label class="label">{{ t("setup.adminPass") }}</label>
          <input v-model="form.admin_password" type="password" class="input" />
        </div>
        <div class="md:col-span-2">
          <label class="label">
            {{ t("setup.botToken") }}
            <a class="text-accent underline" href="https://t.me/BotFather" target="_blank" rel="noopener noreferrer">BotFather</a>
          </label>
          <input v-model="form.bot_token" class="input" placeholder="123456:ABC..." />
        </div>
        <div>
          <label class="label">
            api_id
            <a class="text-accent underline" href="https://my.telegram.org/apps" target="_blank" rel="noopener noreferrer">my.telegram.org</a>
          </label>
          <input v-model="form.api_id" class="input" />
        </div>
        <div>
          <label class="label">api_hash</label>
          <input v-model="form.api_hash" class="input" />
        </div>
        <p class="text-xs text-muted md:col-span-2">{{ t("setup.apiHint") }}</p>
        <div>
          <label class="label">{{ t("settings.language") }}</label>
          <select :value="form.language" class="input" @change="onLanguageChange(($event.target as HTMLSelectElement).value)">
            <option value="zh">中文</option>
            <option value="en">English</option>
          </select>
        </div>
        <div>
          <label class="label">{{ t("setup.accessMode") }}</label>
          <select v-model="form.access_mode" class="input">
            <option value="personal">{{ t("mode.personal") }}</option>
            <option value="allowlist">{{ t("mode.allowlist") }}</option>
            <option value="open">{{ t("mode.open") }}</option>
          </select>
        </div>
      </div>

      <p v-if="error" class="text-sm text-red-400">{{ error }}</p>
      <button class="btn-primary w-full" :disabled="busy" @click="submit">
        {{ busy ? t("setup.submitting") : t("setup.submit") }}
      </button>
    </div>
  </div>
</template>
