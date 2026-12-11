<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { useI18n } from "../lib/i18n";
import MediaLightbox from "./MediaLightbox.vue";

const props = defineProps<{
  id: number;
  kind: string;
  status?: string;
  hasSpoiler?: boolean;
  width?: number | null;
  height?: number | null;
  url?: string;
  thumbUrl?: string;
  hasThumb?: boolean;
}>();

const { t } = useI18n();
const revealed = ref(false);
const lightboxOpen = ref(false);

const ready = computed(() => (props.status ?? "ready") === "ready" && !!props.url);
const hidden = computed(() => !!props.hasSpoiler && !revealed.value);
const isVideo = computed(() => ["video", "animation", "video_note"].includes(props.kind));
const isImage = computed(() => ["photo", "sticker"].includes(props.kind));
const src = computed(() => (props.hasThumb && props.thumbUrl ? props.thumbUrl : props.url));
const lightboxSrc = computed(() => props.url || props.thumbUrl || "");

watch(
  () => props.id,
  () => {
    revealed.value = false;
    lightboxOpen.value = false;
  },
);

function reveal() {
  if (hidden.value) revealed.value = true;
}

function activateImage() {
  if (hidden.value) {
    revealed.value = true;
    return;
  }
  if (lightboxSrc.value) lightboxOpen.value = true;
}
</script>

<template>
  <div
    class="spoiler-media"
    :class="{ 'is-hidden': hidden }"
    :tabindex="hidden ? 0 : -1"
    :role="hidden ? 'button' : undefined"
    :aria-label="hidden ? t('chat.spoilerReveal') : undefined"
    @click="reveal"
    @keydown.enter="reveal"
    @keydown.space.prevent="reveal"
  >
    <template v-if="!ready">
      <div class="media-placeholder">
        {{ status === "failed" ? t("chat.mediaFailed") : t("chat.mediaPending") }}
      </div>
    </template>
    <template v-else-if="isImage">
      <img
        :src="src"
        :alt="kind"
        class="media-el media-clickable"
        loading="lazy"
        tabindex="0"
        role="button"
        :aria-label="hidden ? t('chat.spoilerReveal') : t('media.open')"
        @click.stop="activateImage"
        @keydown.enter.stop.prevent="activateImage"
        @keydown.space.stop.prevent="activateImage"
      />
    </template>
    <template v-else-if="isVideo">
      <video :src="url" class="media-el" controls preload="metadata" playsinline></video>
    </template>
    <template v-else>
      <a :href="url" class="media-placeholder media-link" target="_blank" rel="noopener">{{ kind }}</a>
    </template>

    <div v-if="hidden" class="spoiler-overlay">
      <span class="spoiler-badge">◉ {{ t("chat.spoilerReveal") }}</span>
    </div>

    <MediaLightbox
      :open="lightboxOpen"
      :src="lightboxSrc"
      :alt="kind"
      @close="lightboxOpen = false"
    />
  </div>
</template>

<style scoped>
.spoiler-media {
  position: relative;
  overflow: hidden;
  border-radius: 12px;
  background: rgb(var(--color-panel2));
  max-width: 420px;
}
.spoiler-media.is-hidden {
  cursor: pointer;
}
.spoiler-media.is-hidden .media-el {
  filter: blur(22px) saturate(0.8);
  transform: scale(1.06);
}
.media-el {
  display: block;
  max-width: 100%;
  max-height: 420px;
}
.media-clickable {
  cursor: zoom-in;
}
.media-clickable:focus-visible {
  outline: 2px solid rgb(var(--color-accent));
  outline-offset: 2px;
}
.media-placeholder {
  display: grid;
  place-items: center;
  min-height: 96px;
  padding: 1rem;
  color: rgb(var(--color-muted));
  font-size: 0.8rem;
}
.media-link {
  color: rgb(var(--color-accent));
  text-decoration: underline;
}
.spoiler-overlay {
  position: absolute;
  inset: 0;
  display: grid;
  place-items: center;
  background: rgba(10, 14, 20, 0.18);
}
.spoiler-badge {
  padding: 0.35rem 0.7rem;
  border-radius: 9999px;
  background: rgba(10, 14, 20, 0.72);
  color: #e6edf3;
  font-size: 0.75rem;
}
@media (prefers-reduced-motion: no-preference) {
  .media-el {
    transition: filter 160ms ease, transform 160ms ease;
  }
}
</style>
