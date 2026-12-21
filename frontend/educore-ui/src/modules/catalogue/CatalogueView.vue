<script setup lang="ts">
import InputNumber from "primevue/inputnumber";
import InputText from "primevue/inputtext";
import Message from "primevue/message";
import MultiSelect from "primevue/multiselect";
import Select from "primevue/select";
import Textarea from "primevue/textarea";
import ToggleSwitch from "primevue/toggleswitch";
import { useToast } from "primevue/usetoast";
import { computed, onMounted, ref } from "vue";
import { useRoute } from "vue-router";
import { formatDate, framework, frameworkTop } from "@/core/format";
import EcButton from "@/core/ui/EcButton.vue";
import EcField from "@/core/ui/EcField.vue";
import EcModal from "@/core/ui/EcModal.vue";
import EcPanel from "@/core/ui/EcPanel.vue";
import EcSkeleton from "@/core/ui/EcSkeleton.vue";
import EcTabs from "@/core/ui/EcTabs.vue";
import PageHeader from "@/core/ui/PageHeader.vue";
import {
  type CampusRow,
  type Catalogue,
  type Offering,
  type Proposal,
  type ProposalKind,
  type Unit,
  approveProposal,
  loadCatalogue,
  propose,
  returnProposal,
  saveCampus,
  saveOffering,
  saveUnit,
  withdrawProposal,
} from "./api";

/**
 * The catalogue: what the university teaches and where. The faculty proposes new courses and programmes and the
 * Dean approves them; the Registrar and faculty officers open programme offerings on each campus; the Registrar
 * keeps the faculties, departments and campuses. Nothing here is deleted: offerings, units and campuses are closed.
 */
type Tab = "proposals" | "offerings" | "structure";
const toast = useToast();
const route = useRoute();
const data = ref<Catalogue | null>(null);
const error = ref("");
const busy = ref(false);
const tab = ref<Tab>((["proposals", "offerings", "structure"] as Tab[]).includes(route.query.tab as Tab) ? (route.query.tab as Tab) : "proposals");

async function load() {
  try {
    data.value = await loadCatalogue();
  } catch (e) {
    error.value = e instanceof Error ? e.message : String(e);
  }
}
onMounted(load);

async function run(action: () => Promise<unknown>, done: string) {
  busy.value = true;
  try {
    await action();
    await load();
    toast.add({ severity: "success", summary: done, life: 3000 });
    return true;
  } catch (e) {
    toast.add({ severity: "error", summary: e instanceof Error ? e.message : String(e), life: 6000 });
    return false;
  } finally {
    busy.value = false;
  }
}

const waiting = computed(() => data.value?.proposals.filter((p) => p.can_decide).length ?? 0);
const tabs = computed(() => [
  { value: "proposals" as Tab, label: "New courses and programmes", count: waiting.value || undefined },
  { value: "offerings" as Tab, label: "Programme offerings", count: data.value?.offerings.length },
  { value: "structure" as Tab, label: "Faculties and campuses" },
]);
const unitName = (name: string | null) => data.value?.units.find((u) => u.name === name)?.department_name ?? name ?? "—";

// --- proposing --------------------------------------------------------------------------------------------
interface Draft {
  name: string | null;
  kind: ProposalKind;
  title: string;
  code: string;
  credits: number;
  nqf_level: number;
  department: string | null;
  rationale: string;
  qualification_type: string | null;
  duration_years: number;
  study_level: string;
}
const draft = ref<Draft | null>(null);
function openPropose(p?: Proposal) {
  draft.value = p
    ? {
        name: p.name,
        kind: p.kind,
        title: p.title,
        code: p.code,
        credits: p.credits,
        nqf_level: p.nqf_level,
        department: p.department,
        rationale: p.rationale,
        qualification_type: p.qualification_type,
        duration_years: p.duration_years ?? 3,
        study_level: p.study_level ?? "Undergraduate",
      }
    : {
        name: null,
        kind: "Course",
        title: "",
        code: "",
        credits: 12,
        nqf_level: 5,
        department: data.value?.my_units[0] ?? null,
        rationale: "",
        qualification_type: null,
        duration_years: 3,
        study_level: "Undergraduate",
      };
}
async function sendProposal() {
  const d = draft.value;
  if (!d) return;
  const { name, kind, ...values } = d;
  if (await run(() => propose(kind, values, name), name ? "Proposed again" : "Proposed for approval")) draft.value = null;
}

