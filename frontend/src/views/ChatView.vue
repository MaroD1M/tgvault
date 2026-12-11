<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from "vue";
import { useRoute, useRouter } from "vue-router";
import { api, type PublicMessage } from "../lib/api";
import { useI18n } from "../lib/i18n";
import MessageCard from "../components/MessageCard.vue";
import MessageDetail from "../components/MessageDetail.vue";
import { DynamicScroller, DynamicScrollerItem } from "vue-virtual-scroller";
import "vue-virtual-scroller/dist/vue-virtual-scroller.css";

type Msg = PublicMessage;

const { t } = useI18n();
const route = useRoute();
const router = useRouter();
const PAGE_SIZE = 50;

const chatId = computed<number | null>(() => {
  const raw = route.params.id;
  const value = Number(Array.isArray(raw) ? raw[0] : raw);
  return Number.isInteger(value) && value > 0 ? value : null;
});
const isChat = computed(() => route.name === "chat" || chatId.value != null);
const chatTitle = ref<string | null>(null);
const title = computed(
  () =>
    chatTitle.value ||
    (chatId.value != null
      ? t("chat.sourceTitle", { id: chatId.value })
      : t("chat.title")),
);

async function loadChatTitle(id: number | null) {
  if (id == null) {
    chatTitle.value = null;
    return;
  }
  try {
    const items = (await api.listChats(200)).items;
    chatTitle.value = items.find((chat) => chat.tg_chat_id === id)?.title ?? null;
  } catch {
    chatTitle.value = null;
  }
}

const messages = ref<Msg[]>([]);
const loading = ref(true);
const loadingMore = ref(false);
const loadMoreFailed = ref(false);
const nextCursor = ref<number | null>(null);
const detailId = ref<number | null>(null);
const scrollerRef = ref<any>(null);
let atTop = true;

async function fetchPage(cursor?: number | null) {
  return api.messages(PAGE_SIZE, cursor ?? null, chatId.value);
}

async function refresh() {
  try {
    const data = await fetchPage();
    messages.value = data.items || [];
    nextCursor.value = data.next_cursor ?? null;
    loadMoreFailed.value = false;
  } catch {
    /* keep existing list on refresh failure */
  }
}

async function load() {
  loading.value = true;
  try {
    await refresh();
  } finally {
    loading.value = false;
  }
}

async function loadMore() {
  if (loading.value || loadingMore.value || nextCursor.value == null) return;
  loadingMore.value = true;
  loadMoreFailed.value = false;
  try {
    const data = await fetchPage(nextCursor.value);
    const seen = new Set(messages.value.map((m) => m.id));
    for (const item of data.items || []) {
      if (!seen.has(item.id)) {
        seen.add(item.id);
        messages.value.push(item);
      }
    }
    nextCursor.value = data.next_cursor ?? null;
  } catch {
    loadMoreFailed.value = true;
  } finally {
    loadingMore.value = false;
  }
}

function onScroll(event: Event) {
  const el = event.currentTarget as HTMLElement;
  atTop = el.scrollTop <= 8;
  if (el.scrollHeight - el.scrollTop - el.clientHeight < 240) void loadMore();
}

function keepAtTop(wasAtTop: boolean) {
  if (!wasAtTop) return;
  void nextTick(() => scrollerRef.value?.scrollToPosition?.(0));
}

function goBack() {
  if (window.history.length > 1) router.back();
  else void router.push("/");
}

let socket: WebSocket | null = null;
let closed = false;
let liveTimer: number | undefined;

function mergeLatest() {
  if (chatId.value == null) return;
  void (async () => {
    try {
      const data = await fetchPage();
      const wasAtTop = atTop;
      const merged = new Map(messages.value.map((m) => [m.id, m]));
      for (const item of data.items || []) merged.set(item.id, item);
      messages.value = [...merged.values()].sort((a, b) => b.id - a.id);
      keepAtTop(wasAtTop);
    } catch {
      /* ignore transient refresh failures */
    }
  })();
}

