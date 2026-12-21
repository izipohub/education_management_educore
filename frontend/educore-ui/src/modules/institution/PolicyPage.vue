<script setup lang="ts">
import { FileText, Pencil } from "@lucide/vue";
import Checkbox from "primevue/checkbox";
import DatePicker from "primevue/datepicker";
import InputText from "primevue/inputtext";
import Select from "primevue/select";
import Textarea from "primevue/textarea";
import { useToast } from "primevue/usetoast";
import { computed, ref, watch } from "vue";
import { formatDate, fromIsoDate, toIsoDate } from "@/core/format";
import EcButton from "@/core/ui/EcButton.vue";
import EcField from "@/core/ui/EcField.vue";
import EcModal from "@/core/ui/EcModal.vue";
import EcPanel from "@/core/ui/EcPanel.vue";
import RecordPage from "@/core/ui/RecordPage.vue";
import StatusTag from "@/core/ui/StatusTag.vue";
import { committeeNames, listResolutions } from "./committees";
import { type Acknowledge, type Policy, type PolicyVersion, documentUrl, getPolicy, savePolicy, saveVersion, setStatus } from "./policies";

/**
 * A policy: what it covers, its versions (each approved document, when it took effect and the resolution that
 * approved it) and when it is reviewed next. The Registrar's office and Quality Assurance keep it.
 */
const props = defineProps<{ name: string }>();
const toast = useToast();
const data = ref<Policy | null>(null);
const error = ref("");

watch(
  () => props.name,
  async () => {
    data.value = null;
    error.value = "";
    try {
      data.value = await getPolicy(props.name);
    } catch (e) {
      error.value = e instanceof Error ? e.message : String(e);
    }
  },
  { immediate: true },
);