// --- deciding ---------------------------------------------------------------------------------------------
const returning = ref<Proposal | null>(null);
const note = ref("");
const approve = (p: Proposal) => run(() => approveProposal(p.name), `${p.code} added to the catalogue`);
async function sendBack() {
  const p = returning.value;
  if (p && (await run(() => returnProposal(p.name, note.value.trim()), "Returned to the proposer"))) {
    returning.value = null;
    note.value = "";
  }
}
const withdraw = (p: Proposal) => run(() => withdrawProposal(p.name), "Proposal withdrawn");

// --- offerings --------------------------------------------------------------------------------------------
const offering = ref<(Partial<Offering> & { is_active: boolean }) | null>(null);
function openOffering(o?: Offering) {
  offering.value = o
    ? { ...o, is_active: Boolean(o.is_active), notes: o.notes ?? "" }
    : { program: undefined, campus: data.value?.campuses.find((c) => !c.disabled)?.name, mode_of_study: "Full-time", intake_capacity: 0, notes: "", is_active: true };
}
async function keepOffering() {
  const o = offering.value;
  if (!o) return;
  const { name, ...values } = o;
  if (await run(() => saveOffering({ ...values, is_active: o.is_active ? 1 : 0 }, name), name ? "Offering saved" : "Offering opened")) offering.value = null;
}

// --- structure --------------------------------------------------------------------------------------------
const unit = ref<(Partial<Unit> & { disabled: boolean; campuses: string[] }) | null>(null);
function openUnit(u?: Unit) {
  unit.value = u ? { ...u, disabled: Boolean(u.disabled), campuses: [...u.campuses] } : { department_name: "", code: "", unit_type: "Academic Department", parent_department: null, disabled: false, campuses: [] };
}
async function keepUnit() {
  const u = unit.value;
  if (!u) return;
  const { name, ...values } = u;
  if (await run(() => saveUnit({ ...values, disabled: u.disabled ? 1 : 0 }, name), "Unit saved")) unit.value = null;
}
const parents = computed(() => (data.value?.units ?? []).filter((u) => ["Faculty", "School", "Administrative Division"].includes(u.unit_type) && u.name !== unit.value?.name));

const campus = ref<(Partial<CampusRow> & { disabled: boolean }) | null>(null);
function openCampus(c?: CampusRow) {
  campus.value = c ? { ...c, disabled: Boolean(c.disabled) } : { campus_name: "", campus_code: "", city: "", region: "", disabled: false };
}
async function keepCampus() {
  const c = campus.value;
  if (!c) return;
  const { name, ...values } = c;
  if (await run(() => saveCampus({ ...values, disabled: c.disabled ? 1 : 0 }, name), "Campus saved")) campus.value = null;
}
</script>

