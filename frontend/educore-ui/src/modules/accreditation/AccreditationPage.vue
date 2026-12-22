<script setup lang="ts">
import { FileText, Pencil } from "@lucide/vue";
import DatePicker from "primevue/datepicker";
import InputNumber from "primevue/inputnumber";
import InputText from "primevue/inputtext";
import Select from "primevue/select";
import Textarea from "primevue/textarea";
import { useToast } from "primevue/usetoast";
import { computed, ref, watch } from "vue";
import { formatDate, framework, frameworkTop, fromIsoDate, toIsoDate } from "@/core/format";
import EcButton from "@/core/ui/EcButton.vue";
import EcField from "@/core/ui/EcField.vue";
import EcModal from "@/core/ui/EcModal.vue";
import EcPanel from "@/core/ui/EcPanel.vue";
import RecordPage from "@/core/ui/RecordPage.vue";
import StatusTag from "@/core/ui/StatusTag.vue";
import {
  type AccreditationRecord,
  DECISIONS,
  type Decision,
  type Programme,
  voidRecord,
  getProgramme,
  letterUrl,
  saveQualification,
  saveRecord,
} from "./api";

/**
 * One programme's accreditation: each body's decisions (a renewal is a new decision), whether it may take each intake,
 * its qualification, and its courses' NQF levels and credits as the curriculum version for new intakes sets them (a
 * change to those is a new version). Quality Assurance keeps the records and the qualification; everyone else reads.
 */
const props = defineProps<{ name: string }>();
const toast = useToast();
const data = ref<Programme | null>(null);
const error = ref("");

watch(
  () => props.name,
  async () => {
    data.value = null;
    error.value = "";
    try {
      data.value = await getProgramme(props.name);
    } catch (e) {
      error.value = e instanceof Error ? e.message : String(e);
    }
  },
  { immediate: true },
);

const saving = ref(false);
async function run(action: () => Promise<Programme>, done: string): Promise<boolean> {
  saving.value = true;
  try {
    data.value = await action();
    toast.add({ severity: "success", summary: done, life: 2500 });
    return true;
  } catch (e) {
    toast.add({ severity: "error", summary: "Not saved", detail: e instanceof Error ? e.message : String(e), life: 8000 });
    return false;
  } finally {
    saving.value = false;
  }
}

const subtitle = computed(() => (data.value ? [data.value.code, data.value.faculty].filter(Boolean).join(" · ") : ""));
const period = (r: AccreditationRecord) => {
  if (!r.valid_from) return "";
  return r.valid_until ? `${formatDate(r.valid_from)} to ${formatDate(r.valid_until)}` : `From ${formatDate(r.valid_from)}`;
};
/** a reference such as NQA/ACC/BNS/2023 may wrap after a slash, not inside a part */
const breakable = (reference: string | null) => (reference ?? "").replaceAll("/", "/\u200b");
const closedIntakes = computed(() => (data.value?.intakes ?? []).filter((i) => i.blockers.length));

