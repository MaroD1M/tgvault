<script setup lang="ts">
import type { PublicMessage } from "../lib/api";
import { useI18n } from "../lib/i18n";
import RichText from "./RichText.vue";
import SpoilerMedia from "./SpoilerMedia.vue";

const props = withDefaults(
  defineProps<{ message: PublicMessage; selectable?: boolean; selected?: boolean }>(),
  { selectable: false, selected: false },
);
const emit = defineEmits<{
  (e: "open", id: number): void;
  (e: "reply", payload: { chatId: number; tgId: number }): void;
  (e: "topic", payload: { chatId: number; threadId: number }): void;
  (e: "select", id: number): void;
}>();

function openReply() {
  if (props.message.reply_to_message_id) {
    emit("reply", {
      chatId: props.message.tg_chat_id,
      tgId: props.message.reply_to_message_id,
    });
  }
}

function openTopic() {
  if (props.message.message_thread_id) {
    emit("topic", {
      chatId: props.message.tg_chat_id,
      threadId: props.message.message_thread_id,
    });
  }
}

const { t } = useI18n();

function formattedDate(value: string | null): string {
  if (!value) return "";
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? value : date.toLocaleString();
}
</script>

<template>
  <article
    class="max-w-2xl rounded-2xl rounded-tl-md bg-panel px-4 py-3"
    :class="selected ? 'ring-2 ring-accent/60' : ''"
  >
    <label v-if="selectable" class="mb-2 flex w-fit items-center">
      <input
        type="checkbox"
        class="h-4 w-4 accent-accent"
        :checked="selected"
        :aria-label="t('chat.selectMessage')"
        @click.stop
        @change="emit('select', message.id)"
      />
    </label>
    <div
      v-if="message.reply_to_message_id || message.is_topic_message"
      class="mb-2 flex flex-wrap items-center gap-1.5 text-xs"
    >
      <button
        v-if="message.reply_to_message_id"
        type="button"
        class="rounded-full bg-panel2 px-2 py-0.5 text-muted hover:text-slate-200"
        @click="openReply"
      >
        {{ t("chat.replyTo", { id: message.reply_to_message_id }) }}
      </button>
      <button
        v-if="message.is_topic_message"
        type="button"
        class="rounded-full bg-panel2 px-2 py-0.5 text-accent hover:bg-panel2/70"
        :title="
          message.message_thread_id
            ? t('chat.topicThread', { id: message.message_thread_id })
            : t('chat.topic')
        "
        @click="openTopic"
      >
        {{ t("chat.topic") }}
      </button>
    </div>

    <blockquote
      v-if="message.quote_text"
      class="mb-2 rounded-lg border-l-2 border-accent/60 bg-panel2/50 px-3 py-1.5 text-xs text-slate-300"
      :aria-label="t('chat.quoteLabel')"
    >
      <RichText :text="message.quote_text" class="whitespace-pre-wrap break-words" />
    </blockquote>

    <div class="mb-2 flex flex-wrap items-center gap-x-2 gap-y-1 text-xs text-muted">
      <span
        v-if="message.forward_name && message.forward_kind !== 'none'"
        class="max-w-full truncate rounded-full bg-panel2 px-2 py-0.5 text-accent"
      >
        {{ t("chat.forwardFrom", { name: message.forward_name }) }}
      </span>
      <span
        v-if="!message.forward_name || message.forward_name !== message.sender_name"
        class="truncate"
      >
        {{ message.sender_name || t("chat.unknownSource") }}
      </span>
      <span v-if="formattedDate(message.date)" class="whitespace-nowrap">
        · {{ formattedDate(message.date) }}
      </span>
      <button
        type="button"
        class="ml-auto shrink-0 whitespace-nowrap rounded-md px-2 py-0.5 text-[11px] text-muted hover:bg-panel2 hover:text-slate-200"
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