const saving = ref(false);
async function run(action: () => Promise<Policy>, done: string): Promise<boolean> {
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

const subtitle = computed(() => (data.value ? [data.value.code, data.value.category, data.value.owner_office].filter(Boolean).join(" · ") : ""));
const isCurrent = (v: PolicyVersion) => v.name === data.value?.current;
const upcoming = (v: PolicyVersion) => Boolean(v.effective_from && v.effective_from > toIsoDate(new Date()));

// a version
const editingVersion = ref<string | null | undefined>(undefined);
const version = ref({ version: "", approved_on: null as Date | null, effective_from: null as Date | null, resolution: null as string | null, changes: "" });
const file = ref<File | null>(null);
const editorial = ref(false);
const replacing = computed(() => Boolean(editingVersion.value && file.value && data.value?.versions.find((x) => x.name === editingVersion.value)?.has_document));
const resolutions = ref<{ value: string; label: string; resolved_on: string }[]>([]);
async function startVersion(v?: PolicyVersion) {
  version.value = {
    version: v?.version ?? "",
    approved_on: v?.approved_on ? fromIsoDate(v.approved_on) : null,
    effective_from: v?.effective_from ? fromIsoDate(v.effective_from) : null,
    resolution: v?.resolution ?? null,
    changes: v?.changes ?? "",
  };
  file.value = null;
  editorial.value = false;
  editingVersion.value = v ? v.name : null;
  const committee = data.value?.approving_committee;
  resolutions.value = committee ? await listResolutions(committee).catch(() => []) : [];
}
watch(
  () => version.value.resolution,
  (r) => {
    const chosen = resolutions.value.find((x) => x.value === r);
    if (chosen && !version.value.approved_on) version.value.approved_on = fromIsoDate(chosen.resolved_on);
  },
);
async function storeVersion() {
  const v = version.value;
  if (!data.value || !v.version.trim() || !v.effective_from) return;
  const values = {
    version: v.version,
    approved_on: v.approved_on ? toIsoDate(v.approved_on) : "",
    effective_from: toIsoDate(v.effective_from),
    resolution: v.resolution,
    changes: v.changes,
    editorial: editorial.value,
  };
  if (await run(() => saveVersion(data.value!.name, editingVersion.value ?? null, values, file.value), "Version saved")) editingVersion.value = undefined;
}

// the details
const committees = ref<string[]>([]);
const editingDetails = ref(false);
const details = ref({ title: "", code: "", category: "", owner_office: "", approving_committee: null as string | null, for_students: false, acknowledged_by: "Nobody" as Acknowledge, next_review: null as Date | null, summary: "" });
const acknowledgeOptions: Acknowledge[] = ["Nobody", "Staff", "Students", "Staff and students"];
async function startDetails() {
  const d = data.value!;
  details.value = {
    title: d.title,
    code: d.code ?? "",
    category: d.category,
    owner_office: d.owner_office ?? "",
    approving_committee: d.approving_committee,
    for_students: d.for_students,
    acknowledged_by: d.acknowledged_by ?? "Nobody",
    next_review: d.next_review ? fromIsoDate(d.next_review) : null,
    summary: d.summary ?? "",
  };
  editingDetails.value = true;
  if (!committees.value.length) committees.value = await committeeNames().catch(() => []);
}
async function storeDetails() {
  const d = details.value;
  if (!data.value || !d.title.trim()) return;
  const values = { ...d, code: d.code || null, owner_office: d.owner_office || null, summary: d.summary || null, next_review: d.next_review ? toIsoDate(d.next_review) : null };
  if (await run(() => savePolicy(data.value!.name, values), "Policy saved")) editingDetails.value = false;
}
async function toggleStatus() {
  const d = data.value;
  if (d) await run(() => setStatus(d.name, d.status === "Active" ? "Withdrawn" : "Active"), d.status === "Active" ? "Policy withdrawn" : "Policy back in force");
}
</script>

<template>
  <RecordPage :back="{ to: { name: 'policies' }, label: 'Policies' }" :title="data?.title" :subtitle="subtitle" :error="error">
    <template v-if="data" #tags>
      <StatusTag kind="policy" :value="data.status" />
      <StatusTag v-if="data.review && data.can_edit" kind="policy" :value="data.review" />
    </template>
    <template v-if="data">
      <EcPanel title="What it covers">
        <p class="summary">{{ data.summary ?? "No summary yet" }}</p>
        <template v-if="data.has_document" #footer>
          <a class="doc" :href="documentUrl(data.name)" target="_blank" rel="noopener"><FileText :size="15" aria-hidden="true" /> The policy in force (version {{ data.version }})</a>
        </template>
      </EcPanel>

      <EcPanel title="Versions" flush>
        <table class="ec-table">
          <thead>
            <tr>
              <th>Version</th>
              <th>Approved</th>
              <th>In force from</th>
              <th>Resolution</th>
              <th aria-hidden="true"></th>
            </tr>
          </thead>
          <tbody>
            <template v-for="v in data.versions" :key="v.name">
              <tr :class="{ past: !isCurrent(v) && !upcoming(v), 'has-changes': v.changes }">
                <td>
                  {{ v.version }}
                  <span v-if="isCurrent(v)" class="sub">In force</span>
                  <span v-else-if="upcoming(v)" class="sub">Takes effect on {{ formatDate(v.effective_from) }}</span>
                </td>
                <td class="ec-nowrap">{{ formatDate(v.approved_on) }}</td>
                <td class="ec-nowrap">{{ formatDate(v.effective_from) }}</td>
                <td>{{ v.resolution_reference ?? "" }}</td>
                <td class="num ec-nowrap">
                  <a v-if="v.has_document" class="doc" :href="documentUrl(data.name, v.name)" target="_blank" rel="noopener" :aria-label="`Version ${v.version} document`"><FileText :size="15" aria-hidden="true" /> Open</a>
                  <EcButton v-if="data.can_edit" :icon="Pencil" size="sm" variant="ghost" :aria-label="`Correct version ${v.version}`" @click="startVersion(v)" />
                </td>
              </tr>
              <tr v-if="v.changes" class="changes" :class="{ past: !isCurrent(v) && !upcoming(v) }">
                <td colspan="5"><span class="label">What changed</span> {{ v.changes }}</td>
              </tr>
              <tr v-if="v.corrections && data.can_edit" class="changes">
                <td colspan="5"><span class="label">Corrections</span> {{ v.corrections }}</td>
              </tr>
            </template>
            <tr v-if="!data.versions.length">
              <td colspan="5" class="ec-muted">No approved version yet</td>
            </tr>
          </tbody>
        </table>
        <template v-if="data.can_edit" #footer>
          <div class="actions"><EcButton label="Add an approved version" variant="secondary" @click="startVersion()" /></div>
        </template>
      </EcPanel>
    </template>

    <template v-if="data" #aside>
      <EcPanel title="Details">
        <dl class="ec-facts stacked">
          <div><dt>Approved by</dt><dd>{{ data.approving_committee ?? "Not set" }}</dd></div>
          <div><dt>Responsible office</dt><dd>{{ data.owner_office ?? "Not set" }}</dd></div>
          <div v-if="data.can_edit || data.next_review"><dt>Next review</dt><dd>{{ data.next_review ? formatDate(data.next_review) : "Not set" }}</dd></div>
          <div v-if="data.can_edit"><dt>Students and applicants</dt><dd>{{ data.for_students ? "See it" : "Staff only" }}</dd></div>
          <div v-if="data.can_edit"><dt>Accepted by</dt><dd>{{ data.acknowledged_by && data.acknowledged_by !== "Nobody" ? data.acknowledged_by : "Nobody is asked" }}</dd></div>
          <div v-if="data.acceptance"><dt>Version {{ data.acceptance.version }}</dt><dd>{{ data.acceptance.accepted }} accepted, {{ data.acceptance.waiting }} not yet</dd></div>
          <div v-if="data.withdrawn_on"><dt>Withdrawn</dt><dd>{{ formatDate(data.withdrawn_on) }}</dd></div>
        </dl>
        <template v-if="data.can_edit" #footer>
          <div class="aside-actions">
            <EcButton :label="data.status === 'Active' ? 'Withdraw' : 'Back in force'" variant="ghost" size="sm" :disabled="saving" @click="toggleStatus" />
            <EcButton label="Change" variant="ghost" size="sm" @click="startDetails" />
          </div>
        </template>
      </EcPanel>
    </template>
  </RecordPage>

  <EcModal :open="editingVersion !== undefined" :title="editingVersion ? 'Correct the version' : 'Add an approved version'" size="md" @update:open="(v: boolean) => !v && (editingVersion = undefined)">
    <div class="pair">
      <EcField label="Version" for="v-version">
        <InputText id="v-version" v-model="version.version" placeholder="e.g. 3.0" fluid />
      </EcField>
      <EcField :label="data?.approving_committee ? `${data.approving_committee} resolution` : 'Resolution'" for="v-resolution">
        <Select
          v-model="version.resolution"
          input-id="v-resolution"
          :options="resolutions"
          option-label="label"
          option-value="value"
          filter
          :placeholder="data?.approving_committee ? 'None recorded' : 'Set the approving committee first'"
          :empty-message="`Its secretary records the resolution under Committees`"
          show-clear
          fluid
        />
      </EcField>
    </div>
    <div class="pair">
      <EcField label="Approved on" for="v-approved">
        <DatePicker v-model="version.approved_on" input-id="v-approved" date-format="dd-mm-yy" :max-date="new Date()" show-icon show-clear fluid />
      </EcField>
      <EcField label="In force from" for="v-effective">
        <DatePicker v-model="version.effective_from" input-id="v-effective" date-format="dd-mm-yy" show-icon fluid />
      </EcField>
    </div>
    <EcField label="What changed" for="v-changes">
      <Textarea id="v-changes" v-model="version.changes" rows="2" auto-resize fluid />
    </EcField>
    <EcField :label="editingVersion ? 'Replace the document (optional)' : 'The approved document (PDF or Word)'" for="v-file">
      <input id="v-file" type="file" accept=".pdf,.doc,.docx" @change="(e) => (file = (e.target as HTMLInputElement).files?.[0] ?? null)" />
    </EcField>
    <div v-if="replacing" class="check">
      <Checkbox v-model="editorial" binary input-id="v-editorial" />
      <label for="v-editorial">An editorial correction only (a typo, a broken link). A changed text is a new version, approved again. The earlier file is kept.</label>
    </div>
    <template #footer>
      <EcButton label="Cancel" variant="ghost" @click="editingVersion = undefined" />
      <EcButton label="Save" variant="primary" :disabled="!version.version.trim() || !version.effective_from || (!editingVersion && !file) || (replacing && !editorial)" :loading="saving" @click="storeVersion" />
    </template>
  </EcModal>

  <EcModal :open="editingDetails" title="The policy" size="md" @update:open="(v: boolean) => (editingDetails = v)">
    <EcField label="Title" for="p-title">
      <InputText id="p-title" v-model="details.title" fluid />
    </EcField>
    <div class="pair">
      <EcField label="Code" for="p-code">
        <InputText id="p-code" v-model="details.code" fluid />
      </EcField>
      <EcField label="Category" for="p-category">
        <Select v-model="details.category" input-id="p-category" :options="data?.categories ?? []" fluid />
      </EcField>
    </div>
    <div class="pair">
      <EcField label="Approved by" for="p-committee">
        <Select v-model="details.approving_committee" input-id="p-committee" :options="committees" placeholder="Choose the committee" show-clear fluid />
      </EcField>
      <EcField label="Responsible office" for="p-office">
        <InputText id="p-office" v-model="details.owner_office" fluid />
      </EcField>
    </div>
    <EcField label="Next review" for="p-review">
      <DatePicker v-model="details.next_review" input-id="p-review" date-format="dd-mm-yy" show-icon show-clear fluid />
    </EcField>
    <EcField label="What it covers" for="p-summary">
      <Textarea id="p-summary" v-model="details.summary" rows="3" auto-resize fluid />
    </EcField>
    <div class="check">
      <Checkbox v-model="details.for_students" binary input-id="p-students" />
      <label for="p-students">Students and applicants see it</label>
    </div>
    <EcField label="Who must accept it" for="p-ack" hint="Asked once per version when they sign in">
      <Select v-model="details.acknowledged_by" input-id="p-ack" :options="acknowledgeOptions" fluid />
    </EcField>
    <template #footer>
      <EcButton label="Cancel" variant="ghost" @click="editingDetails = false" />
      <EcButton label="Save" variant="primary" :disabled="!details.title.trim()" :loading="saving" @click="storeDetails" />
    </template>
  </EcModal>
</template>

<style scoped>
.summary {
  margin: 0;
  font-size: 0.9375rem;
  line-height: 1.55;
  white-space: pre-line;
}

.sub {
  display: block;
  color: var(--ec-muted);
  font-size: 0.75rem;
}

.doc {
  display: inline-flex;
  align-items: center;
  gap: 0.3rem;
  margin-right: 0.5rem;
  color: var(--ec-accent);
  font-size: 0.8125rem;
  font-weight: 600;
}

.past td {
  color: var(--ec-muted);
}

.has-changes td {
  border-bottom: 0;
}

.changes td {
  padding-top: 0;
  color: var(--ec-muted);
  font-size: 0.8125rem;
}

.changes .label {
  margin-right: 0.4rem;
  font-weight: 600;
}

.actions,
.aside-actions {
  display: flex;
  justify-content: flex-end;
  gap: 0.25rem;
  width: 100%;
}

.pair {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 0.75rem;
}

.check {
  display: flex;
  align-items: center;
  gap: 0.6rem;
  margin-top: 0.5rem;
}
</style>
