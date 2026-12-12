<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from "vue";
import { useRoute, useRouter } from "vue-router";
import { api, type Folder, type PublicMessage } from "../lib/api";
import { useI18n } from "../lib/i18n";
import MessageCard from "../components/MessageCard.vue";
import MessageDetail from "../components/MessageDetail.vue";
import LottiePulse from "../components/LottiePulse.vue";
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
const threadId = computed<number | null>(() => {
  const raw = route.query.thread;
  const value = Number(Array.isArray(raw) ? raw[0] : raw);
  return Number.isInteger(value) && value > 0 ? value : null;
});
const isChat = computed(() => route.name === "chat" || chatId.value != null);
const chatTitle = ref<string | null>(null);
const replyNotice = ref("");
let replyNoticeTimer: number | undefined;
const title = computed(() => {
  const base =
    chatTitle.value ||
    (chatId.value != null
      ? t("chat.sourceTitle", { id: chatId.value })
      : t("chat.title"));
  return threadId.value != null
    ? `${base} · ${t("chat.topicThread", { id: threadId.value })}`
    : base;
});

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
const bulkMode = ref(false);
const selectedIds = ref<number[]>([]);
const bulkFolders = ref<Folder[]>([]);
const bulkTag = ref("");
const bulkFolderId = ref<number | null>(null);
const bulkBusy = ref(false);
const bulkNotice = ref("");
let atTop = true;

async function fetchPage(cursor?: number | null) {
  return api.messages(PAGE_SIZE, cursor ?? null, chatId.value, threadId.value);
}

async function onReply(payload: { chatId: number; tgId: number }) {
  try {
    const found = await api.lookupMessage(payload.chatId, payload.tgId);
    detailId.value = found.id;
  } catch {
    window.clearTimeout(replyNoticeTimer);
    replyNotice.value = t("chat.replyMissing");
    replyNoticeTimer = window.setTimeout(() => (replyNotice.value = ""), 3000);
  }
}

function onTopic(payload: { chatId: number; threadId: number }) {
  void router.push({
    name: "chat",
    params: { id: payload.chatId },
    query: { thread: String(payload.threadId) },
  });
}

function clearTopic() {
  if (chatId.value == null) return;
  void router.push({ name: "chat", params: { id: chatId.value }, query: {} });
}

function setBulkNotice(value: string) {
  bulkNotice.value = value;
  window.setTimeout(() => {
    if (bulkNotice.value === value) bulkNotice.value = "";
  }, 3200);
}

async function toggleBulkMode() {
  bulkMode.value = !bulkMode.value;
  selectedIds.value = [];
  bulkNotice.value = "";
  if (bulkMode.value && bulkFolders.value.length === 0) {
    try {
      bulkFolders.value = (await api.listFolders()).items || [];
    } catch {
      bulkFolders.value = [];
    }
  }
}

function toggleSelected(id: number) {
  selectedIds.value = selectedIds.value.includes(id)
    ? selectedIds.value.filter((value) => value !== id)
    : [...selectedIds.value, id];
}

function selectAllVisible() {
  selectedIds.value = messages.value.map((message) => message.id);
}

function clearSelection() {
  selectedIds.value = [];
}

async function bulkFavorite() {
  if (!selectedIds.value.length || bulkBusy.value) return;
  bulkBusy.value = true;
  try {
    const res = await api.bulkFavorite(selectedIds.value, true);
    setBulkNotice(t("chat.bulkFavoriteDone", { count: res.changed }));
    await refresh();
  } catch (error: any) {
    setBulkNotice(error?.message || t("common.failed"));
  } finally {
    bulkBusy.value = false;
  }
}

async function bulkAddTag() {
  const tag = bulkTag.value.trim();
  if (!tag || !selectedIds.value.length || bulkBusy.value) return;
  bulkBusy.value = true;
  try {
    const res = await api.bulkTag(selectedIds.value, tag);
    bulkTag.value = "";
    setBulkNotice(t("chat.bulkTagDone", { count: res.added }));
    await refresh();
  } catch (error: any) {
    setBulkNotice(error?.message || t("common.failed"));
  } finally {
    bulkBusy.value = false;
  }
}

async function bulkAddFolder() {
  if (bulkFolderId.value == null || !selectedIds.value.length || bulkBusy.value) return;
  bulkBusy.value = true;
  try {
    const res = await api.bulkFolder(selectedIds.value, bulkFolderId.value);
    setBulkNotice(t("chat.bulkFolderDone", { count: res.added }));
  } catch (error: any) {
    setBulkNotice(error?.message || t("common.failed"));
  } finally {
    bulkBusy.value = false;
  }
}

async function bulkExport() {
  if (!selectedIds.value.length || bulkBusy.value) return;
  bulkBusy.value = true;
  try {
    const blob = await api.bulkExport(selectedIds.value, "json");
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    const stamp = new Date().toISOString().slice(0, 19).replace(/[:T]/g, "-");
    link.href = url;
    link.download = `tgvault-selected-${stamp}.json`;
    document.body.appendChild(link);
    link.click();
    link.remove();
    URL.revokeObjectURL(url);
    setBulkNotice(t("chat.bulkExported", { count: selectedIds.value.length }));
  } catch (error: any) {
    setBulkNotice(error?.message || t("common.failed"));
  } finally {
    bulkBusy.value = false;
  }
}

