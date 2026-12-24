<script setup lang="ts">
import InputNumber from "primevue/inputnumber";
import Select from "primevue/select";
import Textarea from "primevue/textarea";
import { useToast } from "primevue/usetoast";
import { computed, onMounted, ref } from "vue";
import { formatDate, formatMoney } from "@/core/format";
import EcButton from "@/core/ui/EcButton.vue";
import EcField from "@/core/ui/EcField.vue";
import EcModal from "@/core/ui/EcModal.vue";
import { type MyResidence, applyForResidence, getMyResidence, withdrawMyApplication } from "./api";

/** A bed in a university residence: the student's application for the year and where they were placed */
const toast = useToast();
const state = ref<MyResidence | null>(null);
const open = ref(false);
const distance = ref(0);
const preferred = ref<string | null>(null);
const note = ref("");
const busy = ref(false);

onMounted(async () => {
  state.value = await getMyResidence().catch(() => null);
});

const current = computed(() => state.value?.applications.find((a) => a.academic_year === state.value?.academic_year && a.status !== "Withdrawn"));
const STATUS: Record<string, string> = {
  Applied: "Waiting to be placed",
  Allocated: "Placed: check in with the Accommodation Officer",
  "Checked in": "Living in residence",
  "Checked out": "Checked out",
  "Not placed": "No place this year",
};

async function apply() {
  busy.value = true;
  try {
    state.value = await applyForResidence({ distance_km: distance.value, preferred_residence: preferred.value, note: note.value });
    open.value = false;
    toast.add({ severity: "success", summary: "Application sent", detail: "The Accommodation Officer lets you know where you are placed.", life: 5000 });
  } catch (e) {
    toast.add({ severity: "error", summary: "Not sent", detail: e instanceof Error ? e.message : String(e), life: 8000 });
  } finally {
    busy.value = false;
  }
}
async function withdraw(name: string) {
  busy.value = true;
  try {
    state.value = await withdrawMyApplication(name);
    toast.add({ severity: "success", summary: "Application withdrawn", life: 3000 });
  } catch (e) {
    toast.add({ severity: "error", summary: "Not withdrawn", detail: e instanceof Error ? e.message : String(e), life: 8000 });
  } finally {
    busy.value = false;
  }
}
</script>

<template>
  <section v-if="state && (state.residences.length || state.applications.length)" class="block residence">
    <div class="head">
      <h2>Residence</h2>
      <EcButton v-if="!current && state.residences.length && state.academic_year" :label="`Apply for ${state.academic_year}`" size="sm" @click="open = true" />
    </div>
    <ul v-if="state.applications.length" class="history">
      <li v-for="a in state.applications" :key="a.name">
        <div class="line">
          <span>{{ a.academic_year }}<template v-if="a.residence">: {{ a.residence }}</template></span>
          <span class="ec-muted">{{ STATUS[a.status] ?? a.status }}</span>
        </div>
        <div class="sub">
          Applied {{ formatDate(a.applied_on) }}
          <template v-if="a.checked_in_on"> · in {{ formatDate(a.checked_in_on) }}</template>
          <template v-if="a.checked_out_on"> · out {{ formatDate(a.checked_out_on) }}</template>
          <template v-if="a.damage_amount"> · damage charged {{ formatMoney(a.damage_amount) }}</template>
          <EcButton v-if="a.status === 'Applied' || a.status === 'Allocated'" label="Withdraw" size="sm" variant="quiet-danger" :loading="busy" @click="withdraw(a.name)" />
        </div>
      </li>
    </ul>
  </section>

  <EcModal :open="open" :title="`Apply for a residence for ${state?.academic_year ?? ''}`" description="Places go first to the students the university's rules put first" @update:open="(v: boolean) => (open = v)">
    <div class="form">
      <EcField label="How far is your home from the campus?" for="res-distance" hint="In kilometres">
        <InputNumber v-model="distance" input-id="res-distance" :min="0" :max="5000" fluid />
      </EcField>
      <EcField label="Residence you prefer" for="res-preferred" hint="Optional">
        <Select v-model="preferred" input-id="res-preferred" :options="state?.residences ?? []" option-label="residence_name" option-value="name" show-clear fluid />
      </EcField>
      <EcField label="Anything the Accommodation Officer should know" for="res-note" hint="Optional">
        <Textarea id="res-note" v-model="note" rows="2" auto-resize fluid />
      </EcField>
    </div>
    <template #footer>
      <EcButton label="Cancel" variant="ghost" @click="open = false" />
      <EcButton label="Apply" variant="primary" :loading="busy" @click="apply" />
    </template>
  </EcModal>
</template>

<style scoped>
.residence {
  margin-bottom: 1.5rem;
}
h2 {
  margin: 0;
  font-size: 0.8rem;
  font-weight: 600;
  letter-spacing: 0.05em;
  text-transform: uppercase;
  color: var(--ec-muted);
}
.head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 1rem;
}
.form {
  display: grid;
  gap: 0.75rem;
}
.history {
  display: grid;
  gap: 0.6rem;
  margin: 0.5rem 0 0;
  padding: 0;
  list-style: none;
}
.line {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 0.75rem;
}
.sub {
  margin: 0.25rem 0 0;
  color: var(--ec-muted);
  font-size: 0.8rem;
}
</style>
