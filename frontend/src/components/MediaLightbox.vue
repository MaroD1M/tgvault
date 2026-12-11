<script setup lang="ts">
import { nextTick, onBeforeUnmount, ref, watch } from "vue";
import { useI18n } from "../lib/i18n";

const props = defineProps<{
  open: boolean;
  src: string;
  alt?: string;
}>();

const emit = defineEmits<{ (e: "close"): void }>();

const { t } = useI18n();
const panel = ref<HTMLElement | null>(null);
const closeButton = ref<HTMLButtonElement | null>(null);
let previousFocus: HTMLElement | null = null;

function close() {
  emit("close");
}

function onKeydown(event: KeyboardEvent) {
  if (!props.open) return;
  if (event.key === "Escape") {
    event.preventDefault();
    event.stopImmediatePropagation();
    close();
    return;
  }
  if (event.key !== "Tab" || !panel.value) return;
  const focusable = panel.value.querySelectorAll<HTMLElement>(
    'button:not([disabled]), a[href], [tabindex]:not([tabindex="-1"])',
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

watch(
  () => props.open,
  async (open) => {
    if (open) {
      previousFocus = document.activeElement as HTMLElement | null;
      document.addEventListener("keydown", onKeydown);
      document.body.style.overflow = "hidden";
      await nextTick();
      closeButton.value?.focus();
    } else {
      document.removeEventListener("keydown", onKeydown);
      document.body.style.overflow = "";
      previousFocus?.focus?.();
      previousFocus = null;
    }
  },
  { immediate: true },
);

onBeforeUnmount(() => {
  document.removeEventListener("keydown", onKeydown);
  document.body.style.overflow = "";
});
</script>

<template>
  <Teleport to="body">
    <div
      v-if="open"
      data-media-lightbox
      class="fixed inset-0 z-[60] flex items-center justify-center bg-black/80 p-3 sm:p-6"
      @click.self="close"
    >
      <div
        ref="panel"
        role="dialog"
        aria-modal="true"
        :aria-label="t('media.preview')"
        tabindex="-1"
        class="relative flex max-h-full max-w-full items-center justify-center outline-none"
      >
        <img
          :src="src"
          :alt="alt || t('media.preview')"
          class="max-h-[88vh] max-w-[92vw] rounded-lg object-contain shadow-2xl"
        />
        <button
          ref="closeButton"
          type="button"
          class="absolute right-2 top-2 rounded-full bg-black/60 px-3 py-1 text-sm text-[#ffffff] hover:bg-black/80 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent"
          :aria-label="t('media.close')"
          @click="close"
        >
          ✕
        </button>
      </div>
    </div>
  </Teleport>
</template>
