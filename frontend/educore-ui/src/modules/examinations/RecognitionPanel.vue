<script setup lang="ts">
import InputText from "primevue/inputtext";
import Select from "primevue/select";
import Textarea from "primevue/textarea";
import { useToast } from "primevue/usetoast";
import { computed, ref, watch } from "vue";
import { formatDate } from "@/core/format";
import EcButton from "@/core/ui/EcButton.vue";
import EcField from "@/core/ui/EcField.vue";
import EcModal from "@/core/ui/EcModal.vue";
import EcPanel from "@/core/ui/EcPanel.vue";
import StatusTag from "@/core/ui/StatusTag.vue";
import {
  type Recognition,
  type RecognitionKind,
  type StudentRecognition,
  approveRecognition,
  rejectRecognition,
  requestRecognition,
  studentRecognition,
} from "./recognition";

/**
 * A student's exemptions, credit transfers and earlier results. An exemption or credit transfer is requested by the
 * registry, a faculty or the examinations office and approved by someone else who holds the approval (the Registrar
 * by default), with the meeting that decided. Once approved it counts as a pass of the module.
 */
const props = defineProps<{ student: string }>();
const emit = defineEmits<{ changed: [] }>();
const toast = useToast();
const data = ref<StudentRecognition | null>(null);
const busy = ref(false);

async function load() {
  data.value = null;
  try {
    data.value = await studentRecognition(props.student);
  } catch {
    // not this person's to see: the panel stays hidden
  }
}
watch(() => props.student, load, { immediate: true });

async function run(call: () => Promise<StudentRecognition>, message: string) {
  busy.value = true;
  try {
    data.value = await call();
    toast.add({ severity: "success", summary: message, life: 2500 });
    emit("changed");
    return true;
  } catch (e) {
    toast.add({ severity: "error", summary: "Not done", detail: e instanceof Error ? e.message : String(e), life: 8000 });
    return false;
  } finally {
    busy.value = false;
  }
}

const KINDS: { value: RecognitionKind; label: string }[] = [
  { value: "Exemption", label: "Exemption" },
  { value: "Credit transfer", label: "Credit transfer from another institution" },
];
const courses = computed(() => (data.value?.courses ?? []).map((c) => ({ value: c.name, label: c.code ? `${c.code} ${c.name}` : c.name })));
const where = (r: Recognition) =>
  r.kind === "Earlier result"
    ? [r.academic_year, r.final_mark ?? "", r.grade ?? "", r.result ?? ""].filter((v) => v !== "" && v !== null).join(" ")
    : [r.from_module, r.from_institution, r.from_year].filter(Boolean).join(", ");

// requesting
const requesting = ref(false);
const form = ref({ course: null as string | null, kind: "Exemption" as RecognitionKind, from_institution: "", from_module: "", from_year: "", reason: "" });
function openRequest() {
  form.value = { course: null, kind: "Exemption", from_institution: "", from_module: "", from_year: "", reason: "" };
  requesting.value = true;
}
const requestReady = computed(() => Boolean(form.value.course && form.value.reason.trim() && (form.value.kind !== "Credit transfer" || form.value.from_institution.trim())));
async function confirmRequest() {
  const f = form.value;
  if (!f.course) return;
  const ok = await run(
    () =>
      requestRecognition({
        student: props.student,
        course: f.course as string,
        kind: f.kind,
        reason: f.reason.trim(),
        from_institution: f.from_institution.trim() || null,
        from_module: f.from_module.trim() || null,
        from_year: f.from_year.trim() || null,
      }),
    "Sent for approval",
  );
  if (ok) requesting.value = false;
}

// deciding
const acting = ref<Recognition | null>(null);
const approving = ref(true);
const board = ref("");
const note = ref("");
function openAct(r: Recognition, approve: boolean) {
  acting.value = r;
  approving.value = approve;
  board.value = "";
  note.value = "";
}
async function confirmAct() {
  const r = acting.value;
  if (!r) return;
  const ok = approving.value
    ? await run(() => approveRecognition(r.name, board.value.trim(), note.value.trim() || undefined), "Approved and the student told")
    : await run(() => rejectRecognition(r.name, note.value.trim()), "Rejected");
  if (ok) acting.value = null;
}
const actReady = computed(() => (approving.value ? Boolean(board.value.trim()) : Boolean(note.value.trim())));
</script>

