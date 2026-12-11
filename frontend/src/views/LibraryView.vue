<script setup lang="ts">
import { computed, onMounted, ref, watch } from "vue";
import { api, type Folder, type Reminder, type ShareLink, type Tag } from "../lib/api";
import { useI18n } from "../lib/i18n";
import MessageDetail from "../components/MessageDetail.vue";
import ShareLinkPanel from "../components/ShareLinkPanel.vue";

interface Msg {
  id: number;
  content_type: string;
  text: string | null;
  caption: string | null;
  date: string;
  sender_name: string | null;
}

type Tab = "favorites" | "tags" | "folders" | "reminders" | "shares";

const { t } = useI18n();

const active = ref<Tab>("favorites");
const items = ref<Msg[]>([]);
const loading = ref(false);
const failed = ref(false);
const detailId = ref<number | null>(null);

const tagsList = ref<Tag[]>([]);
const tagsLoading = ref(false);
const tagsLoaded = ref(false);
const tagsFailed = ref(false);
const selectedTagId = ref<number | null>(null);

const foldersList = ref<Folder[]>([]);
const foldersLoading = ref(false);
const foldersLoaded = ref(false);
const foldersFailed = ref(false);
const selectedFolderId = ref<number | null>(null);
const folderShareOpen = ref(false);
const folderRename = ref("");
const folderRenameSaving = ref(false);
const folderMoveSaving = ref(false);
const folderMoveSelection = ref("");
const folderDeleteSaving = ref(false);
const folderActionError = ref("");

const sharesList = ref<ShareLink[]>([]);
const sharesLoading = ref(false);
const sharesFailed = ref(false);
const revokingShareToken = ref<string | null>(null);
const shareActionError = ref("");

const remindersList = ref<Reminder[]>([]);
const remindersLoading = ref(false);
const remindersFailed = ref(false);
const deletingReminderId = ref<number | null>(null);

const tabs: { key: Tab; label: string }[] = [
  { key: "favorites", label: "library.tabFavorites" },
  { key: "tags", label: "library.tabTags" },
  { key: "folders", label: "library.tabFolders" },
  { key: "reminders", label: "library.tabReminders" },
  { key: "shares", label: "library.tabShares" },
];

const showLoading = computed(
  () =>
    loading.value ||
    (active.value === "tags" && tagsLoading.value) ||
    (active.value === "folders" && foldersLoading.value) ||
    (active.value === "reminders" && remindersLoading.value) ||
    (active.value === "shares" && sharesLoading.value),
);

const emptyMessage = computed(() => {
  if (active.value === "favorites") return t("library.emptyFavorites");
  if (active.value === "tags") {
    if (!tagsList.value.length) return t("library.emptyTags");
    if (selectedTagId.value == null) return t("library.selectTag");
    return t("library.emptyTagMessages");
  }
  if (active.value === "reminders") return t("library.emptyReminders");
  if (active.value === "shares") return t("library.emptyShares");
  if (!foldersList.value.length) return t("library.emptyFolders");
  if (selectedFolderId.value == null) return t("library.selectFolder");
  return t("library.emptyFolderMessages");
});

const selectedFolder = computed(
  () => foldersList.value.find((folder) => folder.id === selectedFolderId.value) ?? null,
);

const folderMoveOptions = computed(() => {
  const selected = selectedFolderId.value;
  if (selected == null) return [];
  const blocked = new Set<number>([selected]);
  let changed = true;
  while (changed) {
    changed = false;
    for (const folder of foldersList.value) {
      if (
        folder.parent_id != null &&
        blocked.has(folder.parent_id) &&
        !blocked.has(folder.id)
      ) {
        blocked.add(folder.id);
        changed = true;
      }
    }
  }
  return foldersList.value.filter((folder) => !blocked.has(folder.id));
});

async function loadTagsList() {
  if (tagsLoaded.value) return;
  tagsLoading.value = true;
  tagsFailed.value = false;
  try {
    const data = await api.listTags();
    tagsList.value = data.items || [];
    tagsLoaded.value = true;
  } catch {
    tagsFailed.value = true;
  } finally {
    tagsLoading.value = false;
  }
}

async function loadFoldersList(force = false) {
  if (foldersLoaded.value && !force) return;
  foldersLoading.value = true;
  foldersFailed.value = false;
  try {
    const data = await api.listFolders();
    foldersList.value = data.items || [];
    foldersLoaded.value = true;
  } catch {
    foldersFailed.value = true;
  } finally {
    foldersLoading.value = false;
  }
}

