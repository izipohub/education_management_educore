<script setup lang="ts">
import InputNumber from "primevue/inputnumber";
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
import type { Entry } from "./api";
import {
  type Amendment,
  type AmendmentKind,
  type ClassAmendments,
  type Sitting,
  KINDS,
  approveAmendment,
  classAmendments,
  raiseAmendment,
  recommendAmendment,
  rejectAmendment,
} from "./amendments";

/**
 * Changes to a class's published results: a correction of an error, a re-mark or an appeal. Raised by the lecturer
 * or the examinations office, recommended by the department (someone other than the lecturer), and approved on the
 * examination board's decision. Every step is kept with who and when; the student is told of the outcome.
 */
const props = defineProps<{ group: string; entries: Entry[]; published: boolean }>();
const emit = defineEmits<{ changed: [] }>();
const toast = useToast();
const data = ref<ClassAmendments | null>(null);
const busy = ref(false);

async function load() {
  data.value = null;
  try {
    data.value = await classAmendments(props.group);
  } catch {
    // not this person's to see: the panel stays hidden
  }
}
watch(() => [props.group, props.published], load, { immediate: true });

async function run(call: () => Promise<ClassAmendments>, message: string) {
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

const marks = (ca: number | null, exam: number | null) => [ca !== null ? `CA ${ca}` : "", exam !== null ? `exam ${exam}` : ""].filter(Boolean).join(", ");
const outcome = (a: Amendment, side: "old" | "new") => {
  const final = side === "old" ? a.old_final_mark : a.new_final_mark;
  const result = side === "old" ? a.old_result : a.new_result;
  return [final ?? "", result ?? ""].filter((v) => v !== "").join(" ");
};

// raising a change
const raising = ref(false);
const form = ref<{ student: string | null; kind: AmendmentKind; sitting: Sitting; ca_mark: number | null; exam_mark: number | null; reason: string; service_request: string }>({
  student: null,
  kind: "Correction",
  sitting: "Main",
  ca_mark: null,
  exam_mark: null,
  reason: "",
  service_request: "",
});
const students = computed(() => props.entries.filter((e) => !e.withdrawn).map((e) => ({ value: e.student, label: `${e.student_name} (${e.student})` })));
const sittingsOf = computed<Sitting[]>(() => (form.value.student ? (data.value?.sittings[form.value.student] ?? ["Main"]) : ["Main"]));
const picked = computed(() => props.entries.find((e) => e.student === form.value.student));
watch(
  () => form.value.student,
  () => {
    const e = picked.value;
    form.value.sitting = sittingsOf.value[sittingsOf.value.length - 1] ?? "Main";
    form.value.ca_mark = e?.ca_mark ?? null;
    form.value.exam_mark = examOf(e, form.value.sitting);
  },
);
watch(
  () => form.value.sitting,
  (s) => (form.value.exam_mark = examOf(picked.value, s)),
);
function examOf(e: Entry | undefined, s: Sitting) {
  if (!e) return null;
  if (s === "Special") return e.special_exam_mark ?? null;
  if (s === "Supplementary") return e.supp_exam_mark ?? null;
  return e.exam_mark ?? null;
}
function openRaise() {
  form.value = { student: null, kind: "Correction", sitting: "Main", ca_mark: null, exam_mark: null, reason: "", service_request: "" };
  raising.value = true;
}
async function confirmRaise() {
  const f = form.value;
  if (!f.student) return;
  const ok = await run(
    () =>
      raiseAmendment(props.group, {
        student: f.student as string,
        kind: f.kind,
        sitting: f.sitting,
        reason: f.reason.trim(),
        ca_mark: f.ca_mark,
        exam_mark: f.exam_mark,
        service_request: f.service_request.trim() || null,
      }),
    "Sent to the department",
  );
  if (ok) raising.value = false;
}

// recommending (the department may adjust the marks), rejecting, approving
const acting = ref<Amendment | null>(null);
const action = ref<"recommend" | "reject" | "approve">("recommend");
const ca = ref<number | null>(null);
const exam = ref<number | null>(null);
const note = ref("");
const board = ref("");
function openAct(a: Amendment, kind: "recommend" | "reject" | "approve") {
  acting.value = a;
  action.value = kind;
  ca.value = a.new_ca_mark;
  exam.value = a.new_exam_mark;
  note.value = "";
  board.value = "";
}
async function confirmAct() {
  const a = acting.value;
  if (!a) return;
  let ok = false;
  if (action.value === "recommend") ok = await run(() => recommendAmendment(a.name, { ca_mark: ca.value, exam_mark: exam.value, note: note.value.trim() || undefined }), "Sent to the examination board");
  else if (action.value === "reject") ok = await run(() => rejectAmendment(a.name, note.value.trim()), "Rejected");
  else ok = await run(() => approveAmendment(a.name, board.value.trim(), note.value.trim() || undefined), "Result changed and the student told");
  if (ok) acting.value = null;
}
const actTitle = computed(() => ({ recommend: "Recommend the change", reject: "Reject the change", approve: "Approve the change" })[action.value]);
const actReady = computed(() => (action.value === "reject" ? Boolean(note.value.trim()) : action.value === "approve" ? Boolean(board.value.trim()) : true));
</script>

<template>
  <EcPanel v-if="data && (data.amendments.length || data.can_raise)" title="Changes to published results" flush>
    <template v-if="data.can_raise" #note>
      <EcButton label="Raise a change" size="sm" @click="openRaise" />
    </template>
    <table v-if="data.amendments.length" class="ec-table">
      <thead>
        <tr><th>Student</th><th>Change</th><th>From</th><th>To</th><th>Status</th></tr>
      </thead>
      <tbody>
        <tr v-for="a in data.amendments" :key="a.name">
          <td>{{ a.student_name }}<div class="ec-muted">{{ a.student }}</div></td>
          <td>
            {{ a.kind }}<template v-if="a.sitting !== 'Main'">, {{ a.sitting.toLowerCase() }} examination</template>
            <div class="ec-muted">{{ a.reason }}</div>
            <div v-if="a.recommendation" class="ec-muted">Department: {{ a.recommendation }}</div>
            <div v-if="a.decision_note" class="ec-muted">Decision: {{ a.decision_note }}</div>
          </td>
          <td>{{ outcome(a, "old") }}<div class="ec-muted">{{ marks(a.old_ca_mark, a.old_exam_mark) }}</div></td>
          <td>{{ outcome(a, "new") }}<div class="ec-muted">{{ marks(a.new_ca_mark, a.new_exam_mark) }}</div></td>
          <td>
            <StatusTag kind="amendment" :value="a.status" />
            <div class="ec-muted">
              <template v-if="a.decided_on">{{ a.board_reference ?? a.decided_by }}, {{ formatDate(a.decided_on) }}</template>
              <template v-else-if="a.recommended_on">{{ a.recommended_by }}, {{ formatDate(a.recommended_on) }}</template>
              <template v-else-if="a.requested_on">{{ a.requested_by }}, {{ formatDate(a.requested_on) }}</template>
            </div>
            <div v-if="a.can_recommend || a.can_decide" class="acts">
              <button type="button" class="act" @click="openAct(a, 'reject')">Reject</button>
              <button v-if="a.can_recommend" type="button" class="act" @click="openAct(a, 'recommend')">Recommend</button>
              <button v-if="a.can_decide" type="button" class="act" @click="openAct(a, 'approve')">Approve</button>
            </div>
          </td>
        </tr>
      </tbody>
    </table>
    <p v-else class="none ec-muted">No changes asked for</p>
  </EcPanel>

  <EcModal :open="raising" title="Raise a change to a result" description="The department recommends it and the examination board approves it before the result changes" @update:open="(v: boolean) => (raising = v)">
    <div class="form">
      <EcField label="Student" for="am-student">
        <Select v-model="form.student" input-id="am-student" :options="students" option-label="label" option-value="value" filter fluid />
      </EcField>
      <EcField label="Kind" for="am-kind" hint="A re-mark or appeal must be asked for within the university's time limit">
        <Select v-model="form.kind" input-id="am-kind" :options="KINDS" option-label="label" option-value="value" fluid />
      </EcField>
      <EcField v-if="sittingsOf.length > 1" label="Examination" for="am-sitting">
        <Select v-model="form.sitting" input-id="am-sitting" :options="sittingsOf" fluid />
      </EcField>
      <div class="pair">
        <EcField label="CA" for="am-ca">
          <InputNumber v-model="form.ca_mark" input-id="am-ca" :min="0" :max="100" :max-fraction-digits="1" fluid />
        </EcField>
        <EcField label="Examination mark" for="am-exam">
          <InputNumber v-model="form.exam_mark" input-id="am-exam" :min="0" :max="100" :max-fraction-digits="1" fluid />
        </EcField>
      </div>
      <EcField label="Reason" for="am-reason">
        <Textarea id="am-reason" v-model="form.reason" rows="2" auto-resize fluid />
      </EcField>
      <EcField label="Student's request" for="am-request" hint="The results query the student lodged, if any">
        <InputText id="am-request" v-model="form.service_request" fluid />
      </EcField>
    </div>
    <template #footer>
      <EcButton label="Cancel" variant="ghost" @click="raising = false" />
      <EcButton label="Send to the department" variant="primary" :loading="busy" :disabled="!form.student || !form.reason.trim()" @click="confirmRaise" />
    </template>
  </EcModal>

  <EcModal :open="acting !== null" :title="actTitle" :description="acting ? `${acting.student_name}: ${acting.kind.toLowerCase()}, ${outcome(acting, 'old')} to ${outcome(acting, 'new')}` : undefined" @update:open="(v: boolean) => !v && (acting = null)">
    <div class="form">
      <div v-if="action === 'recommend'" class="pair">
        <EcField label="CA" for="act-ca">
          <InputNumber v-model="ca" input-id="act-ca" :min="0" :max="100" :max-fraction-digits="1" fluid />
        </EcField>
        <EcField label="Examination mark" for="act-exam" hint="As the department recommends">
          <InputNumber v-model="exam" input-id="act-exam" :min="0" :max="100" :max-fraction-digits="1" fluid />
        </EcField>
      </div>
      <EcField v-if="action === 'approve'" label="Examination board meeting" for="act-board" hint="E.g. Faculty Examination Board, 20-01-2027">
        <InputText id="act-board" v-model="board" fluid />
      </EcField>
      <EcField :label="action === 'reject' ? 'Why' : 'Note'" for="act-note" :hint="action === 'reject' ? 'The student is told for a re-mark or appeal' : undefined">
        <Textarea id="act-note" v-model="note" rows="2" auto-resize fluid />
      </EcField>
    </div>
    <template #footer>
      <EcButton label="Cancel" variant="ghost" @click="acting = null" />
      <EcButton :label="action === 'reject' ? 'Reject' : action === 'approve' ? 'Approve' : 'Recommend'" :variant="action === 'reject' ? 'danger' : 'primary'" :loading="busy" :disabled="!actReady" @click="confirmAct" />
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
