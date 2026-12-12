<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref } from "vue";
import { api, type Folder, type Reminder, type Tag } from "../lib/api";
import { useI18n } from "../lib/i18n";
import RichText from "./RichText.vue";
import SpoilerMedia from "./SpoilerMedia.vue";
import ShareLinkPanel from "./ShareLinkPanel.vue";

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

interface Detail {
  id: number;
  tg_chat_id: number | null;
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
  tags: Tag[];
  is_favorite: boolean;
  note: string | null;
}

const props = withDefaults(
  defineProps<{ messageId: number; variant?: "modal" | "page" }>(),
  { variant: "modal" },
);
const isPage = computed(() => props.variant === "page");
const emit = defineEmits<{
  (e: "open"): void;
  (e: "close"): void;
  (e: "changed"): void;
  (e: "deleted"): void;
}>();

const { t } = useI18n();

const panel = ref<HTMLElement | null>(null);
const detail = ref<Detail | null>(null);
const loading = ref(true);
const loadFailed = ref(false);

const currentTags = ref<Tag[]>([]);
const tagDraft = ref("");
const noteDraft = ref("");
const folders = ref<Folder[]>([]);
const foldersReady = ref(false);
const selectedFolderId = ref<number | null>(null);

const reminders = ref<Reminder[]>([]);
const revisions = ref<any[]>([]);
const reminderDraft = ref("");
const savingReminder = ref(false);
const deletingReminderId = ref<number | null>(null);

const savingFavorite = ref(false);
const savingTags = ref(false);
const savingNote = ref(false);
const addingFolder = ref(false);
const deleting = ref(false);

const notice = ref("");
const noticeType = ref<"ok" | "error">("ok");
let noticeTimer: number | undefined;

function showNotice(message: string, type: "ok" | "error" = "ok") {
  notice.value = message;
  noticeType.value = type;
  window.clearTimeout(noticeTimer);
  noticeTimer = window.setTimeout(() => (notice.value = ""), 3200);
}

async function loadDetail() {
  loading.value = true;
  loadFailed.value = false;
  try {
    const data = (await api.getMessage(props.messageId)) as Detail;
    detail.value = data;
    currentTags.value = [...(data.tags ?? [])];
    noteDraft.value = data.note ?? "";
    try {
      revisions.value = (await api.getMessageRevisions(props.messageId)).items || [];
    } catch {
      revisions.value = [];
    }
  } catch {
    loadFailed.value = true;
  } finally {
    loading.value = false;
  }
}

async function loadFolders() {
  try {
    const data = await api.listFolders();
    folders.value = data.items || [];
  } catch {
    folders.value = [];
  } finally {
    foldersReady.value = true;
  }
}

async function loadReminders() {
  try {
    const data = await api.listReminders("pending", 200);
    reminders.value = (data.items || []).filter(
      (item) => item.message_id === props.messageId,
    );
  } catch {
    reminders.value = [];
  }
}

function localInputToIso(value: string): string | null {
  if (!value) return null;
  const parsed = new Date(value);
  if (Number.isNaN(parsed.getTime())) return null;
  return parsed.toISOString();
}

async function saveReminder() {
  if (savingReminder.value) return;
  const iso = localInputToIso(reminderDraft.value);
  if (!iso) return;
  savingReminder.value = true;
  try {
    await api.createReminder(props.messageId, iso);
    reminderDraft.value = "";
    await loadReminders();
    showNotice(t("detail.reminderSaved"));
    emit("changed");
  } catch (error) {
    showNotice((error as Error).message || t("detail.saveFailed"), "error");
  } finally {
    savingReminder.value = false;
  }
}

async function removeReminder(id: number) {
  if (deletingReminderId.value != null) return;
  deletingReminderId.value = id;
  try {
    await api.deleteReminder(id);
    await loadReminders();
    showNotice(t("detail.reminderDeleted"));
    emit("changed");
  } catch (error) {
    showNotice((error as Error).message || t("detail.saveFailed"), "error");
  } finally {
    deletingReminderId.value = null;
  }
}

