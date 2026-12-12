<script setup lang="ts">
import { DotLottieVue } from "@lottiefiles/dotlottie-vue";

withDefaults(defineProps<{ size?: number }>(), { size: 48 });
const reducedMotion =
  typeof window !== "undefined" &&
  window.matchMedia("(prefers-reduced-motion: reduce)").matches;

const animation = JSON.stringify({
  v: "5.7.4",
  fr: 30,
  ip: 0,
  op: 40,
  w: 96,
  h: 96,
  nm: "pulse",
  ddd: 0,
  assets: [],
  layers: [
    {
      ddd: 0,
      ind: 1,
      ty: 4,
      nm: "dot",
      sr: 1,
      ks: {
        o: { a: 0, k: 100 },
        r: { a: 0, k: 0 },
        p: { a: 0, k: [48, 48, 0] },
        a: { a: 0, k: [0, 0, 0] },
        s: {
          a: 1,
          k: [
            { i: { x: [0.4], y: [1] }, o: { x: [0.6], y: [0] }, t: 0, s: [70, 70, 100] },
            { i: { x: [0.4], y: [1] }, o: { x: [0.6], y: [0] }, t: 20, s: [120, 120, 100] },
            { t: 40, s: [70, 70, 100] },
          ],
        },
      },
      ao: 0,
      shapes: [
        { ty: "el", p: { a: 0, k: [0, 0] }, s: { a: 0, k: [50, 50] }, nm: "ellipse" },
        { ty: "fl", c: { a: 0, k: [0.2, 0.8, 0.7, 1] }, o: { a: 0, k: 100 }, r: 1, bm: 0 },
      ],
      ip: 0,
      op: 40,
      st: 0,
      bm: 0,
    },
  ],
});
</script>

<template>
  <DotLottieVue
    :data="animation"
    :autoplay="!reducedMotion"
    :loop="!reducedMotion"
    :style="{ width: `${size}px`, height: `${size}px` }"
  />
</template>