<template>
  <EcPanel v-if="data && (data.rows.length || data.can_request)" title="Exemptions and credit transfers" flush>
    <template v-if="data.can_request" #note>
      <EcButton label="Request" size="sm" @click="openRequest" />
    </template>
    <table v-if="data.rows.length" class="ec-table">
      <thead>
        <tr><th>Module</th><th>Kind</th><th>From</th><th>Status</th></tr>
      </thead>
      <tbody>
        <tr v-for="r in data.rows" :key="r.name">
          <td>{{ r.course }}<div class="ec-muted">{{ r.code }}</div></td>
          <td>
            {{ r.kind }}
            <div v-if="r.reason" class="ec-muted">{{ r.reason }}</div>
            <div v-if="r.decision_note" class="ec-muted">Decision: {{ r.decision_note }}</div>
          </td>
          <td>{{ where(r) }}</td>
          <td>
            <StatusTag kind="recognition" :value="r.status" />
            <div class="ec-muted">
              <template v-if="r.decided_on">{{ r.board_reference ?? r.decided_by }}, {{ formatDate(r.decided_on) }}</template>
              <template v-else-if="r.requested_on">{{ r.requested_by }}, {{ formatDate(r.requested_on) }}</template>
            </div>
            <div v-if="r.can_decide" class="acts">
              <button type="button" class="act" @click="openAct(r, false)">Reject</button>
              <button type="button" class="act" @click="openAct(r, true)">Approve</button>
            </div>
          </td>
        </tr>
      </tbody>
    </table>
    <p v-else class="none ec-muted">None</p>
  </EcPanel>

  <EcModal :open="requesting" title="Request an exemption or credit transfer" description="Someone who holds the approval decides, and the student is told" @update:open="(v: boolean) => (requesting = v)">
    <div class="form">
      <EcField label="Module" for="rr-course">
        <Select v-model="form.course" input-id="rr-course" :options="courses" option-label="label" option-value="value" filter fluid />
      </EcField>
      <EcField label="Kind" for="rr-kind">
        <Select v-model="form.kind" input-id="rr-kind" :options="KINDS" option-label="label" option-value="value" fluid />
      </EcField>
      <EcField :label="form.kind === 'Credit transfer' ? 'Institution' : 'Institution or qualification'" for="rr-inst">
        <InputText id="rr-inst" v-model="form.from_institution" fluid />
      </EcField>
      <div class="pair">
        <EcField label="Module passed there" for="rr-module">
          <InputText id="rr-module" v-model="form.from_module" fluid />
        </EcField>
        <EcField label="Year" for="rr-year">
          <InputText id="rr-year" v-model="form.from_year" fluid />
        </EcField>
      </div>
      <EcField label="Reason" for="rr-reason">
        <Textarea id="rr-reason" v-model="form.reason" rows="2" auto-resize fluid />
      </EcField>
    </div>
    <template #footer>
      <EcButton label="Cancel" variant="ghost" @click="requesting = false" />
      <EcButton label="Send for approval" variant="primary" :loading="busy" :disabled="!requestReady" @click="confirmRequest" />
    </template>
  </EcModal>

  <EcModal :open="acting !== null" :title="approving ? 'Approve' : 'Reject'" :description="acting ? `${acting.student_name}: ${acting.kind.toLowerCase()} for ${acting.course}` : undefined" @update:open="(v: boolean) => !v && (acting = null)">
    <div class="form">
      <EcField v-if="approving" label="Meeting that decided" for="rr-board" hint="E.g. Senate, 20-01-2027">
        <InputText id="rr-board" v-model="board" fluid />
      </EcField>
      <EcField :label="approving ? 'Note' : 'Why'" for="rr-note">
        <Textarea id="rr-note" v-model="note" rows="2" auto-resize fluid />
      </EcField>
    </div>
    <template #footer>
      <EcButton label="Cancel" variant="ghost" @click="acting = null" />
      <EcButton :label="approving ? 'Approve' : 'Reject'" :variant="approving ? 'primary' : 'danger'" :loading="busy" :disabled="!actReady" @click="confirmAct" />
    </template>
  </EcModal>
</template>

<style scoped>
.form {
  display: grid;
  gap: 0.85rem;
}

.pair {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 0.75rem;
}

.acts {
  display: flex;
  gap: 0.75rem;
  margin-top: 0.25rem;
}

.act {
  padding: 0;
  border: 0;
  background: none;
  color: var(--ec-accent);
  font: inherit;
  font-size: 0.75rem;
  font-weight: 600;
  cursor: pointer;
}

.none {
  margin: 0;
  padding: 1rem 1.25rem;
}
</style>