<template>
  <section class="page">
    <PageHeader title="Catalogue" subtitle="New courses and programmes, where each programme is offered, and the faculties and campuses">
      <template v-if="data" #actions>
        <EcButton v-if="tab === 'proposals' && data.can.propose" label="Propose a course or programme" variant="primary" @click="openPropose()" />
        <EcButton v-if="tab === 'offerings' && data.can.offerings" label="Open an offering" variant="primary" @click="openOffering()" />
        <template v-if="tab === 'structure' && data.can.structure">
          <EcButton label="Add a campus" variant="secondary" @click="openCampus()" />
          <EcButton label="Add a unit" variant="primary" @click="openUnit()" />
        </template>
      </template>
    </PageHeader>
    <Message v-if="error" severity="error" :closable="false">{{ error }}</Message>
    <div v-else-if="!data" class="card"><EcSkeleton shape="lines" :rows="6" label="Loading" /></div>
    <template v-else>
      <EcTabs v-model="tab" :tabs="tabs" label="Catalogue" />

      <EcPanel v-if="tab === 'proposals'" title="New courses and programmes" note="Proposed by the faculty, approved by the Dean. A new programme's courses come through a curriculum version." flush>
        <p v-if="!data.proposals.length" class="empty ec-muted">No proposals yet.</p>
        <table v-else class="ec-table">
          <thead>
            <tr><th>Proposal</th><th>Unit</th><th>Proposed</th><th>Status</th><th></th></tr>
          </thead>
          <tbody>
            <tr v-for="p in data.proposals" :key="p.name" :class="{ off: p.status === 'Withdrawn' }">
              <td>
                {{ p.code }} · {{ p.title }}
                <span class="sub">
                  {{ p.kind }} · {{ p.credits }} credits · {{ framework() }} {{ p.nqf_level }}
                  <template v-if="p.kind === 'Programme'"> · {{ p.qualification_type }}, {{ p.duration_years }} years</template>
                </span>
                <span class="sub">{{ p.rationale }}</span>
              </td>
              <td>{{ unitName(p.department) }}</td>
              <td>{{ p.proposed_by_name }}<span class="sub">{{ formatDate(p.proposed_on) }}</span></td>
              <td>
                {{ p.status }}
                <span v-if="p.status === 'Returned' && p.note" class="sub warn">{{ p.note }}</span>
                <span v-if="p.status === 'Approved' && p.created_name" class="sub">In the catalogue as {{ p.created_name }}</span>
              </td>
              <td class="act">
                <template v-if="p.can_decide">
                  <EcButton label="Return" variant="ghost" size="sm" @click="returning = p" />
                  <EcButton label="Approve" variant="primary" size="sm" :loading="busy" @click="approve(p)" />
                </template>
                <template v-if="p.mine && (p.status === 'Proposed' || p.status === 'Returned')">
                  <EcButton label="Withdraw" variant="ghost" size="sm" :loading="busy" @click="withdraw(p)" />
                  <EcButton v-if="p.status === 'Returned'" label="Change" variant="secondary" size="sm" @click="openPropose(p)" />
                </template>
              </td>
            </tr>
          </tbody>
        </table>
      </EcPanel>

      <EcPanel v-else-if="tab === 'offerings'" title="Programme offerings" note="A programme on a campus in a mode of study. A closed offering takes no new applications." flush>
        <p v-if="!data.offerings.length" class="empty ec-muted">No programme offerings yet.</p>
        <table v-else class="ec-table">
          <thead>
            <tr><th>Programme</th><th>Campus</th><th>Mode</th><th class="num">Intake capacity</th><th></th></tr>
          </thead>
          <tbody>
            <tr v-for="o in data.offerings" :key="o.name" :class="{ off: !o.is_active }">
              <td>
                {{ o.program }}<span v-if="o.code" class="ec-muted"> · {{ o.code }}</span>
                <span v-if="!o.is_active" class="sub">Closed to new applications</span>
                <span v-if="o.notes" class="sub">{{ o.notes }}</span>
              </td>
              <td>{{ o.campus }}</td>
              <td>{{ o.mode_of_study }}</td>
              <td class="num">{{ o.intake_capacity || "No limit" }}</td>
              <td class="act"><EcButton v-if="data.can.offerings" label="Edit" variant="ghost" size="sm" @click="openOffering(o)" /></td>
            </tr>
          </tbody>
        </table>
      </EcPanel>

      <template v-else>
        <EcPanel title="Faculties, schools and departments" flush>
          <p v-if="!data.units.length" class="empty ec-muted">No units yet.</p>
          <table v-else class="ec-table">
            <thead>
              <tr><th>Unit</th><th>Part of</th><th>Campuses</th><th></th></tr>
            </thead>
            <tbody>
              <tr v-for="u in data.units" :key="u.name" :class="{ off: u.disabled }">
                <td>{{ u.department_name }}<span v-if="u.code" class="ec-muted"> · {{ u.code }}</span><span class="sub">{{ u.unit_type }}<template v-if="u.disabled"> · closed</template></span></td>
                <td>{{ unitName(u.parent_department) }}</td>
                <td>{{ u.campuses.join(", ") || "—" }}</td>
                <td class="act"><EcButton v-if="data.can.structure" label="Edit" variant="ghost" size="sm" @click="openUnit(u)" /></td>
              </tr>
            </tbody>
          </table>
        </EcPanel>
        <EcPanel title="Campuses" flush>
          <table class="ec-table">
            <thead>
              <tr><th>Campus</th><th>Code</th><th>Where</th><th></th></tr>
            </thead>
            <tbody>
              <tr v-for="c in data.campuses" :key="c.name" :class="{ off: c.disabled }">
                <td>{{ c.campus_name }}<span v-if="c.disabled" class="sub">Closed</span></td>
                <td>{{ c.campus_code ?? "—" }}</td>
                <td>{{ [c.city, c.region].filter(Boolean).join(", ") || "—" }}</td>
                <td class="act"><EcButton v-if="data.can.structure" label="Edit" variant="ghost" size="sm" @click="openCampus(c)" /></td>
              </tr>
            </tbody>
          </table>
        </EcPanel>
      </template>
    </template>
  </section>

  <EcModal :open="draft !== null" :title="draft?.name ? `Change ${draft.code}` : 'Propose a course or programme'" description="The Dean approves it; you can't approve your own proposal." size="lg" @update:open="(v: boolean) => !v && (draft = null)">
    <div v-if="draft && data" class="form">
      <div class="grid">
        <EcField label="Kind" for="cp-kind">
          <Select v-model="draft.kind" input-id="cp-kind" :options="['Course', 'Programme']" :disabled="!!draft.name" fluid />
        </EcField>
        <EcField label="Unit" for="cp-unit">
          <Select v-model="draft.department" input-id="cp-unit" :options="data.my_units" :option-label="(n: string) => unitName(n)" fluid />
        </EcField>
      </div>
      <div class="grid three">
        <EcField label="Title" for="cp-title"><InputText id="cp-title" v-model="draft.title" fluid /></EcField>
        <EcField label="Code" for="cp-code"><InputText id="cp-code" v-model="draft.code" maxlength="12" fluid /></EcField>
        <EcField label="Credits" for="cp-credits"><InputNumber v-model="draft.credits" input-id="cp-credits" :min="1" fluid /></EcField>
      </div>
      <div class="grid">
        <EcField :label="`${framework()} level`" for="cp-nqf"><InputNumber v-model="draft.nqf_level" input-id="cp-nqf" :min="1" :max="frameworkTop()" fluid /></EcField>
        <EcField v-if="draft.kind === 'Programme'" label="Qualification type" for="cp-qual">
          <Select v-model="draft.qualification_type" input-id="cp-qual" :options="data.options.qualification_types" fluid />
        </EcField>
      </div>
      <div v-if="draft.kind === 'Programme'" class="grid">
        <EcField label="Minimum duration (years)" for="cp-years"><InputNumber v-model="draft.duration_years" input-id="cp-years" :min="0.5" :step="0.5" :min-fraction-digits="0" :max-fraction-digits="1" fluid /></EcField>
        <EcField label="Study level" for="cp-level"><Select v-model="draft.study_level" input-id="cp-level" :options="data.options.study_levels" fluid /></EcField>
      </div>
      <EcField label="Why the university should teach it" for="cp-why" hint="Need, demand, fit with the faculty's plan">
        <Textarea id="cp-why" v-model="draft.rationale" rows="4" auto-resize fluid />
      </EcField>
    </div>
    <template #footer>
      <EcButton label="Cancel" variant="ghost" @click="draft = null" />
      <EcButton label="Propose" variant="primary" :loading="busy" :disabled="!draft?.title.trim() || !draft?.code.trim() || !draft?.rationale.trim() || !draft?.department" @click="sendProposal" />
    </template>
  </EcModal>

  <EcModal :open="returning !== null" :title="returning ? `Return ${returning.code}` : ''" description="The proposer can change it and propose it again." @update:open="(v: boolean) => !v && (returning = null)">
    <EcField label="What should change" for="cp-note"><Textarea id="cp-note" v-model="note" rows="3" auto-resize fluid /></EcField>
    <template #footer>
      <EcButton label="Cancel" variant="ghost" @click="returning = null" />
      <EcButton label="Return" variant="primary" :loading="busy" :disabled="!note.trim()" @click="sendBack" />
    </template>
  </EcModal>

  <EcModal :open="offering !== null" :title="offering?.name ? offering.program ?? '' : 'Open a programme offering'" @update:open="(v: boolean) => !v && (offering = null)">
    <div v-if="offering && data" class="form">
      <template v-if="!offering.name">
        <EcField label="Programme" for="po-programme"><Select v-model="offering.program" input-id="po-programme" :options="data.programmes" filter fluid /></EcField>
        <div class="grid">
          <EcField label="Campus" for="po-campus">
            <Select v-model="offering.campus" input-id="po-campus" :options="data.campuses.filter((c) => !c.disabled)" option-label="campus_name" option-value="name" fluid />
          </EcField>
          <EcField label="Mode of study" for="po-mode"><Select v-model="offering.mode_of_study" input-id="po-mode" :options="data.options.modes" fluid /></EcField>
        </div>
      </template>
      <EcField label="Intake capacity" for="po-capacity" hint="0 for no limit">
        <InputNumber v-model="offering.intake_capacity" input-id="po-capacity" :min="0" fluid />
      </EcField>
      <EcField label="Notes" for="po-notes" hint="Optional"><Textarea id="po-notes" v-model="offering.notes" rows="2" auto-resize fluid /></EcField>
      <EcField v-if="offering.name" label="Open to new applications" for="po-active"><ToggleSwitch v-model="offering.is_active" input-id="po-active" /></EcField>
    </div>
    <template #footer>
      <EcButton label="Cancel" variant="ghost" @click="offering = null" />
      <EcButton label="Save" variant="primary" :loading="busy" :disabled="!offering?.name && (!offering?.program || !offering?.campus)" @click="keepOffering" />
    </template>
  </EcModal>

  <EcModal :open="unit !== null" :title="unit?.name ? unit.department_name ?? '' : 'Add a unit'" @update:open="(v: boolean) => !v && (unit = null)">
    <div v-if="unit && data" class="form">
      <div class="grid three">
        <EcField label="Name" for="un-name"><InputText id="un-name" v-model="unit.department_name" :disabled="!!unit.name" fluid /></EcField>
        <EcField label="Code" for="un-code"><InputText id="un-code" v-model="unit.code" fluid /></EcField>
        <EcField label="Type" for="un-type"><Select v-model="unit.unit_type" input-id="un-type" :options="data.options.unit_types" fluid /></EcField>
      </div>
      <EcField label="Part of" for="un-parent">
        <Select v-model="unit.parent_department" input-id="un-parent" :options="parents" option-label="department_name" option-value="name" show-clear fluid />
      </EcField>
      <EcField label="Campuses" for="un-campuses">
        <MultiSelect v-model="unit.campuses" input-id="un-campuses" :options="data.campuses" option-label="campus_name" option-value="name" display="chip" fluid />
      </EcField>
      <EcField v-if="unit.name" label="Closed" for="un-off" hint="Kept for its records; offered for nothing new"><ToggleSwitch v-model="unit.disabled" input-id="un-off" /></EcField>
    </div>
    <template #footer>
      <EcButton label="Cancel" variant="ghost" @click="unit = null" />
      <EcButton label="Save" variant="primary" :loading="busy" :disabled="!unit?.department_name?.trim() || !unit?.code?.trim()" @click="keepUnit" />
    </template>
  </EcModal>

  <EcModal :open="campus !== null" :title="campus?.name ? campus.campus_name ?? '' : 'Add a campus'" @update:open="(v: boolean) => !v && (campus = null)">
    <div v-if="campus" class="form">
      <div class="grid">
        <EcField label="Name" for="ca-name"><InputText id="ca-name" v-model="campus.campus_name" :disabled="!!campus.name" fluid /></EcField>
        <EcField label="Code" for="ca-code"><InputText id="ca-code" v-model="campus.campus_code" fluid /></EcField>
      </div>
      <div class="grid">
        <EcField label="Town or city" for="ca-city"><InputText id="ca-city" v-model="campus.city" fluid /></EcField>
        <EcField label="Region" for="ca-region"><InputText id="ca-region" v-model="campus.region" fluid /></EcField>
      </div>
      <EcField v-if="campus.name" label="Closed" for="ca-off"><ToggleSwitch v-model="campus.disabled" input-id="ca-off" /></EcField>
    </div>
    <template #footer>
      <EcButton label="Cancel" variant="ghost" @click="campus = null" />
      <EcButton label="Save" variant="primary" :loading="busy" :disabled="!campus?.campus_name?.trim() || !campus?.campus_code?.trim()" @click="keepCampus" />
    </template>
  </EcModal>
</template>

<style scoped>
.page {
  display: grid;
  gap: 1rem;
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

.sub.warn {
  color: var(--ec-danger, #b42318);
}

.off {
  opacity: 0.6;
}

.num {
  text-align: right;
}

.act {
  text-align: right;
  white-space: nowrap;
}

.act :deep(button + button) {
  margin-left: 0.4rem;
}

.form {
  display: grid;
  gap: 0.75rem;
}

.grid {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 0.75rem;
}

.grid.three {
  grid-template-columns: 2fr 1fr 1fr;
}
</style>
