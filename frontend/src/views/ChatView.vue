<script setup lang="ts">
import { nextTick, onBeforeUnmount, onMounted, ref } from "vue";
import { api } from "../lib/api";
import { useI18n } from "../lib/i18n";
import SpoilerMedia from "../components/SpoilerMedia.vue";
import RichText from "../components/RichText.vue";
import MessageDetail from "../components/MessageDetail.vue";

interface MsgEntity {
  type: string;
  offset: number;
  length: number;
  url?: string;
  language?: string;
  custom_emoji_id?: string;
  user_id?: number;
}

interface MediaItem {
  id: number;
  kind: string;
  status: string;
  has_spoiler: boolean;
  width: number | null;
  height: number | null;
  duration: number | null;
  mime: string | null;
  has_thumb: boolean;
  url: string;
  thumb_url: string;
}

interface Msg {
  id: number;
  content_type: string;
  text: string | null;
  caption: string | null;
  date: string;
  sender_name: string | null;
  forward_kind: string;
  forward_name: string | null;
  message_link: string | null;
  media: MediaItem[];
  entities?: MsgEntity[];
  caption_entities?: MsgEntity[];
  media_group_id?: string | null;
  reply_to_message_id?: number | null;
  quote_text?: string | null;
  message_thread_id?: number | null;
  is_topic_message?: boolean;
}

const { t } = useI18n();
const PAGE_SIZE = 50;
const messages = ref<Msg[]>([]);
const loading = ref(true);
const loadingMore = ref(false);
const loadMoreFailed = ref(false);
const nextCursor = ref<number | null>(null);
const detailId = ref<number | null>(null);
const sentinel = ref<HTMLElement | null>(null);
let observer: IntersectionObserver | null = null;

async function refresh() {
  try {
    const data = await api.messages(PAGE_SIZE);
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
    const data = await api.messages(PAGE_SIZE, nextCursor.value);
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
    if (!loadMoreFailed.value) reobserve();
  }
}

function reobserve() {
  if (!observer || !sentinel.value) return;
  observer.unobserve(sentinel.value);
  observer.observe(sentinel.value);
}

function setupObserver() {
  if (observer || !sentinel.value) return;
  observer = new IntersectionObserver(
    (entries) => {
      if (entries.some((entry) => entry.isIntersecting)) void loadMore();
    },
    { rootMargin: "200px 0px" },
  );
  observer.observe(sentinel.value);
}

let socket: WebSocket | null = null;
let closed = false;

function connectWs() {
  const proto = location.protocol === "https:" ? "wss" : "ws";
  socket = new WebSocket(`${proto}://${location.host}/ws`);
  socket.onmessage = (ev) => {
    try {
      const data = JSON.parse(ev.data);
      if (data.type === "message" && data.item) {
        const idx = messages.value.findIndex((m) => m.id === data.item.id);
        if (idx >= 0) messages.value[idx] = data.item;
        else messages.value.unshift(data.item);
      }
    } catch {
      /* ignore malformed frames */
    }
  };
  socket.onclose = () => {
    if (!closed) setTimeout(connectWs, 2000);
  };
}

onMounted(async () => {
  await load();
  await nextTick();
  setupObserver();
  connectWs();
});

onBeforeUnmount(() => {
  closed = true;
  observer?.disconnect();
  observer = null;
  socket?.close();
});
</script>

<template>
  <div class="flex h-full flex-col">
    <header class="flex items-center gap-2 border-b border-slate-800 bg-panel px-4 py-3">
      <h2 class="text-sm font-semibold">{{ t("chat.title") }}</h2>
    </header>

    <div class="flex-1 overflow-y-auto px-4 py-6">
      <div v-if="loading" class="text-center text-sm text-muted">{{ t("common.loading") }}</div>
      <div v-else-if="messages.length === 0" class="mx-auto mt-16 max-w-md text-center">
        <div class="mx-auto mb-4 grid h-14 w-14 place-items-center rounded-2xl bg-panel2 text-2xl">💬</div>
        <p class="text-slate-200">{{ t("chat.emptyTitle") }}</p>
        <p class="mt-1 text-sm text-muted">{{ t("chat.emptyHint") }}</p>
      </div>
      <div v-else class="space-y-3">
        <article
          v-for="m in messages"
          :key="m.id"
          class="max-w-2xl rounded-2xl rounded-tl-md bg-panel px-4 py-3"
        >
          <div
            v-if="m.reply_to_message_id || m.is_topic_message"
            class="mb-2 flex flex-wrap items-center gap-1.5 text-xs"
          >
            <span
              v-if="m.reply_to_message_id"
              class="rounded-full bg-panel2 px-2 py-0.5 text-muted"
            >
              {{ t("chat.replyTo", { id: m.reply_to_message_id }) }}
            </span>
            <span
              v-if="m.is_topic_message"
              class="rounded-full bg-panel2 px-2 py-0.5 text-accent"
              :title="
                m.message_thread_id
                  ? t('chat.topicThread', { id: m.message_thread_id })
                  : t('chat.topic')
              "
            >
              {{ t("chat.topic") }}
            </span>
          </div>

          <blockquote
            v-if="m.quote_text"
            class="mb-2 rounded-lg border-l-2 border-accent/60 bg-panel2/50 px-3 py-1.5 text-xs text-slate-300"
            :aria-label="t('chat.quoteLabel')"
          >
            <RichText
              :text="m.quote_text"
              class="whitespace-pre-wrap break-words"
            />
          </blockquote>

          <div class="mb-2 flex items-center gap-2 text-xs text-muted">
            <span
              v-if="m.forward_name && m.forward_kind !== 'none'"
              class="rounded-full bg-panel2 px-2 py-0.5 text-accent"
            >
              {{ t("chat.forwardFrom", { name: m.forward_name }) }}
            </span>
            <span>{{ m.sender_name || t("chat.unknownSource") }}</span>
            <span>· {{ new Date(m.date).toLocaleString() }}</span>
            <button
              type="button"
              class="ml-auto rounded-md px-2 py-0.5 text-[11px] text-muted hover:bg-panel2 hover:text-slate-200"
              :aria-label="t('chat.detail')"
              @click="detailId = m.id"
            >
              {{ t("chat.detail") }}
            </button>
          </div>

          <div v-if="m.media && m.media.length" class="mb-2 flex flex-wrap gap-2">
            <SpoilerMedia
              v-for="media in m.media"
              :key="media.id"
              :id="media.id"
              :kind="media.kind"
              :status="media.status"
              :has-spoiler="media.has_spoiler"
              :width="media.width"
              :height="media.height"
              :url="media.url"
              :thumb-url="media.thumb_url"
              :has-thumb="media.has_thumb"
            />
          </div>

          <RichText
            v-if="m.text"
            :text="m.text"
            :entities="m.entities"
            class="whitespace-pre-wrap break-words text-sm"
          />
          <p v-else-if="!m.media || m.media.length === 0" class="text-sm text-muted">
            [{{ m.content_type }}]
          </p>
          <RichText
            v-if="m.caption"
            :text="m.caption"
            :entities="m.caption_entities"
            class="mt-1 whitespace-pre-wrap break-words text-sm text-slate-300"
          />
        </article>

        <div ref="sentinel" class="pb-4 pt-1 text-center">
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
      </div>
    </div>

    <MessageDetail
      v-if="detailId !== null"
      :message-id="detailId"
      @close="detailId = null"
      @changed="refresh"
    />
  </div>
</template>