async function loadRemindersList() {
  remindersLoading.value = true;
  remindersFailed.value = false;
  try {
    const data = await api.listReminders("pending", 100);
    remindersList.value = data.items || [];
  } catch {
    remindersFailed.value = true;
    remindersList.value = [];
  } finally {
    remindersLoading.value = false;
  }
}

async function loadShares() {
  sharesLoading.value = true;
  sharesFailed.value = false;
  shareActionError.value = "";
  try {
    const data = await api.listShares();
    sharesList.value = data.items || [];
  } catch {
    sharesFailed.value = true;
    sharesList.value = [];
  } finally {
    sharesLoading.value = false;
  }
}

async function revokeShare(token: string) {
  if (revokingShareToken.value != null) return;
  if (!window.confirm(t("library.shareRevokeConfirm"))) return;
  revokingShareToken.value = token;
  shareActionError.value = "";
  try {
    await api.revokeShare(token);
    await loadShares();
  } catch {
    shareActionError.value = t("library.shareRevokeFailed");
  } finally {
    revokingShareToken.value = null;
  }
}

function shareScope(link: ShareLink): string {
  if (link.scope_type === "folder") {
    return t("library.shareScopeFolder", { id: link.scope_id });
  }
  return t("library.shareScopeMessage", { id: link.scope_id });
}

function shareExpiry(link: ShareLink): string {
  if (!link.expires_at) return t("share.never");
  return t("share.expiresAt", { time: new Date(link.expires_at).toLocaleString() });
}

async function removeReminder(id: number) {
  if (deletingReminderId.value != null) return;
  deletingReminderId.value = id;
  try {
    await api.deleteReminder(id);
    await loadRemindersList();
  } catch {
    remindersFailed.value = true;
  } finally {
    deletingReminderId.value = null;
  }
}

function reminderSummary(reminder: Reminder): string {
  const message = reminder.message;
  if (!message) return t("common.unknown");
  return message.text || message.caption || `#${message.id}`;
}

async function loadCurrent() {
  failed.value = false;
  if (active.value === "shares") return;
  if (active.value === "reminders") {
    await loadRemindersList();
    return;
  }
  if (active.value === "favorites") {
    loading.value = true;
    try {
      const data = await api.listFavorites();
      items.value = data.items || [];
    } catch {
      failed.value = true;
      items.value = [];
    } finally {
      loading.value = false;
    }
    return;
  }

  if (active.value === "tags") {
    if (selectedTagId.value == null) {
      items.value = [];
      loading.value = false;
      return;
    }
    loading.value = true;
    try {
      const data = await api.listTagMessages(selectedTagId.value, 50);
      items.value = data.items || [];
    } catch {
      failed.value = true;
      items.value = [];
    } finally {
      loading.value = false;
    }
    return;
  }

  if (selectedFolderId.value == null) {
    items.value = [];
    loading.value = false;
    return;
  }
  loading.value = true;
  try {
    const data = await api.listFolderMessages(selectedFolderId.value, 50);
    items.value = data.items || [];
  } catch {
    failed.value = true;
    items.value = [];
  } finally {
    loading.value = false;
  }
}

function selectTag(id: number) {
  selectedTagId.value = id;
  void loadCurrent();
}

function selectFolder() {
  void loadCurrent();
}

async function renameFolder() {
  if (selectedFolderId.value == null || folderRenameSaving.value) return;
  const name = folderRename.value.trim();
  if (!name) {
    folderActionError.value = t("library.folderUpdateFailed");
    return;
  }
  folderRenameSaving.value = true;
  folderActionError.value = "";
  try {
    const folder = await api.updateFolder(selectedFolderId.value, { name });
    folderRename.value = folder.name;
    await loadFoldersList(true);
    await loadCurrent();
  } catch {
    folderActionError.value = t("library.folderUpdateFailed");
  } finally {
    folderRenameSaving.value = false;
  }
}

