<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref } from "vue";
import { api } from "../lib/api";
import { useI18n } from "../lib/i18n";

interface JobItem {
  id: number;
  type: string;
  status: string;
  priority: number;
  attempts: number;
  max_attempts: number;
  last_error: string | null;
  next_run_at: string | null;
  created_at: string | null;
}

const { t } = useI18n();
const jobs = ref<JobItem[]>([]);
const stats = ref<Record<string, number>>({});
let timer: ReturnType<typeof setInterval> | null = null;

async function load() {
  const data = await api.getJobs();
  jobs.value = data.items || [];
  stats.value = data.stats || {};
}

async function retry(id: number) {
  await api.retryJob(id);
  await load();
}

function statusClass(status: string) {
  if (status === "done") return "text-emerald-400";
  if (status === "failed") return "text-red-400";
  if (status === "running") return "text-amber-300";
  return "text-muted";
}

onMounted(() => {
  load();
  timer = setInterval(load, 4000);
});

onBeforeUnmount(() => {
  if (timer) clearInterval(timer);
});
</script>

<template>
  <div class="h-full overflow-y-auto px-6 py-6">
    <div class="mb-2 flex items-center gap-3">
      <h2 class="text-lg font-semibold">{{ t("jobs.title") }}</h2>
      <div class="flex flex-wrap gap-2 text-xs text-muted">
        <span v-for="(count, status) in stats" :key="status" class="rounded-full bg-panel2 px-2 py-0.5">
          {{ status }}: {{ count }}
        </span>
      </div>
    </div>

    <div class="card max-w-4xl">
      <p v-if="jobs.length === 0" class="text-sm text-muted">{{ t("jobs.empty") }}</p>
      <table v-else class="w-full text-left text-sm">
        <thead class="text-xs text-muted">
          <tr>
            <th class="py-1">#</th>
            <th>{{ t("jobs.type") }}</th>
            <th>{{ t("jobs.status") }}</th>
            <th>{{ t("jobs.attempts") }}</th>
            <th>{{ t("jobs.error") }}</th>
            <th></th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="job in jobs" :key="job.id" class="border-t border-slate-800">
            <td class="py-1 text-muted">{{ job.id }}</td>
            <td>{{ job.type }}</td>
            <td :class="statusClass(job.status)">{{ job.status }}</td>
            <td>{{ job.attempts }}/{{ job.max_attempts }}</td>
            <td class="max-w-xs truncate text-xs text-muted" :title="job.last_error || ''">
              {{ job.last_error || "" }}
            </td>
            <td class="text-right">
              <button
                v-if="job.status === 'failed'"
                class="text-xs text-accent hover:underline"
                @click="retry(job.id)"
              >
                {{ t("jobs.retry") }}
              </button>
            </td>
          </tr>
        </tbody>
      </table>
    </div>
  </div>
</template>
