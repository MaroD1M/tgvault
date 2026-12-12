<script setup lang="ts">
import { onBeforeUnmount, ref, watch } from "vue";
import { api } from "../lib/api";
import { useI18n } from "../lib/i18n";
import MessageDetail from "../components/MessageDetail.vue";
import SaveSearchDialog from "../components/SaveSearchDialog.vue";
import LottiePulse from "../components/LottiePulse.vue";
import { useSavedSearches } from "../composables/useSavedSearches";

interface MsgEntity {
  type: string;
  offset: number;
  length: number;
  url?: string;
  language?: string;
  custom_emoji_id?: string;
  user_id?: number;
}

interface Msg {
  id: number;
  content_type: string;
  text: string | null;
  caption: string | null;
  date: string;
  sender_name: string | null;
  entities?: MsgEntity[];
  caption_entities?: MsgEntity[];
}

interface HighlightPart {
  text: string;
  match: boolean;
}

const { t } = useI18n();
const q = ref("");
const typeFilter = ref("all");
const items = ref<Msg[]>([]);
const loading = ref(false);
const loadingMore = ref(false);
const failed = ref(false);
const loadMoreFailed = ref(false);
const nextOffset = ref<number | null>(null);
const activeQuery = ref("");
const detailId = ref<number | null>(null);
const chatFilter = ref<number | null>(null);
const saveOpen = ref(false);
const saveBusy = ref(false);
const saveError = ref("");
const { searches, isLoading: savedLoading, create: createSaved, remove: removeSaved } =
  useSavedSearches();

const typeOptions = [
  "all",
  "text",
  "photo",
  "video",
  "animation",
  "document",
  "audio",
  "voice",
  "sticker",
  "video_note",
];

let timer: number | undefined;
let requestSeq = 0;

function typeLabel(value: string): string {
  if (value === "all") return t("search.typeAll");
  return t(`search.type_${value}`);
}

function escapeRegExp(value: string): string {
  return value.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
}

function highlightParts(text: string | null): HighlightPart[] {
  const value = text ?? "";
  const query = activeQuery.value.trim();
  if (!value || !query) return [{ text: value, match: false }];

  const re = new RegExp(escapeRegExp(query), "gi");
  const parts: HighlightPart[] = [];
  let last = 0;
  let match: RegExpExecArray | null;
  while ((match = re.exec(value)) !== null) {
    if (match[0].length === 0) {
      re.lastIndex += 1;
      continue;
    }
    if (match.index > last) {
      parts.push({ text: value.slice(last, match.index), match: false });
    }
    parts.push({ text: match[0], match: true });
    last = match.index + match[0].length;
  }
  if (last < value.length) parts.push({ text: value.slice(last), match: false });
  return parts.length ? parts : [{ text: value, match: false }];
}

function openDetail(id: number) {
  detailId.value = id;
}

function onRowClick(event: MouseEvent, id: number) {
  if ((event.target as HTMLElement | null)?.closest("a")) return;
  openDetail(id);
}

function onDetailChanged() {
  if (activeQuery.value) void run(activeQuery.value, ++requestSeq, false);
}

function resetResults() {
  items.value = [];
  loading.value = false;
  loadingMore.value = false;
  failed.value = false;
  loadMoreFailed.value = false;
  nextOffset.value = null;
  activeQuery.value = "";
}

function schedule(value: string) {
  window.clearTimeout(timer);
  const query = value.trim();
  const seq = ++requestSeq;

  if (!query) {
    resetResults();
    return;
  }

  loading.value = true;
  failed.value = false;
  loadMoreFailed.value = false;
  nextOffset.value = null;
  timer = window.setTimeout(() => void run(query, seq, false), 300);
}

