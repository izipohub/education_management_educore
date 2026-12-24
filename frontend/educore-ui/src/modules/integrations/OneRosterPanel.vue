<script setup lang="ts">
import Message from "primevue/message";
import Select from "primevue/select";
import { useToast } from "primevue/usetoast";
import { onMounted, ref } from "vue";
import EcButton from "@/core/ui/EcButton.vue";
import EcPanel from "@/core/ui/EcPanel.vue";
import EcSkeleton from "@/core/ui/EcSkeleton.vue";
import SettingRow from "@/core/ui/SettingRow.vue";
import { getOneRoster, importOneRoster, oneRosterExportUrl } from "./api";

/**
 * OneRoster 1.1 (educore.learning.oneroster): the year's rosters and published results out to any learning platform,
 * and a platform's results back in as marks for lecturers to check in the gradebook.
 */
const toast = useToast();
const years = ref<string[] | null>(null);
const systems = ref<string[]>([]);
const error = ref("");
const year = ref<string | null>(null);
const system = ref<string | null>(null);
const busy = ref(false);
const picker = ref<HTMLInputElement | null>(null);

onMounted(async () => {
  try {
    const got = await getOneRoster();
    years.value = got.years;
    systems.value = got.systems;
    year.value = got.years[0] ?? null;
    system.value = got.systems[0] ?? null;
  } catch (e) {
    error.value = e instanceof Error ? e.message : String(e);
  }
});

function exportYear() {
  if (year.value) window.location.assign(oneRosterExportUrl(year.value));
}

async function chosen(event: Event) {
  const input = event.target as HTMLInputElement;
  const file = input.files?.[0];
  input.value = "";
  if (!file || !system.value) return;
  busy.value = true;
  try {
    const r = await importOneRoster(system.value, file);
    toast.add({
      severity: "success",
      summary: "Marks brought in",
      detail: `${r.new} new, ${r.changed} changed${r.skipped ? `, ${r.skipped} for students or classes not in EduCore` : ""}. Lecturers bring them into the gradebook to check.`,
      life: 8000,
    });
  } catch (e) {
    toast.add({ severity: "error", summary: "Not brought in", detail: e instanceof Error ? e.message : String(e), life: 8000 });
  } finally {
    busy.value = false;
  }
}
</script>

<template>
  <EcPanel title="OneRoster" note="Version 1.1, CSV">
    <Message v-if="error" severity="error" :closable="false">{{ error }}</Message>
    <EcSkeleton v-else-if="!years" shape="lines" :rows="3" label="Loading" />
    <template v-else>
      <p class="ec-muted lead">
        Learning platforms such as Canvas, Brightspace or Moodle take EduCore's classes from a OneRoster file: the
        campuses, courses, classes, students, lecturers and enrolments, and published results only.
      </p>
      <SettingRow label="Export a year" help="A .zip of OneRoster CSV files" for="or-year">
        <div class="pair">
          <Select v-model="year" input-id="or-year" :options="years" placeholder="Choose the year" fluid />
          <EcButton label="Download" variant="ghost" :disabled="!year" @click="exportYear" />
        </div>
      </SettingRow>
      <SettingRow label="Bring in a platform's results" help="Its OneRoster .zip with results.csv; marks wait for lecturers to check" for="or-system">
        <div class="pair">
          <Select v-model="system" input-id="or-system" :options="systems" :placeholder="systems.length ? 'From which system' : 'Connect the platform first'" fluid />
          <EcButton label="Choose file" variant="ghost" :loading="busy" :disabled="!system" @click="picker?.click()" />
        </div>
        <input ref="picker" type="file" accept=".zip" hidden @change="chosen" />
      </SettingRow>
    </template>
  </EcPanel>
</template>

<style scoped>
.lead {
  margin: 0 0 0.75rem;
  font-size: 0.875rem;
}
.pair {
  display: grid;
  grid-template-columns: 1fr auto;
  gap: 0.5rem;
}
</style>
