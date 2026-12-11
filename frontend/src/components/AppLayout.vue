<script setup lang="ts">
import { useRouter } from "vue-router";
import { api } from "../lib/api";
import { useI18n } from "../lib/i18n";

const router = useRouter();
const { t, locale, setLocale } = useI18n();

async function logout() {
  await api.logout();
  router.push("/login");
}
</script>

<template>
  <div class="flex h-full">
    <aside class="hidden w-60 shrink-0 flex-col border-r border-slate-800 bg-panel md:flex">
      <div class="flex items-center gap-2 px-4 py-4 text-lg font-semibold">
        <span class="inline-block h-2.5 w-2.5 rounded-full bg-accent"></span>
        TGVault
      </div>
      <nav class="flex flex-1 flex-col gap-1 px-2 text-sm">
        <router-link to="/" class="nav-item">{{ t("nav.messages") }}</router-link>
        <router-link to="/search" class="nav-item">{{ t("nav.search") }}</router-link>
        <router-link to="/library" class="nav-item">{{ t("nav.library") }}</router-link>
        <router-link to="/access" class="nav-item">{{ t("nav.access") }}</router-link>
        <router-link to="/jobs" class="nav-item">{{ t("nav.jobs") }}</router-link>
        <router-link to="/settings" class="nav-item">{{ t("nav.settings") }}</router-link>
      </nav>
      <div class="mx-3 mb-2 flex items-center gap-1" :aria-label="t('nav.language')">
        <button
          class="lang-btn"
          :class="locale === 'zh' ? 'lang-active' : ''"
          @click="setLocale('zh')"
        >
          中文
        </button>
        <button
          class="lang-btn"
          :class="locale === 'en' ? 'lang-active' : ''"
          @click="setLocale('en')"
        >
          EN
        </button>
      </div>
      <button class="m-3 rounded-lg px-3 py-2 text-left text-sm text-muted hover:bg-panel2" @click="logout">
        {{ t("nav.logout") }}
      </button>
    </aside>
    <main class="min-w-0 flex-1 overflow-hidden">
      <router-view />
    </main>
  </div>
</template>

<style scoped>
.nav-item {
  @apply rounded-lg px-3 py-2 text-slate-300 hover:bg-panel2;
}
.router-link-active.nav-item {
  @apply bg-panel2 text-white;
}
.lang-btn {
  @apply flex-1 rounded-md px-2 py-1 text-xs text-muted hover:bg-panel2;
}
.lang-active {
  @apply bg-panel2 text-white;
}
</style>