async function run(query: string, seq: number, append: boolean) {
  const offset = append ? nextOffset.value ?? 0 : 0;
  try {
    const data = await api.search(query, {
      limit: 20,
      offset,
      type: typeFilter.value === "all" ? undefined : typeFilter.value,
      chatId: chatFilter.value ?? undefined,
    });
    if (seq !== requestSeq) return;
    const incoming = data.items || [];
    items.value = append ? [...items.value, ...incoming] : incoming;
    activeQuery.value = query;
    nextOffset.value = data.next_offset ?? null;
    loadMoreFailed.value = false;
  } catch {
    if (seq !== requestSeq) return;
    if (append) {
      loadMoreFailed.value = true;
    } else {
      items.value = [];
      failed.value = true;
    }
  } finally {
    if (seq === requestSeq) {
      loading.value = false;
      loadingMore.value = false;
    }
  }
}

function applySavedSearch(saved: { query: string; filters: { type?: string | null; chat_id?: number | null } }) {
  typeFilter.value = saved.filters.type || "all";
  chatFilter.value = saved.filters.chat_id ?? null;
  q.value = saved.query;
}

async function saveCurrentSearch(name: string) {
  saveBusy.value = true;
  saveError.value = "";
  try {
    await createSaved.mutateAsync({
      name,
      query: q.value.trim(),
      filters: {
        type: typeFilter.value === "all" ? undefined : typeFilter.value,
        chat_id: chatFilter.value ?? undefined,
      },
    });
    saveOpen.value = false;
  } catch (e: any) {
    saveError.value = e?.message || t("search.saveFailed");
  } finally {
    saveBusy.value = false;
  }
}

async function deleteSavedSearch(id: number) {
  if (!window.confirm(t("search.savedDeleteConfirm"))) return;
  try {
    await removeSaved.mutateAsync(id);
  } catch (e: any) {
    failed.value = true;
  }
}

function loadMore() {
  if (loading.value || loadingMore.value || nextOffset.value == null) return;
  if (!activeQuery.value) return;
  loadingMore.value = true;
  loadMoreFailed.value = false;
  void run(activeQuery.value, ++requestSeq, true);
}

watch(q, schedule);
watch(typeFilter, () => schedule(q.value));
watch(chatFilter, () => schedule(q.value));
onBeforeUnmount(() => window.clearTimeout(timer));
</script>