function scheduleLiveRefresh() {
  window.clearTimeout(liveTimer);
  liveTimer = window.setTimeout(mergeLatest, 350);
}

function connectWs() {
  const proto = location.protocol === "https:" ? "wss" : "ws";
  socket = new WebSocket(`${proto}://${location.host}/ws`);
  socket.onmessage = (ev) => {
    try {
      const data = JSON.parse(ev.data);
      if (data.type !== "message" || !data.item) return;
      if (chatId.value != null) {
        scheduleLiveRefresh();
        return;
      }
      const wasAtTop = atTop;
      const idx = messages.value.findIndex((m) => m.id === data.item.id);
      if (idx >= 0) messages.value[idx] = data.item;
      else {
        messages.value.unshift(data.item);
        keepAtTop(wasAtTop);
      }
    } catch {
      /* ignore malformed frames */
    }
  };
  socket.onclose = () => {
    if (!closed) setTimeout(connectWs, 2000);
  };
}

async function resetAndLoad() {
  detailId.value = null;
  messages.value = [];
  nextCursor.value = null;
  loadMoreFailed.value = false;
  atTop = true;
  await load();
}

watch(chatId, () => {
  void loadChatTitle(chatId.value);
  void resetAndLoad();
});

onMounted(async () => {
  await nextTick();
  void loadChatTitle(chatId.value);
  await load();
  connectWs();
});

onBeforeUnmount(() => {
  closed = true;
  window.clearTimeout(liveTimer);
  socket?.close();
});
</script>

<template>
  <div class="flex h-full flex-col">
    <header class="flex items-center gap-2 border-b border-slate-800 bg-panel px-4 py-3">
      <button
        v-if="isChat"
        type="button"
        class="rounded-md px-2 py-1 text-sm text-muted hover:bg-panel2 hover:text-slate-200"
        :aria-label="t('chat.back')"
        @click="goBack"
      >
        ←
      </button>
      <h2 class="text-sm font-semibold">{{ title }}</h2>
    </header>

    <div v-if="loading" class="flex-1 px-4 py-6 text-center text-sm text-muted">
      {{ t("common.loading") }}
    </div>
    <div v-else-if="messages.length === 0" class="flex-1 px-4 py-6">
      <div class="mx-auto mt-16 max-w-md text-center">
        <div class="mx-auto mb-4 grid h-14 w-14 place-items-center rounded-2xl bg-panel2 text-2xl">
          💬
        </div>
        <p class="text-slate-200">{{ t("chat.emptyTitle") }}</p>
        <p class="mt-1 text-sm text-muted">{{ t("chat.emptyHint") }}</p>
      </div>
    </div>
    <DynamicScroller
      v-else
      ref="scrollerRef"
      class="min-h-0 flex-1 px-4 py-6"
      :items="messages"
      :min-item-size="72"
      key-field="id"
      shift
      @scroll="onScroll"
    >
      <template #default="{ item, active }">
        <DynamicScrollerItem
          :item="item"
          :active="active"
          :size-dependencies="[item.text, item.caption, item.media?.length]"
        >
          <div class="pb-3">
            <MessageCard :message="item" @open="detailId = $event" />
          </div>
        </DynamicScrollerItem>
      </template>
      <template #after>
        <div class="pb-4 pt-1 text-center">
          <button
            v-if="nextCursor != null"
            type="button"
            class="btn-ghost"
            :disabled="loadingMore"
            @click="loadMore"
          >
            {{ loadingMore ? t("chat.loadingMore") : t("chat.loadMore") }}
          </button>
          <p v-if="loadMoreFailed" class="mt-2 text-xs text-red-300">
            {{ t("chat.loadMoreFailed") }}
          </p>
          <p
            v-else-if="nextCursor == null && messages.length >= PAGE_SIZE"
            class="text-xs text-muted"
          >
            {{ t("chat.allLoaded") }}
          </p>
        </div>
      </template>
    </DynamicScroller>

    <MessageDetail
      v-if="detailId !== null"
      :message-id="detailId"
      @close="detailId = null"
      @changed="refresh"
    />
  </div>
</template>
