<script setup lang="ts">
import InputText from "primevue/inputtext";
import Message from "primevue/message";
import Textarea from "primevue/textarea";
import { useToast } from "primevue/usetoast";
import { computed, onMounted, ref } from "vue";
import { formatDate } from "@/core/format";
import EcButton from "@/core/ui/EcButton.vue";
import EcField from "@/core/ui/EcField.vue";
import EcModal from "@/core/ui/EcModal.vue";
import EcPanel from "@/core/ui/EcPanel.vue";
import EcSkeleton from "@/core/ui/EcSkeleton.vue";
import PageHeader from "@/core/ui/PageHeader.vue";
import { type LibraryHold, getLibraryHolds, liftLibraryHold, placeLibraryHold } from "./api";

/**
 * Library holds (educore.finance.library): unreturned books and unpaid fines. Until the Librarian lifts a hold the
 * student cannot register, get a transcript or graduate, and, where the university says so, cancel their studies.
 */
const toast = useToast();
const holds = ref<LibraryHold[] | null>(null);
const error = ref("");
const busy = ref(false);
const query = ref("");

async function load() {
  try {
    holds.value = (await getLibraryHolds()).holds;
  } catch (e) {
    error.value = e instanceof Error ? e.message : String(e);
  }
}
onMounted(load);
function failed(e: unknown) {
  toast.add({ severity: "error", summary: "Not done", detail: e instanceof Error ? e.message : String(e), life: 8000 });
}
const shown = computed(() => {
  const q = query.value.trim().toLowerCase();
  return (holds.value ?? []).filter((h) => !q || h.student.toLowerCase().includes(q) || (h.student_name ?? "").toLowerCase().includes(q));
});

const placing = ref(false);
const student = ref("");
const reason = ref("");
async function place() {
  busy.value = true;
  try {
    holds.value = (await placeLibraryHold(student.value.trim(), reason.value.trim())).holds;
    placing.value = false;
    student.value = reason.value = "";
    toast.add({ severity: "success", summary: "Hold placed", detail: "The student is told", life: 3000 });
  } catch (e) {
    failed(e);
  } finally {
    busy.value = false;
  }
}
const lifting = ref<LibraryHold | null>(null);
const note = ref("");
async function lift() {
  if (!lifting.value) return;
  busy.value = true;
  try {
    holds.value = (await liftLibraryHold(lifting.value.name, note.value.trim())).holds;
    lifting.value = null;
    note.value = "";
    toast.add({ severity: "success", summary: "Hold lifted", life: 3000 });
  } catch (e) {
    failed(e);
  } finally {
    busy.value = false;
  }
}
</script>

<template>
  <section class="page">
    <PageHeader title="Library holds" subtitle="Unreturned books and unpaid fines: the student cannot register, get a transcript or graduate until the hold is lifted">
      <template #actions>
        <EcButton label="Place a hold" size="sm" @click="placing = true" />
      </template>
    </PageHeader>
    <Message v-if="error" severity="error" :closable="false">{{ error }}</Message>
    <EcSkeleton v-if="!holds && !error" shape="list" :rows="4" />

    <EcPanel v-else-if="holds" :title="`Active holds (${holds.length})`" flush>
      <div class="search">
        <InputText v-model="query" placeholder="Find a student" aria-label="Find a student" fluid />
      </div>
      <p v-if="!shown.length" class="empty">{{ holds.length ? "No hold matches." : "No library holds at the moment." }}</p>
      <table v-else class="ec-table">
        <thead>
          <tr>
            <th>Student</th>
            <th>Reason</th>
            <th>Placed</th>
            <th></th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="h in shown" :key="h.name">
            <td>{{ h.student_name }}<span class="sub">{{ h.student }}</span></td>
            <td>{{ h.reason }}</td>
            <td>{{ formatDate(h.placed_on) }}<span class="sub">{{ h.placed_by_name }}</span></td>
            <td class="act"><EcButton label="Lift" size="sm" variant="ghost" @click="lifting = h" /></td>
          </tr>
        </tbody>
      </table>
    </EcPanel>

    <EcModal :open="placing" title="Place a library hold" description="The student is told the reason and that they should contact the library." size="sm" @update:open="(v: boolean) => (placing = v)">
      <div class="form">
        <EcField label="Student number" for="lib-student">
          <InputText id="lib-student" v-model="student" fluid />
        </EcField>
        <EcField label="Reason" for="lib-reason">
          <Textarea id="lib-reason" v-model="reason" rows="3" auto-resize fluid />
        </EcField>
      </div>
      <template #footer>
        <EcButton label="Cancel" variant="ghost" @click="placing = false" />
        <EcButton label="Place hold" :loading="busy" :disabled="!student.trim() || !reason.trim()" @click="place" />
      </template>
    </EcModal>

    <EcModal :open="!!lifting" :title="lifting ? `Lift the hold on ${lifting.student_name}` : ''" description="Say why: the books came back or the fine is paid." size="sm" @update:open="(v: boolean) => !v && (lifting = null)">
      <EcField label="Note" for="lib-note">
        <Textarea id="lib-note" v-model="note" rows="3" auto-resize fluid />
      </EcField>
      <template #footer>
        <EcButton label="Cancel" variant="ghost" @click="lifting = null" />
        <EcButton label="Lift hold" :loading="busy" :disabled="!note.trim()" @click="lift" />
      </template>
    </EcModal>
  </section>
</template>

<style scoped>
.page {
  display: grid;
  gap: 1rem;
}
.search {
  padding: 0.75rem 1rem 0;
  max-width: 24rem;
}
.empty {
  margin: 0;
  padding: 1rem;
  font-size: 0.875rem;
}
.sub {
  display: block;
  color: var(--ec-muted);
  font-size: 0.8125rem;
}
.act {
  text-align: right;
}
.form {
  display: grid;
  gap: 0.75rem;
}
</style>