// a decision of a body: new, or corrected
const editing = ref<string | null | undefined>(undefined); // undefined: closed; null: a new one
const form = ref({
  body: "",
  status: "Accredited" as Decision,
  reference: "",
  nqf_level: null as number | null,
  accredited_on: null as Date | null,
  valid_from: null as Date | null,
  valid_until: null as Date | null,
  conditions: "",
});
const file = ref<File | null>(null);
const date = (d: string | null) => (d ? fromIsoDate(d) : null);
function startRecord(r?: AccreditationRecord, renew = false) {
  form.value = {
    body: r?.body ?? data.value?.records[0]?.body ?? "",
    status: renew ? "Accredited" : (r?.status ?? "Accredited"),
    reference: renew ? "" : (r?.reference ?? ""),
    nqf_level: r?.nqf_level ?? data.value?.nqf_level ?? null,
    accredited_on: renew ? null : date(r?.accredited_on ?? null),
    valid_from: renew ? null : date(r?.valid_from ?? null),
    valid_until: renew ? null : date(r?.valid_until ?? null),
    conditions: renew ? "" : (r?.conditions ?? ""),
  };
  file.value = null;
  editing.value = r && !renew ? r.name : null;
}
async function storeRecord() {
  const f = form.value;
  const iso = (d: Date | null) => (d ? toIsoDate(d) : "");
  const ok = await run(
    () =>
      saveRecord(
        props.name,
        editing.value ?? null,
        {
          body: f.body,
          status: f.status,
          reference: f.reference,
          nqf_level: f.nqf_level,
          conditions: f.conditions,
          accredited_on: iso(f.accredited_on),
          valid_from: iso(f.valid_from),
          valid_until: iso(f.valid_until),
        },
        file.value,
      ),
    "Decision saved",
  );
  if (ok) editing.value = undefined;
}
// a record entered by mistake: kept, marked as entered in error, no longer counted (never deleted)
const voiding = ref(false);
const voidReason = ref("");
async function storeVoid() {
  if (editing.value && voidReason.value.trim() && (await run(() => voidRecord(editing.value as string, voidReason.value), "Marked as entered in error"))) {
    voiding.value = false;
    editing.value = undefined;
  }
}

// the qualification
const editingQualification = ref(false);
const qualification = ref({ type: null as string | null, nqf: null as number | null, credits: null as number | null });
function startQualification() {
  const d = data.value;
  qualification.value = { type: d?.qualification ?? null, nqf: d?.nqf_level ?? null, credits: d?.credits ?? null };
  editingQualification.value = true;
}
async function storeQualification() {
  const q = qualification.value;
  if (await run(() => saveQualification(props.name, q.type, q.nqf, q.credits), "Qualification saved")) editingQualification.value = false;
}

const courseCredits = computed(() => (data.value?.courses ?? []).reduce((sum, c) => sum + (c.credits || 0), 0));
</script>

