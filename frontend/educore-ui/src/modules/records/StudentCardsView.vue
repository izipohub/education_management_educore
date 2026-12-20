<script setup lang="ts">
import { IdCard } from "@lucide/vue";
import Checkbox from "primevue/checkbox";
import Message from "primevue/message";
import Select from "primevue/select";
import { computed, ref, watch } from "vue";
import { printStudentCards } from "@/core/documents";
import EcPanel from "@/core/ui/EcPanel.vue";
import PageHeader from "@/core/ui/PageHeader.vue";
import { type CardsWaiting, cardsWaiting } from "./api";

/** The card desk: students registered this year without a card. Those with a photograph are printed in a batch,
 * one card a page; the others need their photograph taken first (on their record). */
const data = ref<CardsWaiting | null>(null);
const campus = ref<string | null>(null);
const chosen = ref<string[]>([]);
const error = ref("");
const loading = ref(false);

async function load() {
  loading.value = true;
  error.value = "";
  try {
    data.value = await cardsWaiting(campus.value ?? undefined);
    chosen.value = data.value.ready.map((r) => r.name);
  } catch (e) {
    error.value = e instanceof Error ? e.message : String(e);
  } finally {
    loading.value = false;
  }
}
watch(campus, load, { immediate: true });

const all = computed({
  get: () => !!data.value?.ready.length && chosen.value.length === data.value.ready.length,
  set: (v: boolean) => (chosen.value = v ? (data.value?.ready.map((r) => r.name) ?? []) : []),
});
const printing = ref(false);
/** the batch is issued when printed (POST): the PDF downloads for the card printer, and the list reloads */
async function print() {
  if (!chosen.value.length) return;
  printing.value = true;
  error.value = "";
  try {
    await printStudentCards(chosen.value.slice(0, 200));
    await load();
  } catch (e) {
    error.value = e instanceof Error ? e.message : String(e);
  } finally {
    printing.value = false;
  }
}
</script>

<template>
  <section class="page">
    <PageHeader title="Student cards" :subtitle="data?.academic_year ? `Students registered for ${data.academic_year} without a card for the year` : 'Students registered without a card'">
      <Select v-if="(data?.campuses.length ?? 0) > 1" v-model="campus" :options="data?.campuses ?? []" placeholder="All campuses" show-clear size="small" aria-label="Campus" />
    </PageHeader>
    <Message v-if="error" severity="error" :closable="false">{{ error }}</Message>

    <EcPanel v-if="data" title="Ready to print" :note="`${data.ready.length} with a photograph`" flush>
      <table v-if="data.ready.length" class="ec-table">
        <thead>
          <tr>
            <th class="pick"><Checkbox v-model="all" binary aria-label="Choose all" /></th>
            <th>Student</th><th>Programme</th><th>Campus</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="r in data.ready" :key="r.name">
            <td class="pick"><Checkbox v-model="chosen" :value="r.name" :aria-label="`Choose ${r.student_name}`" /></td>
            <td><RouterLink class="link" :to="{ name: 'student-record', params: { name: r.name } }">{{ r.student_name }}</RouterLink><div class="ec-muted">{{ r.name }}</div></td>
            <td>{{ r.program }}</td>
            <td>{{ r.campus?.replace(" Campus", "") }}</td>
          </tr>
        </tbody>
      </table>
      <p v-else class="none ec-muted">No student is waiting for a card</p>
      <template v-if="data.ready.length" #footer>
        <button type="button" class="print" :class="{ disabled: !chosen.length || printing }" :disabled="!chosen.length || printing" @click="print">
          <IdCard :size="16" aria-hidden="true" /> {{ printing ? "Printing…" : `Issue and print ${chosen.length} ${chosen.length === 1 ? "card" : "cards"}` }}
        </button>
        <span v-if="chosen.length > 200" class="ec-muted"> · the first 200 are printed; print the rest next</span>
      </template>
    </EcPanel>

    <EcPanel v-if="data?.no_photo.length" title="Photograph needed" :note="`${data.no_photo.length} without a photograph`" flush>
      <table class="ec-table">
        <tbody>
          <tr v-for="r in data.no_photo" :key="r.name">
            <td><RouterLink class="link" :to="{ name: 'student-record', params: { name: r.name } }">{{ r.student_name }}</RouterLink><div class="ec-muted">{{ r.name }}</div></td>
            <td>{{ r.program }}</td>
            <td>{{ r.campus?.replace(" Campus", "") }}</td>
          </tr>
        </tbody>
      </table>
    </EcPanel>
  </section>
</template>

<style scoped>
.page {
  display: grid;
  gap: 1rem;
}
.pick {
  width: 2.5rem;
}
.none {
  margin: 0;
  padding: 1rem;
}
.link {
  color: var(--ec-accent);
  font-weight: 600;
  text-decoration: none;
}
.print {
  border: 0;
  background: none;
  padding: 0;
  font: inherit;
  cursor: pointer;
  display: inline-flex;
  align-items: center;
  gap: 0.45rem;
  color: var(--ec-accent);
  font-weight: 600;
  text-decoration: none;
}
.print.disabled {
  pointer-events: none;
  opacity: 0.5;
}
</style>
