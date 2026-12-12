<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { useRoute } from "vue-router";
import { api, type PublicMedia, type PublicShare } from "../lib/api";
import { useI18n } from "../lib/i18n";
import RichText from "../components/RichText.vue";
import SpoilerMedia from "../components/SpoilerMedia.vue";

const route = useRoute();
const { t, locale, setLocale } = useI18n();

const loading = ref(true);
const failed = ref(false);
const locked = ref(false);
const password = ref("");
const unlockError = ref("");
const data = ref<PublicShare | null>(null);

const token = computed(() => String(route.params.token || ""));

const scopeLabel = computed(() =>
  data.value?.scope_type === "folder" ? t("share.folder") : t("share.message"),
);

const expiryText = computed(() => {
  if (!data.value) return "";
  if (!data.value.expires_at) return t("share.never");
  return t("share.expiresAt", {
    time: new Date(data.value.expires_at).toLocaleString(),
  });
});

async function load() {
  loading.value = true;
  failed.value = false;
  locked.value = false;
  unlockError.value = "";
  data.value = null;
  try {
    data.value = await api.publicShare(token.value, password.value);
  } catch (error: any) {
    if (error?.status === 401) {
      locked.value = true;
      if (password.value) unlockError.value = t("share.unlockFailed");
    } else {
      failed.value = true;
    }
  } finally {
    loading.value = false;
  }
}

function mediaUrl(media: PublicMedia, thumb = false): string {
  return api.publicShareMediaUrl(token.value, media.id, thumb);
}

function formatDate(value: string | null): string {
  return value ? new Date(value).toLocaleString() : t("common.unknown");
}

watch(token, load, { immediate: true });
</script>

<template>
  <div class="min-h-screen bg-bg text-slate-100">
    <header class="border-b border-slate-800 bg-panel">
      <div class="mx-auto flex max-w-2xl flex-wrap items-center gap-2 px-4 py-3">
        <span class="inline-block h-2.5 w-2.5 rounded-full bg-accent"></span>
        <span class="text-sm font-semibold">TGVault</span>
        <span class="rounded-full bg-panel2 px-2 py-0.5 text-xs text-muted">
          {{ t("share.readOnly") }}
        </span>
        <div class="ml-auto flex items-center gap-1" :aria-label="t('nav.language')">
          <button
            type="button"
            class="rounded-md px-2 py-1 text-xs"
            :class="locale === 'zh' ? 'bg-panel2 text-white' : 'text-muted hover:bg-panel2'"
            @click="setLocale('zh')"
          >
            中文
          </button>
          <button
            type="button"
            class="rounded-md px-2 py-1 text-xs"
            :class="locale === 'en' ? 'bg-panel2 text-white' : 'text-muted hover:bg-panel2'"
            @click="setLocale('en')"
          >
            EN
          </button>
        </div>
      </div>
    </header>

    <main class="mx-auto max-w-2xl px-4 py-6">
      <div v-if="loading" class="py-10 text-center text-sm text-muted">
        {{ t("common.loading") }}
      </div>

      <div v-else-if="locked" class="mx-auto mt-16 max-w-md text-center">
        <div class="mx-auto mb-4 grid h-14 w-14 place-items-center rounded-2xl bg-panel2 text-2xl">
          🔐
        </div>
        <h1 class="text-base font-semibold">{{ t("share.passwordTitle") }}</h1>
        <p class="mt-1 text-sm text-muted">{{ t("share.passwordHint") }}</p>
        <form class="mt-4 flex flex-wrap items-center justify-center gap-2" @submit.prevent="load">
          <input
            v-model="password"
            type="password"
            class="input max-w-[16rem]"
            :placeholder="t('share.passwordPlaceholder')"
            autocomplete="current-password"
          />
          <button type="submit" class="btn-primary" :disabled="loading">
            {{ t("share.unlock") }}
          </button>
        </form>
        <p v-if="unlockError" class="mt-2 text-xs text-red-400">{{ unlockError }}</p>
      </div>

      <div v-else-if="failed || !data" class="mx-auto mt-16 max-w-md text-center">
        <div class="mx-auto mb-4 grid h-14 w-14 place-items-center rounded-2xl bg-panel2 text-2xl">
          🔒
        </div>
        <h1 class="text-base font-semibold">{{ t("share.expiredTitle") }}</h1>
        <p class="mt-1 text-sm text-muted">{{ t("share.expiredHint") }}</p>
      </div>

      <template v-else>
        <div class="mb-4 flex flex-wrap items-center gap-2 text-xs text-muted">
          <span class="rounded-full bg-panel2 px-2 py-0.5 text-slate-200">
            {{ scopeLabel }}
          </span>
          <span>{{ t("share.messageCount", { count: data.messages.length }) }}</span>
          <span>· {{ expiryText }}</span>
        </div>

        <div v-if="data.messages.length === 0" class="mx-auto mt-16 max-w-md text-center">
          <p class="text-sm text-muted">{{ t("share.emptyShare") }}</p>
        </div>

        <div v-else class="space-y-3">
          <article
            v-for="m in data.messages"
            :key="m.id"
            class="rounded-2xl rounded-tl-md bg-panel px-4 py-3"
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
              <RichText :text="m.quote_text" class="whitespace-pre-wrap break-words" />
            </blockquote>

            <div class="mb-2 flex flex-wrap items-center gap-2 text-xs text-muted">
              <span
                v-if="m.forward_name && m.forward_kind !== 'none'"
                class="rounded-full bg-panel2 px-2 py-0.5 text-accent"
              >
                {{ t("chat.forwardFrom", { name: m.forward_name }) }}
              </span>
              <span>{{ m.sender_name || t("chat.unknownSource") }}</span>
              <span>· {{ formatDate(m.date) }}</span>
            </div>

            <div
              v-if="m.media && m.media.length"
              class="mb-2"
              :class="m.media.length > 1 ? 'grid grid-cols-2 gap-2' : 'flex flex-wrap gap-2'"
            >
              <SpoilerMedia
                v-for="media in m.media"
                :key="media.id"
                :id="media.id"
                :kind="media.kind"
                :status="media.status"
                :has-spoiler="media.has_spoiler"
                :width="media.width"
                :height="media.height"
                :url="mediaUrl(media)"
                :thumb-url="mediaUrl(media, true)"
                :has-thumb="media.has_thumb"
              />
            </div>

            <RichText
              v-if="m.text"
              :text="m.text"
              :entities="m.entities"
              class="whitespace-pre-wrap break-words text-sm"
            />
            <p
              v-else-if="!m.media || m.media.length === 0"
              class="text-sm text-muted"
            >
              [{{ m.content_type }}]
            </p>
            <RichText
              v-if="m.caption"
              :text="m.caption"
              :entities="m.caption_entities"
              class="mt-1 whitespace-pre-wrap break-words text-sm text-slate-300"
            />
          </article>
        </div>
      </template>
    </main>
  </div>
</template>