<template>
  <RecordPage :back="{ to: { name: 'accreditation' }, label: 'Accreditation' }" :title="data?.name" :subtitle="subtitle" :error="error">
    <template v-if="data" #tags><StatusTag kind="accreditation" :value="data.state" /></template>
    <template v-if="data">
      <EcPanel title="Accreditation" flush>
        <template v-if="closedIntakes.length || data.gaps.length" #note>
          <span class="ec-muted">{{ closedIntakes.length ? `Not taking the ${closedIntakes.map((i) => i.academic_year).join(", ")} intake` : "Not accredited today" }}</span>
        </template>
        <ul v-if="data.gaps.length" class="gaps">
          <li v-for="g in data.gaps" :key="g">{{ g }}</li>
        </ul>
        <table class="ec-table">
          <thead>
            <tr>
              <th>Body</th>
              <th>Decision</th>
              <th>Reference</th>
              <th>Effective</th>
              <th aria-hidden="true"></th>
            </tr>
          </thead>
          <tbody>
            <template v-for="r in data.records" :key="r.name">
            <tr :class="{ past: !r.in_force, 'has-conditions': r.conditions }">
              <td>{{ r.body }}</td>
              <td>{{ r.status }}<span v-if="r.nqf_level" class="sub">{{ framework() }} {{ r.nqf_level }}</span></td>
              <td>{{ breakable(r.reference) }}</td>
              <td>{{ period(r) }}</td>
              <td class="num ec-nowrap">
                <a v-if="r.has_letter" class="letter" :href="letterUrl(r.name)" target="_blank" rel="noopener" :aria-label="`Letter ${r.reference ?? r.body}`"><FileText :size="15" aria-hidden="true" /> Letter</a>
                <template v-if="data.can_edit">
                  <EcButton label="Renew" size="sm" variant="ghost" :aria-label="`Renew ${r.body}`" @click="startRecord(r, true)" />
                  <EcButton :icon="Pencil" size="sm" variant="ghost" :aria-label="`Correct ${r.body} ${r.reference ?? ''}`" @click="startRecord(r)" />
                </template>
              </td>
            </tr>
            <tr v-if="r.conditions" class="conditions" :class="{ past: !r.in_force }">
              <td colspan="5"><span class="label">Conditions</span> {{ r.conditions }}</td>
            </tr>
            </template>
            <tr v-if="!data.records.length">
              <td colspan="5" class="ec-muted">No accreditation recorded</td>
            </tr>
          </tbody>
        </table>
        <template v-if="data.can_edit" #footer>
          <div class="actions">
            <EcButton label="Record a decision" variant="secondary" @click="startRecord()" />
          </div>
        </template>
      </EcPanel>

      <EcPanel title="Courses" :note="`${data.version ? `${data.version}, ` : ''}${courseCredits} credits`" flush>
        <table class="ec-table">
          <thead>
            <tr>
              <th>Code</th>
              <th>Course</th>
              <th class="num">Year</th>
              <th class="num">{{ framework() }}</th>
              <th class="num">Credits</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="c in data.courses" :key="c.course">
              <td class="ec-nowrap">{{ c.code }}</td>
              <td>{{ c.course_name }}</td>
              <td class="num">{{ c.year }}</td>
              <td class="num">{{ c.nqf_level ?? "" }}</td>
              <td class="num">{{ c.credits || "" }}</td>
            </tr>
          </tbody>
        </table>
      </EcPanel>
    </template>

    <template v-if="data" #aside>
      <EcPanel title="Qualification">
        <dl class="ec-facts stacked">
          <div><dt>Type</dt><dd>{{ data.qualification ?? "Not set" }}</dd></div>
          <div><dt>{{ framework() }} level</dt><dd>{{ data.nqf_level ?? "Not set" }}</dd></div>
          <div><dt>Total credits</dt><dd>{{ data.credits ?? "Not set" }}</dd></div>
          <div v-if="data.duration"><dt>Minimum duration</dt><dd>{{ data.duration }} years</dd></div>
        </dl>
        <template v-if="data.can_edit" #footer>
          <EcButton label="Change" variant="ghost" size="sm" @click="startQualification" />
        </template>
      </EcPanel>
      <EcPanel v-if="data.intakes.length" title="Intakes">
        <dl class="ec-facts stacked">
          <div v-for="i in data.intakes" :key="i.academic_year">
            <dt>{{ i.academic_year }}</dt>
            <dd>{{ i.blockers.length ? "Not taking new students" : "Taking new students" }}</dd>
          </div>
        </dl>
      </EcPanel>
    </template>
  </RecordPage>

  <EcModal :open="editing !== undefined" :title="editing ? 'Correct the decision' : 'Record a decision'" @update:open="(v: boolean) => !v && (editing = undefined)">
    <EcField label="Accrediting body" for="r-body">
      <InputText id="r-body" v-model="form.body" fluid />
    </EcField>
    <div class="pair">
      <EcField label="Decision" for="r-status">
        <Select v-model="form.status" input-id="r-status" :options="[...DECISIONS]" fluid />
      </EcField>
      <EcField label="Reference" for="r-reference">
        <InputText id="r-reference" v-model="form.reference" fluid />
      </EcField>
    </div>
    <div class="pair">
      <EcField label="Decided on" for="r-decided">
        <DatePicker v-model="form.accredited_on" input-id="r-decided" date-format="dd-mm-yy" show-icon fluid />
      </EcField>
      <EcField :label="`${framework()} level registered`" for="r-nqf">
        <InputNumber v-model="form.nqf_level" input-id="r-nqf" :min="1" :max="frameworkTop()" :use-grouping="false" fluid />
      </EcField>
    </div>
    <div class="pair">
      <EcField label="Effective from" for="r-from">
        <DatePicker v-model="form.valid_from" input-id="r-from" date-format="dd-mm-yy" show-icon fluid />
      </EcField>
      <EcField label="Effective until" for="r-until">
        <DatePicker v-model="form.valid_until" input-id="r-until" date-format="dd-mm-yy" show-icon :min-date="form.valid_from ?? undefined" fluid />
      </EcField>
    </div>
    <EcField label="Conditions" for="r-conditions">
      <Textarea id="r-conditions" v-model="form.conditions" rows="2" auto-resize fluid />
    </EcField>
    <EcField label="Letter" for="r-letter">
      <input id="r-letter" type="file" accept=".pdf,.jpg,.jpeg,.png" @change="(e) => (file = (e.target as HTMLInputElement).files?.[0] ?? null)" />
    </EcField>
    <template #footer>
      <EcButton v-if="editing" label="Entered in error" variant="quiet-danger" :disabled="saving" class="remove" @click="(voidReason = ''), (voiding = true)" />
      <EcButton label="Cancel" variant="ghost" @click="editing = undefined" />
      <EcButton label="Save" variant="primary" :disabled="!form.body.trim()" :loading="saving" @click="storeRecord" />
    </template>
  </EcModal>

  <EcModal :open="editingQualification" title="Qualification" @update:open="(v: boolean) => (editingQualification = v)">
    <EcField label="Type" for="q-type">
      <Select v-model="qualification.type" input-id="q-type" :options="data?.qualification_types ?? []" show-clear fluid />
    </EcField>
    <div class="pair">
      <EcField :label="`${framework()} level`" for="q-nqf">
        <InputNumber v-model="qualification.nqf" input-id="q-nqf" :min="1" :max="frameworkTop()" :use-grouping="false" fluid />
      </EcField>
      <EcField label="Total credits" for="q-credits">
        <InputNumber v-model="qualification.credits" input-id="q-credits" :min="0" :use-grouping="false" fluid />
      </EcField>
    </div>
    <template #footer>
      <EcButton label="Cancel" variant="ghost" @click="editingQualification = false" />
      <EcButton label="Save" variant="primary" :loading="saving" @click="storeQualification" />
    </template>
  </EcModal>


  <EcModal :open="voiding" title="Entered in error" description="The record is kept, marked as entered in error, and no longer counts towards the programme's accreditation." @update:open="(v: boolean) => (voiding = v)">
    <EcField label="What was wrong" for="void-reason">
      <Textarea id="void-reason" v-model="voidReason" rows="2" auto-resize placeholder="e.g. Another programme's letter" fluid />
    </EcField>
    <template #footer>
      <EcButton label="Cancel" variant="ghost" @click="voiding = false" />
      <EcButton label="Mark as entered in error" variant="danger" :disabled="!voidReason.trim()" :loading="saving" @click="storeVoid" />
    </template>
  </EcModal>
</template>

<style scoped>
.sub {
  display: block;
  color: var(--ec-muted);
  font-size: 0.75rem;
}

.has-conditions td {
  border-bottom: 0;
}

.conditions td {
  padding-top: 0;
  color: var(--ec-muted);
  font-size: 0.8125rem;
}

.conditions .label {
  margin-right: 0.4rem;
  font-weight: 600;
}

.past td {
  color: var(--ec-muted);
}

.gaps {
  margin: 0;
  padding: 0.75rem 1rem 0.75rem 2rem;
  border-bottom: 1px solid var(--ec-border);
  font-size: 0.875rem;
}

.letter {
  display: inline-flex;
  align-items: center;
  gap: 0.3rem;
  margin-right: 0.5rem;
  color: var(--ec-accent);
  font-size: 0.8125rem;
  font-weight: 600;
  text-decoration: none;
}

.actions {
  display: flex;
  gap: 0.5rem;
  justify-content: flex-end;
  width: 100%;
}

.pair {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 0.75rem;
}

.remove {
  margin-right: auto;
}
</style>
