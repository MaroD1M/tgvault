<script setup lang="ts">
import { onMounted, ref } from "vue";
import { useRouter } from "vue-router";
import { api, type SourceChat } from "../lib/api";
import { useI18n } from "../lib/i18n";

const router = useRouter();
const { t, locale, setLocale } = useI18n();
const chats = ref<SourceChat[]>([]);

async function loadChats() {
  try {
    chats.value = (await api.listChats()).items;
  } catch {
    /* sidebar chats are optional */
  }
}

onMounted(loadChats);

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
      <nav class="flex flex-1 flex-col gap-1 overflow-y-auto px-2 text-sm">
        <router-link to="/" class="nav-item">{{ t("nav.messages") }}</router-link>
        <router-link to="/search" class="nav-item">{{ t("nav.search") }}</router-link>
        <router-link to="/library" class="nav-item">{{ t("nav.library") }}</router-link>
        <router-link to="/access" class="nav-item">{{ t("nav.access") }}</router-link>
        <router-link to="/jobs" class="nav-item">{{ t("nav.jobs") }}</router-link>
        <router-link to="/settings" class="nav-item">{{ t("nav.settings") }}</router-link>
        <div v-if="chats.length" class="mt-3 border-t border-slate-800 pt-3">
          <p class="px-3 pb-1 text-xs font-medium text-muted">{{ t("nav.sources") }}</p>
          <router-link
            v-for="chat in chats"
            :key="chat.tg_chat_id"
            :to="`/chat/${chat.tg_chat_id}`"
            class="nav-item flex items-center justify-between gap-2"
          >
            <span class="truncate">{{ chat.title }}</span>
            <span class="shrink-0 text-xs text-muted">{{ chat.message_count }}</span>
          </router-link>
        </div>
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