<template>
  <div class="flex h-full flex-col">
    <header class="flex items-center gap-2 border-b border-slate-800 bg-panel px-4 py-3">
      <h2 class="text-sm font-semibold">{{ t("search.title") }}</h2>
    </header>

    <div class="border-b border-slate-800 bg-panel px-4 py-3">
      <div class="flex flex-col gap-2 sm:flex-row sm:items-center">
        <input
          v-model="q"
          type="search"
          class="input flex-1"
          :placeholder="t('search.placeholder')"
          :aria-label="t('search.placeholder')"
          autofocus
        />
        <select
          v-model="typeFilter"
          class="input sm:max-w-48"
          :aria-label="t('search.typeLabel')"
        >
          <option v-for="value in typeOptions" :key="value" :value="value">
            {{ typeLabel(value) }}
          </option>
        </select>
        <button
          type="button"
          class="btn-ghost shrink-0"
          :disabled="!q.trim()"
          @click="saveError = ''; saveOpen = true"
        >
          {{ t("search.save") }}
        </button>
      </div>
      <div v-if="chatFilter != null" class="mt-2 flex items-center gap-2 text-xs text-muted">
        <span class="rounded-full bg-panel2 px-2 py-0.5">
          {{ t("search.chatFilter", { id: chatFilter }) }}
        </span>
        <button type="button" class="text-accent hover:underline" @click="chatFilter = null">
          {{ t("search.clearChatFilter") }}
        </button>
      </div>
      <div v-if="searches.length || savedLoading" class="mt-3 flex flex-wrap items-center gap-1.5">
        <span class="mr-1 text-xs text-muted">{{ t("search.saved") }}</span>
        <span v-if="savedLoading" class="text-xs text-muted">{{ t("common.loading") }}</span>
        <span
          v-for="saved in searches"
          :key="saved.id"
          class="inline-flex items-center overflow-hidden rounded-full border border-slate-600 text-xs text-slate-200"
        >
          <button
            type="button"
            class="px-2 py-1 hover:bg-panel2"
            @click="applySavedSearch(saved)"
          >
            {{ saved.name }}
          </button>
          <button
            type="button"
            class="border-l border-slate-700 px-2 py-1 leading-none text-muted hover:bg-red-500/10 hover:text-red-300"
            :aria-label="t('search.savedDelete')"
            :title="t('search.savedDelete')"
            @click="deleteSavedSearch(saved.id)"
          >
            ×
          </button>
        </span>
      </div>
    </div>

    <div class="flex-1 overflow-y-auto px-4 py-6">
      <div v-if="loading" class="flex items-center justify-center gap-2 text-sm text-muted">
        <LottiePulse :size="36" />
        {{ t("common.loading") }}
      </div>
      <div v-else-if="failed" class="text-center text-sm text-muted">{{ t("search.failed") }}</div>
      <div v-else-if="!q.trim()" class="mx-auto mt-16 max-w-md text-center">
        <div class="mx-auto mb-4 grid h-14 w-14 place-items-center rounded-2xl bg-panel2 text-2xl">
          🔍
        </div>
        <p class="text-sm text-muted">{{ t("search.hint") }}</p>
      </div>
      <div v-else-if="items.length === 0" class="mx-auto mt-16 max-w-md text-center">
        <p class="text-slate-200">{{ t("search.empty") }}</p>
      </div>
      <div v-else class="mx-auto max-w-2xl space-y-3">
        <article
          v-for="m in items"
          :key="m.id"
          role="button"
          tabindex="0"
          :aria-label="t('search.openDetail')"
          class="cursor-pointer rounded-2xl rounded-tl-md bg-panel px-4 py-3 transition hover:bg-panel2 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent"
          @click="onRowClick($event, m.id)"
          @keydown.enter="openDetail(m.id)"
          @keydown.space.prevent="openDetail(m.id)"
        >
          <div class="mb-2 flex items-center gap-2 text-xs text-muted">
            <span>{{ m.sender_name || t("chat.unknownSource") }}</span>
            <span>· {{ new Date(m.date).toLocaleString() }}</span>
          </div>

          <p
            v-if="m.text"
            class="whitespace-pre-wrap break-words text-sm"
          >
            <template v-for="(part, index) in highlightParts(m.text)" :key="index">
              <mark v-if="part.match" class="rounded bg-accent/30 px-0.5 text-inherit">
                {{ part.text }}
              </mark>
              <template v-else>{{ part.text }}</template>
            </template>
          </p>
          <p
            v-if="m.caption"
            class="mt-1 whitespace-pre-wrap break-words text-sm text-slate-300"
          >
            <template v-for="(part, index) in highlightParts(m.caption)" :key="index">
              <mark v-if="part.match" class="rounded bg-accent/30 px-0.5 text-inherit">
                {{ part.text }}
              </mark>
              <template v-else>{{ part.text }}</template>
            </template>
          </p>
          <p v-if="!m.text && !m.caption" class="text-sm text-muted">[{{ m.content_type }}]</p>
        </article>

        <div v-if="nextOffset != null" class="pb-4 text-center">
          <button
            type="button"
            class="btn-ghost"
            :disabled="loadingMore"
            @click="loadMore"
          >
            {{ loadingMore ? t("search.loadingMore") : t("search.loadMore") }}
          </button>
          <p v-if="loadMoreFailed" class="mt-2 text-xs text-red-300">
            {{ t("search.loadMoreFailed") }}
          </p>
        </div>
      </div>
    </div>

    <MessageDetail
      v-if="detailId !== null"
      :message-id="detailId"
      @close="detailId = null"
      @changed="onDetailChanged"
    />

    <SaveSearchDialog
      v-model:open="saveOpen"
      :default-name="q.trim()"
      :busy="saveBusy"
      :error="saveError"
      @save="saveCurrentSearch"
    />
  </div>
</template>
