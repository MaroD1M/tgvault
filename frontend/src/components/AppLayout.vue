<script setup lang="ts">
import { nextTick, onBeforeUnmount, ref, watch } from "vue";
import { useRoute } from "vue-router";
import { useI18n } from "../lib/i18n";
import SidebarNav from "./SidebarNav.vue";

const route = useRoute();
const { t } = useI18n();
const mobileOpen = ref(false);
const menuButton = ref<HTMLButtonElement | null>(null);
const mobilePanel = ref<HTMLElement | null>(null);

onBeforeUnmount(() => {
  document.body.style.overflow = "";
});

watch(
  () => route.fullPath,
  () => {
    mobileOpen.value = false;
  },
);

watch(mobileOpen, async (open) => {
  document.body.style.overflow = open ? "hidden" : "";
  if (open) {
    await nextTick();
    mobilePanel.value?.focus();
  } else {
    menuButton.value?.focus();
  }
});
</script>

<template>
  <div class="flex h-full flex-col md:flex-row">
    <header class="flex items-center gap-2 border-b border-slate-800 bg-panel px-4 py-3 md:hidden">
      <button
        ref="menuButton"
        type="button"
        class="rounded-lg p-2 text-muted hover:bg-panel2 hover:text-slate-200"
        :aria-label="t('nav.openMenu')"
        :aria-expanded="mobileOpen"
        aria-controls="mobile-nav"
        @click="mobileOpen = true"
      >
        <svg viewBox="0 0 24 24" class="h-5 w-5" fill="none" stroke="currentColor" stroke-width="2">
          <path d="M4 7h16M4 12h16M4 17h16" stroke-linecap="round" />
        </svg>
      </button>
      <span class="inline-block h-2.5 w-2.5 rounded-full bg-accent"></span>
      <span class="text-sm font-semibold">TGVault</span>
    </header>

    <aside class="hidden w-60 shrink-0 border-r border-slate-800 bg-panel md:block">
      <SidebarNav />
    </aside>

    <div v-if="mobileOpen" class="fixed inset-0 z-50 md:hidden" role="presentation">
      <button
        type="button"
        class="absolute inset-0 bg-black/60"
        :aria-label="t('nav.closeMenu')"
        @click="mobileOpen = false"
      />
      <aside
        id="mobile-nav"
        ref="mobilePanel"
        tabindex="-1"
        class="relative h-full w-72 max-w-[85vw] border-r border-slate-800 bg-panel shadow-2xl outline-none"
        role="dialog"
        aria-modal="true"
        :aria-label="t('nav.menu')"
        @keydown.esc="mobileOpen = false"
      >
        <button
          type="button"
          class="absolute right-2 top-2 z-10 rounded-md p-2 text-muted hover:bg-panel2 hover:text-slate-200"
          :aria-label="t('nav.closeMenu')"
          @click="mobileOpen = false"
        >
          ✕
        </button>
        <SidebarNav @navigate="mobileOpen = false" />
      </aside>
    </div>

    <main class="min-h-0 min-w-0 flex-1 overflow-hidden">
      <router-view />
    </main>
  </div>
</template>
