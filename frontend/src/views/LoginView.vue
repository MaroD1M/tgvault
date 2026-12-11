<script setup lang="ts">
import { reactive, ref } from "vue";
import { useRouter } from "vue-router";
import { api } from "../lib/api";
import { useI18n } from "../lib/i18n";

const router = useRouter();
const { t } = useI18n();
const error = ref("");
const busy = ref(false);
const form = reactive({ username: "", password: "" });

async function submit() {
  error.value = "";
  busy.value = true;
  try {
    await api.login(form.username, form.password);
    router.push("/");
  } catch (e: any) {
    error.value = e?.message || t("login.failed");
  } finally {
    busy.value = false;
  }
}
</script>

<template>
  <div class="grid min-h-full place-items-center p-6">
    <div class="card w-full max-w-sm space-y-4">
      <h1 class="text-xl font-semibold">{{ t("login.title") }}</h1>
      <div>
        <label class="label">{{ t("login.username") }}</label>
        <input v-model="form.username" class="input" @keyup.enter="submit" />
      </div>
      <div>
        <label class="label">{{ t("login.password") }}</label>
        <input v-model="form.password" type="password" class="input" @keyup.enter="submit" />
      </div>
      <p v-if="error" class="text-sm text-red-400">{{ error }}</p>
      <button class="btn-primary w-full" :disabled="busy" @click="submit">{{ t("login.submit") }}</button>
    </div>
  </div>
</template>
