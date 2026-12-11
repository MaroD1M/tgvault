<script setup lang="ts">
import type { PublicMessage } from "../lib/api";
import { useI18n } from "../lib/i18n";
import RichText from "./RichText.vue";
import SpoilerMedia from "./SpoilerMedia.vue";

defineProps<{ message: PublicMessage }>();
const emit = defineEmits<{ (e: "open", id: number): void }>();

const { t } = useI18n();

function formattedDate(value: string | null): string {
  if (!value) return "";
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? value : date.toLocaleString();
}
</script>

<template>
  <article class="max-w-2xl rounded-2xl rounded-tl-md bg-panel px-4 py-3">
    <div
      v-if="message.reply_to_message_id || message.is_topic_message"
      class="mb-2 flex flex-wrap items-center gap-1.5 text-xs"
    >
      <span
        v-if="message.reply_to_message_id"
        class="rounded-full bg-panel2 px-2 py-0.5 text-muted"
      >
        {{ t("chat.replyTo", { id: message.reply_to_message_id }) }}
      </span>
      <span
        v-if="message.is_topic_message"
        class="rounded-full bg-panel2 px-2 py-0.5 text-accent"
        :title="
          message.message_thread_id
            ? t('chat.topicThread', { id: message.message_thread_id })
            : t('chat.topic')
        "
      >
        {{ t("chat.topic") }}
      </span>
    </div>

    <blockquote
      v-if="message.quote_text"
      class="mb-2 rounded-lg border-l-2 border-accent/60 bg-panel2/50 px-3 py-1.5 text-xs text-slate-300"
      :aria-label="t('chat.quoteLabel')"
    >
      <RichText :text="message.quote_text" class="whitespace-pre-wrap break-words" />
    </blockquote>

    <div class="mb-2 flex items-center gap-2 text-xs text-muted">
      <span
        v-if="message.forward_name && message.forward_kind !== 'none'"
        class="rounded-full bg-panel2 px-2 py-0.5 text-accent"
      >
        {{ t("chat.forwardFrom", { name: message.forward_name }) }}
      </span>
      <span>{{ message.sender_name || t("chat.unknownSource") }}</span>
      <span v-if="formattedDate(message.date)">· {{ formattedDate(message.date) }}</span>
      <button
        type="button"
        class="ml-auto rounded-md px-2 py-0.5 text-[11px] text-muted hover:bg-panel2 hover:text-slate-200"
        :aria-label="t('chat.detail')"
        @click="emit('open', message.id)"
      >
        {{ t("chat.detail") }}
      </button>
    </div>

    <div v-if="message.media && message.media.length" class="mb-2 flex flex-wrap gap-2">
      <SpoilerMedia
        v-for="media in message.media"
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
      v-if="message.text"
      :text="message.text"
      :entities="message.entities"
      class="whitespace-pre-wrap break-words text-sm"
    />
    <p v-else-if="!message.media || message.media.length === 0" class="text-sm text-muted">
      [{{ message.content_type }}]
    </p>
    <RichText
      v-if="message.caption"
      :text="message.caption"
      :entities="message.caption_entities"
      class="mt-1 whitespace-pre-wrap break-words text-sm text-slate-300"
    />
  </article>
</template>