async function bulkDelete() {
  if (!selectedIds.value.length || bulkBusy.value) return;
  if (!window.confirm(t("chat.bulkDeleteConfirm", { count: selectedIds.value.length }))) return;
  bulkBusy.value = true;
  try {
    const res = await api.bulkDelete(selectedIds.value);
    selectedIds.value = [];
    setBulkNotice(t("chat.bulkDeleteDone", { count: res.deleted }));
    await refresh();
  } catch (error: any) {
    setBulkNotice(error?.message || t("common.failed"));
  } finally {
    bulkBusy.value = false;
  }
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

function onDeleted() {
  detailId.value = null;
  void refresh();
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
  selectedIds.value = [];
  bulkNotice.value = "";
  await load();
}

watch(
  () => [chatId.value, threadId.value] as const,
  () => {
    void loadChatTitle(chatId.value);
    void resetAndLoad();
  },
);

onMounted(async () => {
  await nextTick();
  void loadChatTitle(chatId.value);
  await load();
  connectWs();
});

onBeforeUnmount(() => {
  closed = true;
  window.clearTimeout(liveTimer);
  window.clearTimeout(replyNoticeTimer);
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
      <h2 class="min-w-0 truncate text-sm font-semibold">{{ title }}</h2>
      <button
        v-if="messages.length"
        type="button"
        class="ml-auto rounded-md px-2 py-1 text-xs text-muted hover:bg-panel2 hover:text-slate-200"
        :aria-label="t('chat.bulk')"
        @click="toggleBulkMode"
      >
        {{ bulkMode ? t("chat.bulkCancel") : t("chat.bulk") }}
      </button>
      <button
        v-if="threadId != null"
        type="button"
        class="rounded-md px-2 py-1 text-xs text-muted hover:bg-panel2 hover:text-slate-200"
        :aria-label="t('chat.clearTopic')"
        @click="clearTopic"
      >
        {{ t("chat.clearTopic") }}
      </button>
    </header>
    <p
      v-if="replyNotice"
      class="border-b border-slate-800 bg-panel px-4 py-2 text-xs text-amber-300"
      aria-live="polite"
    >
      {{ replyNotice }}
    </p>

    <div v-if="bulkMode" class="space-y-2 border-b border-slate-800 bg-panel2 px-4 py-2">
      <div class="flex flex-wrap items-center gap-2 text-xs">
        <span class="text-slate-200">{{ t("chat.bulkSelected", { count: selectedIds.length }) }}</span>
        <button type="button" class="text-accent hover:underline" @click="selectAllVisible">
          {{ t("chat.bulkSelectAll") }}
        </button>
        <button type="button" class="text-muted hover:underline" @click="clearSelection">
          {{ t("chat.bulkClear") }}
        </button>
      </div>
      <div class="flex flex-wrap items-center gap-2">
        <button type="button" class="btn-ghost whitespace-nowrap px-2 py-1 text-xs" :disabled="bulkBusy || !selectedIds.length" @click="bulkFavorite">
          {{ t("chat.bulkFavorite") }}
        </button>
        <div class="flex items-center gap-1">
          <input v-model="bulkTag" class="input h-8 max-w-36 text-xs" :placeholder="t('chat.bulkTagPlaceholder')" />
          <button type="button" class="btn-ghost whitespace-nowrap px-2 py-1 text-xs" :disabled="bulkBusy || !selectedIds.length || !bulkTag.trim()" @click="bulkAddTag">
            {{ t("chat.bulkAddTag") }}
          </button>
        </div>
        <div class="flex items-center gap-1">
          <select v-model.number="bulkFolderId" class="input h-8 max-w-44 text-xs">
            <option :value="null">{{ t("detail.selectFolder") }}</option>
            <option v-for="folder in bulkFolders" :key="folder.id" :value="folder.id">{{ folder.name }}</option>
          </select>
          <button type="button" class="btn-ghost whitespace-nowrap px-2 py-1 text-xs" :disabled="bulkBusy || !selectedIds.length || bulkFolderId == null" @click="bulkAddFolder">
            {{ t("chat.bulkAddFolder") }}
          </button>
        </div>
        <button type="button" class="btn-ghost whitespace-nowrap px-2 py-1 text-xs" :disabled="bulkBusy || !selectedIds.length" @click="bulkExport">
          {{ t("chat.bulkExport") }}
        </button>
        <button type="button" class="whitespace-nowrap rounded-lg border border-red-800 px-2 py-1 text-xs text-red-300 hover:bg-red-500/10" :disabled="bulkBusy || !selectedIds.length" @click="bulkDelete">
          {{ t("chat.bulkDelete") }}
        </button>
      </div>
      <p v-if="bulkNotice" class="text-xs text-amber-300" aria-live="polite">{{ bulkNotice }}</p>
    </div>

    <div v-if="loading" class="flex flex-1 items-center justify-center gap-2 px-4 py-6 text-sm text-muted">
      <LottiePulse :size="36" />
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
          :size-dependencies="[item.text, item.caption, item.media?.length, bulkMode]"
        >
          <div class="pb-3">
            <MessageCard
              :message="item"
              :selectable="bulkMode"
              :selected="selectedIds.includes(item.id)"
              @open="detailId = $event"
              @reply="onReply"
              @topic="onTopic"
              @select="toggleSelected"
            />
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
      @deleted="onDeleted"
    />
  </div>
</template>