async function deleteFolder() {
  const folder = selectedFolder.value;
  if (!folder || folderDeleteSaving.value) return;
  if (!window.confirm(t("library.folderDeleteConfirm", { name: folder.name }))) return;
  folderDeleteSaving.value = true;
  folderActionError.value = "";
  try {
    await api.deleteFolder(folder.id);
    selectedFolderId.value = null;
    folderShareOpen.value = false;
    items.value = [];
    await loadFoldersList(true);
    await loadCurrent();
  } catch {
    folderActionError.value = t("library.folderDeleteFailed");
  } finally {
    folderDeleteSaving.value = false;
  }
}

async function moveFolder() {
  if (
    selectedFolderId.value == null ||
    folderMoveSaving.value ||
    !folderMoveSelection.value
  ) {
    return;
  }
  const parentId =
    folderMoveSelection.value === "root"
      ? null
      : Number(folderMoveSelection.value);
  if (parentId !== null && !Number.isFinite(parentId)) {
    folderActionError.value = t("library.folderUpdateFailed");
    return;
  }
  folderMoveSaving.value = true;
  folderActionError.value = "";
  try {
    await api.updateFolder(selectedFolderId.value, { parent_id: parentId });
    folderMoveSelection.value = "";
    await loadFoldersList(true);
    await loadCurrent();
  } catch {
    folderActionError.value = t("library.folderUpdateFailed");
  } finally {
    folderMoveSaving.value = false;
  }
}

function openDetail(id: number) {
  detailId.value = id;
}

function summary(m: Msg): string {
  return m.text || m.caption || `[${m.content_type}]`;
}

watch(active, async (tab) => {
  if (tab === "tags") await loadTagsList();
  if (tab === "folders") await loadFoldersList();
  if (tab === "shares") {
    await loadShares();
    return;
  }
  void loadCurrent();
});

watch(selectedFolderId, () => {
  folderShareOpen.value = false;
  folderRename.value = selectedFolder.value?.name ?? "";
  folderMoveSelection.value = "";
  folderActionError.value = "";
});

onMounted(() => {
  void loadCurrent();
});
</script>

