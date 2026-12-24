<script setup lang="ts">
import Textarea from "primevue/textarea";
import { useToast } from "primevue/usetoast";
import { onMounted, ref } from "vue";
import { formatDate, formatMoney } from "@/core/format";
import EcButton from "@/core/ui/EcButton.vue";
import EcField from "@/core/ui/EcField.vue";
import EcModal from "@/core/ui/EcModal.vue";
import { type MyBursaries, applyForBursary, coverLabel, getMyBursaries, withdrawMyBursary } from "./api";

/** Bursaries the student may apply to now, and their applications */
const toast = useToast();
const state = ref<MyBursaries | null>(null);
const applying = ref<MyBursaries["open"][number] | null>(null);
const motivation = ref("");
const file = ref<File | null>(null);
const busy = ref(false);

onMounted(async () => {
  state.value = await getMyBursaries().catch(() => null);
});

const STATUS: Record<string, string> = {
  Applied: "Being considered",
  Recommended: "Being considered",
  Awarded: "Awarded: taken off your fees once the year is invoiced",
  Declined: "Not awarded",
  Withdrawn: "Withdrawn",
};
const applied = (scheme: string) => state.value?.applications.some((a) => a.scheme === scheme && ["Applied", "Recommended", "Awarded"].includes(a.status));

function pick(event: Event) {
  file.value = (event.target as HTMLInputElement).files?.[0] ?? null;
}
async function send() {
  busy.value = true;
  try {
    state.value = await applyForBursary(applying.value!.name, motivation.value, file.value);
    applying.value = null;
    motivation.value = "";
    file.value = null;
    toast.add({ severity: "success", summary: "Application sent", detail: "Financial Aid lets you know the outcome.", life: 5000 });
  } catch (e) {
    toast.add({ severity: "error", summary: "Not sent", detail: e instanceof Error ? e.message : String(e), life: 8000 });
  } finally {
    busy.value = false;
  }
}
async function withdraw(name: string) {
  busy.value = true;
  try {
    state.value = await withdrawMyBursary(name);
  } catch (e) {
    toast.add({ severity: "error", summary: "Not withdrawn", detail: e instanceof Error ? e.message : String(e), life: 8000 });
  } finally {
    busy.value = false;
  }
}
</script>

<template>
  <section v-if="state && (state.open.length || state.applications.length)" class="block bursary">
    <h2>Bursaries</h2>
    <ul class="list">
      <li v-for="s in state.open" :key="s.name">
        <div class="line">
          <span>{{ s.scheme_name }}<template v-if="s.funder_name">, from {{ s.funder_name }}</template></span>
          <EcButton v-if="!applied(s.name)" label="Apply" size="sm" @click="applying = s" />
        </div>
        <p class="sub">
          {{ coverLabel(s, formatMoney) }} for {{ s.academic_year }}<template v-if="s.closes_on"> · closes {{ formatDate(s.closes_on) }}</template>
        </p>
        <p v-if="s.criteria" class="sub">{{ s.criteria }}</p>
      </li>
      <li v-for="a in state.applications" :key="a.name">
        <div class="line">
          <span>{{ a.scheme_name }}, {{ a.academic_year }}</span>
          <span class="ec-muted">{{ STATUS[a.status] ?? a.status }}</span>
        </div>
        <p class="sub">
          Applied {{ formatDate(a.applied_on) }}<template v-if="a.decision_note && a.status === 'Declined'"> · {{ a.decision_note }}</template>
          <EcButton v-if="a.status === 'Applied' || a.status === 'Recommended'" label="Withdraw" size="sm" variant="quiet-danger" :loading="busy" @click="withdraw(a.name)" />
        </p>
      </li>
    </ul>
  </section>

  <EcModal :open="!!applying" :title="`Apply for ${applying?.scheme_name ?? ''}`" :description="applying?.criteria ?? undefined" @update:open="(v: boolean) => !v && (applying = null)">
    <div class="form">
      <EcField label="Why are you applying?" for="bur-motivation">
        <Textarea id="bur-motivation" v-model="motivation" rows="4" auto-resize fluid />
      </EcField>
      <EcField label="Supporting document" for="bur-file" hint="A PDF, JPG or PNG of up to 5 MB, such as proof of household income">
        <input id="bur-file" type="file" accept=".pdf,.jpg,.jpeg,.png" @change="pick" />
      </EcField>
    </div>
    <template #footer>
      <EcButton label="Cancel" variant="ghost" @click="applying = null" />
      <EcButton label="Apply" variant="primary" :loading="busy" :disabled="!motivation.trim()" @click="send" />
    </template>
  </EcModal>
</template>

<style scoped>
.bursary {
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
.form {
  display: grid;
  gap: 0.75rem;
}
.list {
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