async function toggleFavorite() {
  if (!detail.value || savingFavorite.value) return;
  savingFavorite.value = true;
  try {
    const res = await api.toggleFavorite(props.messageId);
    detail.value.is_favorite = !!res.is_favorite;
    showNotice(t("detail.favoriteSaved"));
    emit("changed");
  } catch {
    showNotice(t("detail.saveFailed"), "error");
  } finally {
    savingFavorite.value = false;
  }
}

function normalizeTagName(value: string): string {
  return value.trim().replace(/^#+/, "").trim();
}

function addTag() {
  const name = normalizeTagName(tagDraft.value);
  if (!name) return;
  const exists = currentTags.value.some(
    (tag) => tag.name.toLowerCase() === name.toLowerCase(),
  );
  if (!exists) currentTags.value.push({ id: 0, name, color: null });
  tagDraft.value = "";
}

function removeTag(index: number) {
  currentTags.value.splice(index, 1);
}

async function saveTags() {
  if (savingTags.value) return;
  savingTags.value = true;
  try {
    const res = await api.setMessageTags(
      props.messageId,
      currentTags.value.map((tag) => tag.name),
    );
    currentTags.value = [...(res.tags ?? [])];
    showNotice(t("detail.tagsSaved"));
    emit("changed");
  } catch {
    showNotice(t("detail.saveFailed"), "error");
  } finally {
    savingTags.value = false;
  }
}

async function saveNote() {
  if (savingNote.value) return;
  savingNote.value = true;
  try {
    const res = await api.setNote(props.messageId, noteDraft.value);
    const note = (res.note ?? null) as string | null;
    if (detail.value) detail.value.note = note;
    noteDraft.value = note ?? "";
    showNotice(t("detail.noteSaved"));
    emit("changed");
  } catch {
    showNotice(t("detail.saveFailed"), "error");
  } finally {
    savingNote.value = false;
  }
}

async function allowSource() {
  try {
    const res = await api.allowMessageSource(props.messageId);
    showNotice(t("detail.allowSourceSaved", { target: res.title || res.tg_id }));
  } catch (error) {
    showNotice((error as Error).message || t("detail.saveFailed"), "error");
  }
}

async function removeMessage() {
  if (deleting.value) return;
  if (!window.confirm(t("detail.deleteConfirm"))) return;
  deleting.value = true;
  try {
    await api.deleteMessage(props.messageId);
    showNotice(t("detail.deleted"));
    emit("deleted");
  } catch (error) {
    showNotice((error as Error).message || t("detail.saveFailed"), "error");
  } finally {
    deleting.value = false;
  }
}

async function addToFolder() {
  if (selectedFolderId.value == null || addingFolder.value) return;
  addingFolder.value = true;
  try {
    const res = await api.addToFolder(selectedFolderId.value, [props.messageId]);
    showNotice(t("detail.folderAdded", { count: res.added ?? 0 }));
    emit("changed");
  } catch {
    showNotice(t("detail.saveFailed"), "error");
  } finally {
    addingFolder.value = false;
  }
}

function close() {
  emit("close");
}

function onBackdrop() {
  if (!isPage.value) close();
}

function onKeydown(event: KeyboardEvent) {
  if (document.querySelector("[data-media-lightbox]")) return;
  if (event.key === "Escape") {
    event.preventDefault();
    close();
    return;
  }
  if (event.key === "Tab" && panel.value && !isPage.value) {
    const focusable = panel.value.querySelectorAll<HTMLElement>(
      'a[href], button:not([disabled]), textarea, input, select, [tabindex]:not([tabindex="-1"])',
    );
    if (focusable.length === 0) {
      event.preventDefault();
      panel.value.focus();
      return;
    }
    const first = focusable[0];
    const last = focusable[focusable.length - 1];
    const active = document.activeElement as HTMLElement | null;
    if (event.shiftKey) {
      if (active === first || !panel.value.contains(active)) {
        event.preventDefault();
        last.focus();
      }
    } else if (active === last) {
      event.preventDefault();
      first.focus();
    }
  }
}

onMounted(async () => {
  document.addEventListener("keydown", onKeydown);
  emit("open");
  await nextTick();
  panel.value?.focus();
  await Promise.all([loadDetail(), loadFolders(), loadReminders()]);
});

onBeforeUnmount(() => {
  document.removeEventListener("keydown", onKeydown);
  window.clearTimeout(noticeTimer);
});
</script>

<template>
  <Teleport to="body" :disabled="isPage">
    <div
      class="flex"
      :class="
        isPage
          ? 'h-full w-full'
          : 'fixed inset-0 z-50 items-center justify-center bg-black/60 p-3 sm:p-6'
      "
      @click.self="onBackdrop"
    >
      <div
        ref="panel"
        role="dialog"
        :aria-modal="isPage ? undefined : 'true'"
        :aria-label="t('detail.title')"
        tabindex="-1"
        class="flex w-full flex-col overflow-hidden bg-panel outline-none"
        :class="
          isPage
            ? 'h-full max-h-none max-w-none rounded-none border-0 shadow-none'
            : 'max-h-[90vh] max-w-2xl rounded-2xl border border-slate-700 shadow-2xl'
        "
      >
        <header class="flex items-center justify-between border-b border-slate-800 px-4 py-3">
          <h2 class="text-sm font-semibold">{{ t("detail.title") }}</h2>
          <button
            type="button"
            class="rounded-md px-2 py-1 text-sm text-muted hover:bg-panel2 hover:text-slate-200"
            :aria-label="isPage ? t('detail.back') : t('common.close')"
            @click="close"
          >
            {{ isPage ? "←" : "✕" }}
          </button>
        </header>

        <div class="flex-1 overflow-y-auto px-4 py-4">
          <div v-if="loading" class="py-10 text-center text-sm text-muted">
            {{ t("common.loading") }}
          </div>

          <div v-else-if="loadFailed || !detail" class="py-10 text-center text-sm">
            <p class="text-muted">{{ t("detail.loadFailed") }}</p>
            <button type="button" class="btn-ghost mt-3" @click="loadDetail">
              {{ t("common.retry") }}
            </button>
          </div>

          <template v-else>
            <div class="mb-2 flex flex-wrap items-center gap-2 text-xs text-muted">
              <span
                v-if="detail.forward_name && detail.forward_kind !== 'none'"
                class="rounded-full bg-panel2 px-2 py-0.5 text-accent"
              >
                {{ t("chat.forwardFrom", { name: detail.forward_name }) }}
              </span>
              <span>{{ detail.sender_name || t("chat.unknownSource") }}</span>
              <span>· {{ new Date(detail.date).toLocaleString() }}</span>
            </div>

            <div class="mb-3 flex flex-wrap items-center gap-3">
              <a
                v-if="detail.message_link"
                :href="detail.message_link"
                target="_blank"
                rel="noopener noreferrer"
                class="text-xs text-accent underline decoration-accent/40 underline-offset-2"
              >
                {{ t("detail.sourceLink") }}
              </a>
              <button
                v-if="detail.tg_chat_id != null"
                type="button"
                class="text-xs text-muted hover:text-emerald-300"
                @click="allowSource"
              >
                {{ t("detail.allowSource") }}
              </button>
            </div>

            <blockquote
              v-if="detail.quote_text"
              class="mb-3 rounded-lg border-l-2 border-accent/60 bg-panel2/50 px-3 py-1.5 text-xs text-slate-300"
            >
              <RichText :text="detail.quote_text" class="whitespace-pre-wrap break-words" />
            </blockquote>

            <div
              v-if="detail.media && detail.media.length"
              class="mb-3"
              :class="detail.media.length > 1 ? 'grid grid-cols-2 gap-2' : 'flex flex-wrap gap-2'"
            >
              <SpoilerMedia
                v-for="media in detail.media"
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
              v-if="detail.text"
              :text="detail.text"
              :entities="detail.entities"
              class="whitespace-pre-wrap break-words text-sm"
            />
            <p
              v-else-if="!detail.media || detail.media.length === 0"
              class="text-sm text-muted"
            >
              [{{ detail.content_type }}]
            </p>
            <RichText
              v-if="detail.caption"
              :text="detail.caption"
              :entities="detail.caption_entities"
              class="mt-1 whitespace-pre-wrap break-words text-sm text-slate-300"
            />

            <p
              v-if="notice"
              class="mt-3 rounded-lg px-3 py-2 text-xs"
              :class="noticeType === 'error' ? 'bg-red-500/15 text-red-300' : 'bg-emerald-500/15 text-emerald-300'"
              aria-live="polite"
            >
              {{ notice }}
            </p>

            <div class="mt-5 space-y-5 border-t border-slate-800 pt-4">
              <section>
                <button
                  type="button"
                  class="btn"
                  :class="detail.is_favorite ? 'bg-yellow-500/15 text-yellow-300' : 'btn-ghost'"
                  :disabled="savingFavorite"
                  :aria-pressed="detail.is_favorite"
                  @click="toggleFavorite"
                >
                  <span aria-hidden="true">{{ detail.is_favorite ? "★" : "☆" }}</span>
                  {{ detail.is_favorite ? t("detail.unfavorite") : t("detail.favorite") }}
                </button>
              </section>

              <section>
                <div class="label">{{ t("detail.reminders") }}</div>
                <div v-if="reminders.length" class="mb-2 space-y-1.5">
                  <div
                    v-for="reminder in reminders"
                    :key="reminder.id"
                    class="flex items-center justify-between gap-2 rounded-lg border border-slate-700 bg-panel2 px-2.5 py-1.5 text-xs"
                  >
                    <span class="text-slate-200">
                      {{ new Date(reminder.remind_at).toLocaleString() }}
                    </span>
                    <button
                      type="button"
                      class="text-muted hover:text-red-300"
                      :disabled="deletingReminderId === reminder.id"
                      @click="removeReminder(reminder.id)"
                    >
                      {{ t("common.delete") }}
                    </button>
                  </div>
                </div>
                <div v-else class="mb-2 text-xs text-muted">
                  {{ t("detail.noReminders") }}
                </div>
                <div class="flex flex-wrap items-center gap-2">
                  <input
                    v-model="reminderDraft"
                    type="datetime-local"
                    class="input max-w-xs"
                    :aria-label="t('detail.reminders')"
                  />
                  <button
                    type="button"
                    class="btn-primary"
                    :disabled="!reminderDraft || savingReminder"
                    @click="saveReminder"
                  >
                    {{ savingReminder ? t("common.saving") : t("detail.saveReminder") }}
                  </button>
                </div>
                <p class="mt-2 text-xs text-muted">{{ t("detail.reminderHint") }}</p>
              </section>

              <section>
                <div class="label">{{ t("detail.tags") }}</div>
                <div v-if="currentTags.length" class="mb-2 flex flex-wrap gap-1.5">
                  <span
                    v-for="(tag, index) in currentTags"
                    :key="`${tag.name}-${index}`"
                    class="inline-flex items-center gap-1 rounded-full border border-slate-600 bg-panel2 px-2 py-0.5 text-xs text-slate-200"
                  >
                    <span
                      v-if="tag.color"
                      class="inline-block h-2 w-2 rounded-full"
                      :style="{ backgroundColor: tag.color }"
                    ></span>
                    {{ tag.name }}
                    <button
                      type="button"
                      class="text-muted hover:text-red-300"
                      :aria-label="t('detail.removeTag', { name: tag.name })"
                      @click="removeTag(index)"
                    >
                      ✕
                    </button>
                  </span>
                </div>
                <div class="flex flex-wrap items-center gap-2">
                  <input
                    v-model="tagDraft"
                    type="text"
                    class="input max-w-xs"
                    :placeholder="t('detail.tagPlaceholder')"
                    :aria-label="t('detail.tagPlaceholder')"
                    @keydown.enter.prevent="addTag"
                  />
                  <button type="button" class="btn-ghost" @click="addTag">
                    {{ t("detail.addTag") }}
                  </button>
                  <button
                    type="button"
                    class="btn-primary"
                    :disabled="savingTags"
                    @click="saveTags"
                  >
                    {{ savingTags ? t("common.saving") : t("detail.saveTags") }}
                  </button>
                </div>
              </section>

              <section>
                <label class="label" for="detail-note">{{ t("detail.note") }}</label>
                <textarea
                  id="detail-note"
                  v-model="noteDraft"
                  class="input min-h-[84px] resize-y"
                  :placeholder="t('detail.notePlaceholder')"
                ></textarea>
                <div class="mt-2 flex flex-wrap items-center justify-between gap-2">
                  <span class="text-xs text-muted">{{ t("detail.noteHint") }}</span>
                  <button
                    type="button"
                    class="btn-primary"
                    :disabled="savingNote"
                    @click="saveNote"
                  >
                    {{ savingNote ? t("common.saving") : t("detail.saveNote") }}
                  </button>
                </div>
              </section>

              <section v-if="revisions.length">
                <div class="label">{{ t("detail.revisions", { count: revisions.length }) }}</div>
                <div class="max-h-40 space-y-2 overflow-y-auto">
                  <div
                    v-for="revision in revisions"
                    :key="revision.id"
                    class="rounded-lg border border-slate-700 bg-panel2 px-2.5 py-2 text-xs"
                  >
                    <div class="mb-1 text-muted">
                      {{ revision.created_at ? new Date(revision.created_at).toLocaleString() : t("common.unknown") }}
                    </div>
                    <div class="whitespace-pre-wrap break-words text-slate-300">
                      {{ revision.text || revision.caption || t("detail.revisionEmpty") }}
                    </div>
                  </div>
                </div>
              </section>

              <section>
                <div class="label">{{ t("detail.folder") }}</div>
                <div v-if="foldersReady && folders.length === 0" class="text-xs text-muted">
                  {{ t("detail.noFolders") }}
                </div>
                <div v-else class="flex flex-wrap items-center gap-2">
                  <select
                    v-model.number="selectedFolderId"
                    class="input max-w-xs"
                    :aria-label="t('detail.selectFolder')"
                  >
                    <option :value="null" disabled>{{ t("detail.selectFolder") }}</option>
                    <option v-for="folder in folders" :key="folder.id" :value="folder.id">
                      {{ folder.name }}
                    </option>
                  </select>
                  <button
                    type="button"
                    class="btn-primary"
                    :disabled="selectedFolderId == null || addingFolder"
                    @click="addToFolder"
                  >
                    {{ t("detail.addToFolder") }}
                  </button>
                </div>
              </section>

              <section>
                <div class="label">{{ t("share.title") }}</div>
                <ShareLinkPanel scope-type="message" :scope-id="messageId" />
              </section>

              <section class="border-t border-red-900/40 pt-4">
                <button
                  type="button"
                  class="rounded-lg border border-red-800 px-3 py-2 text-sm text-red-300 hover:bg-red-500/10"
                  :disabled="deleting"
                  @click="removeMessage"
                >
                  {{ t("detail.delete") }}
                </button>
              </section>
            </div>
          </template>
        </div>
      </div>
    </div>
  </Teleport>
</template>