<template>
  <div class="flex h-full flex-col">
    <header class="flex items-center gap-2 border-b border-slate-800 bg-panel px-4 py-3">
      <h2 class="text-sm font-semibold">{{ t("library.title") }}</h2>
    </header>

    <div class="flex gap-1 border-b border-slate-800 bg-panel px-4">
      <button
        v-for="tab in tabs"
        :key="tab.key"
        type="button"
        class="border-b-2 px-3 py-2 text-sm transition"
        :class="
          active === tab.key
            ? 'border-accent text-white'
            : 'border-transparent text-muted hover:text-slate-200'
        "
        :aria-pressed="active === tab.key"
        @click="active = tab.key"
      >
        {{ t(tab.label) }}
      </button>
    </div>

    <div class="flex-1 overflow-y-auto px-4 py-6">
      <div class="mx-auto max-w-2xl">
        <div v-if="active === 'tags'" class="mb-4">
          <div v-if="tagsLoading" class="text-sm text-muted">{{ t("common.loading") }}</div>
          <div v-else-if="tagsFailed" class="flex items-center gap-2 text-sm text-muted">
            <span>{{ t("library.loadFailed") }}</span>
            <button type="button" class="btn-ghost" @click="loadTagsList">
              {{ t("common.retry") }}
            </button>
          </div>
          <div v-else-if="!tagsList.length" class="text-sm text-muted">
            {{ t("library.emptyTags") }}
          </div>
          <div v-else class="flex flex-wrap gap-2">
            <button
              v-for="tag in tagsList"
              :key="tag.id"
              type="button"
              class="inline-flex items-center gap-1.5 rounded-full border px-3 py-1 text-xs transition"
              :class="
                selectedTagId === tag.id
                  ? 'border-accent bg-panel2 text-white'
                  : 'border-slate-600 text-slate-300 hover:bg-panel2'
              "
              :aria-pressed="selectedTagId === tag.id"
              @click="selectTag(tag.id)"
            >
              <span
                v-if="tag.color"
                class="inline-block h-2 w-2 rounded-full"
                :style="{ backgroundColor: tag.color }"
              ></span>
              {{ tag.name }}
            </button>
          </div>
        </div>

        <div v-if="active === 'folders'" class="mb-4">
          <div v-if="foldersLoading" class="text-sm text-muted">{{ t("common.loading") }}</div>
          <div v-else-if="foldersFailed" class="flex items-center gap-2 text-sm text-muted">
            <span>{{ t("library.loadFailed") }}</span>
            <button type="button" class="btn-ghost" @click="loadFoldersList">
              {{ t("common.retry") }}
            </button>
          </div>
          <div v-else-if="!foldersList.length" class="text-sm text-muted">
            {{ t("library.emptyFolders") }}
          </div>
          <select
            v-else
            v-model.number="selectedFolderId"
            class="input max-w-xs"
            :aria-label="t('library.selectFolder')"
            @change="selectFolder"
          >
            <option :value="null" disabled>{{ t("library.selectFolder") }}</option>
            <option v-for="folder in foldersList" :key="folder.id" :value="folder.id">
              {{ folder.name }} · {{ t("library.messageCount", { count: folder.message_count }) }}
            </option>
          </select>
        </div>

        <div v-if="active === 'folders' && selectedFolder" class="mb-4 space-y-2 rounded-2xl bg-panel px-4 py-3">
          <div class="flex flex-col gap-2 sm:flex-row sm:items-center">
            <label class="text-xs text-muted sm:w-28" for="folder-rename">
              {{ t("library.folderRename") }}
            </label>
            <input
              id="folder-rename"
              v-model="folderRename"
              type="text"
              class="input flex-1"
              :placeholder="t('library.folderRenamePlaceholder')"
              @keydown.enter="renameFolder"
            />
            <button
              type="button"
              class="btn-ghost"
              :disabled="folderRenameSaving"
              @click="renameFolder"
            >
              {{ folderRenameSaving ? t("common.saving") : t("common.save") }}
            </button>
          </div>
          <div class="flex flex-col gap-2 sm:flex-row sm:items-center">
            <label class="text-xs text-muted sm:w-28" for="folder-move">
              {{ t("library.folderMove") }}
            </label>
            <select
              id="folder-move"
              v-model="folderMoveSelection"
              class="input flex-1"
            >
              <option value="">{{ t("library.folderMovePlaceholder") }}</option>
              <option value="root">{{ t("library.folderMoveRoot") }}</option>
              <option
                v-for="folder in folderMoveOptions"
                :key="folder.id"
                :value="String(folder.id)"
              >
                {{ folder.name }}
              </option>
            </select>
            <button
              type="button"
              class="btn-ghost"
              :disabled="folderMoveSaving || !folderMoveSelection"
              @click="moveFolder"
            >
              {{ folderMoveSaving ? t("common.saving") : t("library.folderMoveAction") }}
            </button>
          </div>
          <div class="flex flex-col gap-2 sm:flex-row sm:items-center">
            <span class="text-xs text-muted sm:w-28">{{ t("library.folderDelete") }}</span>
            <button
              type="button"
              class="btn bg-red-500/15 text-red-300 hover:bg-red-500/25 sm:ml-auto"
              :disabled="folderDeleteSaving"
              @click="deleteFolder"
            >
              {{ folderDeleteSaving ? t("common.saving") : t("library.folderDelete") }}
            </button>
          </div>
          <p v-if="folderActionError" class="text-xs text-red-300">{{ folderActionError }}</p>
        </div>

        <div v-if="active === 'folders' && selectedFolderId != null" class="mb-4">
          <button
            type="button"
            class="btn-ghost"
            :aria-expanded="folderShareOpen"
            @click="folderShareOpen = !folderShareOpen"
          >
            {{ folderShareOpen ? t("share.hideFolderShare") : t("share.shareFolder") }}
          </button>
          <div v-if="folderShareOpen" class="mt-2">
            <ShareLinkPanel scope-type="folder" :scope-id="selectedFolderId" />
          </div>
        </div>

        <template v-if="active === 'reminders'">
          <div v-if="showLoading" class="py-10 text-center text-sm text-muted">
            {{ t("common.loading") }}
          </div>
          <div v-else-if="remindersFailed" class="py-10 text-center text-sm">
            <p class="text-muted">{{ t("library.loadFailed") }}</p>
            <button type="button" class="btn-ghost mt-3" @click="loadCurrent">
              {{ t("common.retry") }}
            </button>
          </div>
          <div
            v-else-if="remindersList.length === 0"
            class="mx-auto mt-16 max-w-md text-center"
          >
            <p class="text-sm text-muted">{{ t("library.emptyReminders") }}</p>
          </div>
          <div v-else class="space-y-3">
            <div
              v-for="reminder in remindersList"
              :key="reminder.id"
              class="flex items-start gap-2 rounded-2xl rounded-tl-md bg-panel px-4 py-3"
            >
              <button
                type="button"
                class="flex-1 text-left focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent"
                @click="openDetail(reminder.message_id)"
              >
                <div class="mb-1 flex items-center gap-2 text-xs text-muted">
                  <span>{{ new Date(reminder.remind_at).toLocaleString() }}</span>
                  <span>· #{{ reminder.message_id }}</span>
                </div>
                <p class="line-clamp-2 whitespace-pre-wrap break-words text-sm text-slate-200">
                  {{ reminderSummary(reminder) }}
                </p>
              </button>
              <button
                type="button"
                class="rounded-md px-2 py-1 text-xs text-muted hover:bg-panel2 hover:text-red-300"
                :disabled="deletingReminderId === reminder.id"
                @click="removeReminder(reminder.id)"
              >
                {{ t("common.delete") }}
              </button>
            </div>
          </div>
        </template>

        <template v-else-if="active === 'shares'">
          <div v-if="sharesLoading" class="py-10 text-center text-sm text-muted">
            {{ t("common.loading") }}
          </div>
          <div v-else-if="sharesFailed" class="py-10 text-center text-sm">
            <p class="text-muted">{{ t("library.loadFailed") }}</p>
            <button type="button" class="btn-ghost mt-3" @click="loadShares">
              {{ t("common.retry") }}
            </button>
          </div>
          <div v-else-if="sharesList.length === 0" class="mx-auto mt-16 max-w-md text-center">
            <p class="text-sm text-muted">{{ t("library.emptyShares") }}</p>
          </div>
          <div v-else class="space-y-3">
            <div
              v-for="link in sharesList"
              :key="link.token"
              class="rounded-2xl rounded-tl-md bg-panel px-4 py-3"
            >
              <div class="mb-1 flex flex-wrap items-center gap-2 text-xs text-muted">
                <span class="rounded-full bg-panel2 px-2 py-0.5 text-slate-200">
                  {{ shareScope(link) }}
                </span>
                <span class="font-mono">/s/{{ link.token }}</span>
              </div>
              <div class="flex flex-wrap items-center justify-between gap-2">
                <span class="text-xs text-muted">{{ shareExpiry(link) }}</span>
                <button
                  type="button"
                  class="btn-ghost text-red-300"
                  :disabled="revokingShareToken === link.token"
                  @click="revokeShare(link.token)"
                >
                  {{ t("library.shareRevoke") }}
                </button>
              </div>
            </div>
            <p v-if="shareActionError" class="text-xs text-red-300">{{ shareActionError }}</p>
          </div>
        </template>

        <template v-else>
          <div v-if="showLoading" class="py-10 text-center text-sm text-muted">
            {{ t("common.loading") }}
          </div>
          <div v-else-if="failed" class="py-10 text-center text-sm">
            <p class="text-muted">{{ t("library.loadFailed") }}</p>
            <button type="button" class="btn-ghost mt-3" @click="loadCurrent">
              {{ t("common.retry") }}
            </button>
          </div>
          <div v-else-if="items.length === 0" class="mx-auto mt-16 max-w-md text-center">
            <div class="mx-auto mb-4 grid h-14 w-14 place-items-center rounded-2xl bg-panel2 text-2xl">
              📚
            </div>
            <p class="text-sm text-muted">{{ emptyMessage }}</p>
          </div>
          <div v-else class="space-y-3">
            <button
              v-for="m in items"
              :key="m.id"
              type="button"
              class="block w-full rounded-2xl rounded-tl-md bg-panel px-4 py-3 text-left transition hover:bg-panel2 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent"
              @click="openDetail(m.id)"
            >
              <div class="mb-1 flex items-center gap-2 text-xs text-muted">
                <span>{{ m.sender_name || t("chat.unknownSource") }}</span>
                <span>· {{ new Date(m.date).toLocaleString() }}</span>
              </div>
              <p class="line-clamp-2 whitespace-pre-wrap break-words text-sm text-slate-200">
                {{ summary(m) }}
              </p>
            </button>
          </div>
        </template>
      </div>
    </div>

    <MessageDetail
      v-if="detailId !== null"
      :message-id="detailId"
      @close="detailId = null"
      @changed="loadCurrent"
    />
  </div>
</template>
