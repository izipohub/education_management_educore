<script setup lang="ts">
import Checkbox from "primevue/checkbox";
import DatePicker from "primevue/datepicker";
import InputNumber from "primevue/inputnumber";
import InputText from "primevue/inputtext";
import Message from "primevue/message";
import Select from "primevue/select";
import Textarea from "primevue/textarea";
import { useToast } from "primevue/usetoast";
import { computed, onMounted, ref, watch } from "vue";
import { useRoute } from "vue-router";
import { formatDate, formatMoney } from "@/core/format";
import EcButton from "@/core/ui/EcButton.vue";
import EcField from "@/core/ui/EcField.vue";
import EcModal from "@/core/ui/EcModal.vue";
import EcPanel from "@/core/ui/EcPanel.vue";
import EcSkeleton from "@/core/ui/EcSkeleton.vue";
import PageHeader from "@/core/ui/PageHeader.vue";
import {
  type BursariesOverview,
  type BursaryApplication,
  type Scheme,
  type SchemeDetail,
  award,
  coverLabel,
  declineAward,
  documentUrl,
  getBursaries,
  getScheme,
  notSelected,
  recommend,
  renew,
  saveScheme,
  scoreApplication,
  setSchemeStatus,
} from "./api";

/**
 * Bursaries: Financial Aid's schemes, the applications to each ranked by score and last year's results, and
 * renewals; the award holder (the approval matrix's "Bursary awards") awards or declines what Financial Aid recommends.
 */
const route = useRoute();
const toast = useToast();
const data = ref<BursariesOverview | null>(null);
const detail = ref<SchemeDetail | null>(null);
const selected = ref<string | null>(null);
const error = ref("");
const busy = ref(false);

async function load() {
  try {
    data.value = await getBursaries();
    if (!selected.value) {
      const wanted = route.query.tab === "award" && data.value.to_award.length ? data.value.schemes.find((s) => s.scheme_name === data.value!.to_award[0].scheme_name) : null;
      selected.value = (wanted ?? data.value.schemes.find((s) => s.status === "Open") ?? data.value.schemes[0])?.name ?? null;
    }
  } catch (e) {
    error.value = e instanceof Error ? e.message : String(e);
  }
}
onMounted(load);
watch(selected, async (name) => {
  detail.value = name ? await getScheme(name).catch(() => null) : null;
});

async function run<T>(action: () => Promise<T>, done: string, after?: (r: T) => void) {
  busy.value = true;
  try {
    const result = await action();
    after?.(result);
    toast.add({ severity: "success", summary: done, life: 3000 });
    return true;
  } catch (e) {
    toast.add({ severity: "error", summary: "Not saved", detail: e instanceof Error ? e.message : String(e), life: 8000 });
    return false;
  } finally {
    busy.value = false;
  }
}
const onDetail = (r: SchemeDetail) => (detail.value = r);
const onOverview = (r: BursariesOverview) => (data.value = r);

// schemes
const editing = ref<Partial<Scheme> | null>(null);
async function keep() {
  const s = editing.value!;
  const fields: Partial<Scheme> = {
    scheme_name: s.scheme_name, funder: s.funder ?? null, academic_year: s.academic_year, campus: s.campus ?? null, cover_type: s.cover_type,
    cover_value: s.cover_value, places: s.places, closes_on: s.closes_on ?? null, renew_pass_rate: s.renew_pass_rate, criteria: s.criteria ?? null, disabled: s.disabled,
  };
  if (await run(() => saveScheme(fields, s.name), "Scheme saved", (r) => {
    data.value = r;
    if (r.saved) selected.value = r.saved;
  })) {
    editing.value = null;
    if (selected.value) detail.value = await getScheme(selected.value);
  }
}
const closesOn = computed({
  get: () => (editing.value?.closes_on ? new Date(editing.value.closes_on) : null),
  set: (d: Date | null) => {
    if (editing.value) editing.value.closes_on = d ? `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}` : null;
  },
});
async function status(s: Scheme, to: Scheme["status"]) {
  await run(() => setSchemeStatus(s.name, to), to === "Open" ? "Taking applications" : "Applications closed", onOverview);
  if (selected.value) detail.value = await getScheme(selected.value);
}

// one application
type Act = "score" | "recommend" | "not_selected" | "award" | "decline";
const acting = ref<{ app: BursaryApplication; act: Act } | null>(null);
const value = ref(0);
const note = ref("");
const ACT_TITLE: Record<Act, string> = { score: "Score", recommend: "Recommend", not_selected: "Turn down", award: "Award", decline: "Do not award" };
const noteNeeded = computed(() => acting.value?.act === "not_selected" || acting.value?.act === "decline");
function open(app: BursaryApplication, act: Act) {
  acting.value = { app, act };
  value.value = app.score ?? 0;
  note.value = act === "score" || act === "recommend" ? (app.officer_note ?? "") : "";
}
async function act() {
  const { app, act: kind } = acting.value!;
  const n = note.value.trim() || null;
  const call = {
    score: () => scoreApplication(app.name, value.value, n),
    recommend: () => recommend(app.name, n),
    not_selected: () => notSelected(app.name, n ?? ""),
    award: () => award(app.name, n),
    decline: () => declineAward(app.name, n ?? ""),
  }[kind];
  if (await run(call, `${app.student_name}: ${ACT_TITLE[kind].toLowerCase()}`, onDetail)) {
    acting.value = null;
    data.value = await getBursaries();
  }
}
async function carry() {
  await run(() => renew(selected.value!), "Renewals carried over", (r) => {
    detail.value = r;
    toast.add({ severity: "info", summary: `${r.carried ?? 0} carried into ${r.scheme.academic_year}`, life: 5000 });
  });
}

const scheme = computed(() => data.value?.schemes.find((s) => s.name === selected.value) ?? null);
const progressLabel = (a: { progress: BursaryApplication["progress"] }) =>
  a.progress && a.progress.results ? `Passed ${a.progress.passed} of ${a.progress.results} modules last year` : "No results last year";
</script>

<template>
  <section class="page">
    <PageHeader title="Bursaries" subtitle="Schemes, applications ranked for selection, awards and renewals">
      <template v-if="data" #actions>
        <EcButton
          v-if="data.can_run"
          label="New scheme"
          variant="primary"
          @click="editing = { cover_type: 'Full fees', cover_value: 0, places: 1, renew_pass_rate: 50, disabled: 0, academic_year: data.academic_years[0] }"
        />
      </template>
    </PageHeader>
    <Message v-if="error" severity="error" :closable="false">{{ error }}</Message>
    <div v-else-if="!data" class="card"><EcSkeleton shape="lines" :rows="6" label="Loading" /></div>
    <template v-else>
      <Message v-if="data.to_award.length" severity="info" :closable="false">
        {{ data.to_award.length }} recommended {{ data.to_award.length === 1 ? "student waits" : "students wait" }} for your award decision.
      </Message>
      <p v-if="!data.schemes.length" class="empty ec-muted">No bursary schemes yet.</p>
      <div v-else class="layout">
        <nav class="schemes" aria-label="Schemes">
          <button v-for="s in data.schemes" :key="s.name" type="button" class="scheme" :class="{ on: s.name === selected }" @click="selected = s.name">
            <span>{{ s.scheme_name }}</span>
            <span class="sub">{{ s.academic_year }} · {{ s.status }} · {{ s.taken }} of {{ s.places }} places<template v-if="s.applied"> · {{ s.applied }} new</template></span>
          </button>
        </nav>
        <div v-if="scheme" class="detail">
          <EcPanel :title="scheme.scheme_name" :note="`${coverLabel(scheme, formatMoney)} · paid by ${scheme.funder_name ?? 'the university'} · ${scheme.campus ?? 'every campus'}${scheme.closes_on ? ` · closes ${formatDate(scheme.closes_on)}` : ''}`">
            <p v-if="scheme.criteria" class="criteria">{{ scheme.criteria }}</p>
            <template v-if="data.can_run" #footer>
              <EcButton label="Edit" size="sm" variant="ghost" @click="editing = { ...scheme }" />
              <EcButton v-if="scheme.status !== 'Open'" label="Take applications" size="sm" variant="secondary" :loading="busy" @click="status(scheme, 'Open')" />
              <EcButton v-else label="Close applications" size="sm" variant="secondary" :loading="busy" @click="status(scheme, 'Closed')" />
            </template>
          </EcPanel>

          <div v-if="!detail" class="card"><EcSkeleton shape="lines" :rows="4" label="Loading" /></div>
          <template v-else>
            <EcPanel title="Applications" :note="`Best first: score, then last year's results. ${detail.taken} of ${scheme.places} places recommended or awarded.`" flush>
              <p v-if="!detail.applications.length" class="empty ec-muted">No applications yet.</p>
              <table v-else class="ec-table">
                <thead><tr><th>Student</th><th>Case</th><th class="num">Score</th><th>Status</th><th></th></tr></thead>
                <tbody>
                  <tr v-for="a in detail.applications" :key="a.name">
                    <td>{{ a.student_name }}<span class="sub">{{ a.student }} · {{ progressLabel(a) }}</span></td>
                    <td class="case">
                      <span v-if="a.renewal_of" class="sub">Renewal</span>
                      {{ a.motivation }}
                      <a v-if="a.document" class="pdf" :href="documentUrl(a.name)" target="_blank" rel="noopener">Supporting document</a>
                      <span v-if="a.officer_note" class="sub">Financial Aid: {{ a.officer_note }}</span>
                    </td>
                    <td class="num">{{ a.score ?? "–" }}</td>
                    <td>
                      {{ a.status }}
                      <span v-if="a.recommended_by_name && a.status === 'Recommended'" class="sub">by {{ a.recommended_by_name }}</span>
                      <span v-if="a.decision_note" class="sub">{{ a.decision_note }}</span>
                    </td>
                    <td class="act">
                      <template v-if="data.can_run && a.status === 'Applied'">
                        <EcButton label="Turn down" size="sm" variant="quiet-danger" @click="open(a, 'not_selected')" />
                        <EcButton label="Score" size="sm" variant="ghost" @click="open(a, 'score')" />
                        <EcButton label="Recommend" size="sm" variant="ghost" @click="open(a, 'recommend')" />
                      </template>
                      <template v-if="a.can_decide">
                        <EcButton label="Do not award" size="sm" variant="quiet-danger" @click="open(a, 'decline')" />
                        <EcButton label="Award" size="sm" variant="primary" @click="open(a, 'award')" />
                      </template>
                    </td>
                  </tr>
                </tbody>
              </table>
            </EcPanel>

            <EcPanel v-if="detail.renewals.length" title="Renewals" :note="`Last year's holders keep the bursary when they passed at least ${scheme.renew_pass_rate}% of their modules`" flush>
              <table class="ec-table">
                <thead><tr><th>Student</th><th>Last year</th><th>Renewal</th></tr></thead>
                <tbody>
                  <tr v-for="r in detail.renewals" :key="r.name">
                    <td>{{ r.student_name }}<span class="sub">{{ r.student }}</span></td>
                    <td>{{ r.progress.results ? `${r.progress.passed} of ${r.progress.results} passed (${r.progress.pass_rate}%)` : "No published results" }}</td>
                    <td>{{ r.carried || r.applied ? "Carried over" : r.meets ? "Keeps it" : "Does not keep it" }}</td>
                  </tr>
                </tbody>
              </table>
              <template v-if="data.can_run && detail.renewals.some((r) => r.meets && !r.carried && !r.applied)" #footer>
                <EcButton label="Carry over those who keep it" size="sm" variant="secondary" :loading="busy" @click="carry" />
              </template>
            </EcPanel>
          </template>
        </div>
      </div>
    </template>

    <EcModal
      :open="!!acting"
      :title="acting ? `${ACT_TITLE[acting.act]}: ${acting.app.student_name}` : ''"
      :description="acting?.act === 'award' ? 'The award is taken off the student\'s fees, or invoiced to the sponsor, once the year is invoiced' : undefined"
      size="md"
      @update:open="(v: boolean) => !v && (acting = null)"
    >
      <div class="form">
        <EcField v-if="acting?.act === 'score'" label="Score out of 100" for="bur-score">
          <InputNumber v-model="value" input-id="bur-score" :min="0" :max="100" :max-fraction-digits="1" fluid />
        </EcField>
        <EcField :label="noteNeeded ? 'Reason, sent to the student' : 'Note'" for="bur-note" :hint="noteNeeded ? undefined : 'Optional'">
          <Textarea id="bur-note" v-model="note" rows="3" auto-resize fluid />
        </EcField>
      </div>
      <template #footer>
        <EcButton label="Cancel" variant="ghost" @click="acting = null" />
        <EcButton
          :label="acting ? ACT_TITLE[acting.act] : ''"
          :variant="noteNeeded ? 'danger' : 'primary'"
          :loading="busy"
          :disabled="noteNeeded && !note.trim()"
          @click="act"
        />
      </template>
    </EcModal>

    <EcModal :open="!!editing" :title="editing?.name ? 'Edit scheme' : 'New bursary scheme'" size="md" @update:open="(v: boolean) => !v && (editing = null)">
      <div v-if="editing && data" class="form">
        <EcField label="Name" for="sch-name"><InputText id="sch-name" v-model="editing.scheme_name" fluid /></EcField>
        <EcField label="Paid by" for="sch-funder" hint="Empty when the university pays: the award is then taken off the student's fees">
          <Select v-model="editing.funder" input-id="sch-funder" :options="data.sponsors" option-label="sponsor_name" option-value="name" show-clear filter fluid />
        </EcField>
        <div class="two">
          <EcField label="For year" for="sch-year"><Select v-model="editing.academic_year" input-id="sch-year" :options="data.academic_years" fluid /></EcField>
          <EcField label="Campus" for="sch-campus" hint="Empty for every campus">
            <Select v-model="editing.campus" input-id="sch-campus" :options="data.campuses" show-clear fluid />
          </EcField>
        </div>
        <div class="two">
          <EcField label="Covers" for="sch-cover">
            <Select v-model="editing.cover_type" input-id="sch-cover" :options="['Full fees', 'Percent of fees', 'Amount']" fluid />
          </EcField>
          <EcField v-if="editing.cover_type !== 'Full fees'" :label="editing.cover_type === 'Amount' ? 'Amount' : 'Percent'" for="sch-value">
            <InputNumber v-model="editing.cover_value" input-id="sch-value" :min="0" :max="editing.cover_type === 'Amount' ? undefined : 100" fluid />
          </EcField>
        </div>
        <div class="two">
          <EcField label="Places" for="sch-places"><InputNumber v-model="editing.places" input-id="sch-places" :min="1" show-buttons fluid /></EcField>
          <EcField label="Applications close" for="sch-closes"><DatePicker v-model="closesOn" input-id="sch-closes" date-format="dd M yy" show-icon fluid /></EcField>
        </div>
        <EcField label="Renewed when the student passes at least" for="sch-renew" hint="Percent of the year's modules">
          <InputNumber v-model="editing.renew_pass_rate" input-id="sch-renew" :min="0" :max="100" suffix="%" fluid />
        </EcField>
        <EcField label="Who may apply" for="sch-criteria"><Textarea id="sch-criteria" v-model="editing.criteria" rows="3" auto-resize fluid /></EcField>
        <label v-if="editing.name" class="check"><Checkbox v-model="editing.disabled" :true-value="1" :false-value="0" binary /> Retired</label>
      </div>
      <template #footer>
        <EcButton label="Cancel" variant="ghost" @click="editing = null" />
        <EcButton label="Save" variant="primary" :loading="busy" :disabled="!editing?.scheme_name?.trim() || !editing?.academic_year" @click="keep" />
      </template>
    </EcModal>
  </section>
</template>

<style scoped>
.page {
  display: grid;
  gap: 1rem;
}
.layout {
  display: grid;
  grid-template-columns: minmax(14rem, 18rem) 1fr;
  gap: 1rem;
  align-items: start;
}
@media (max-width: 900px) {
  .layout {
    grid-template-columns: 1fr;
  }
}
.schemes {
  display: grid;
  gap: 0.4rem;
}
.scheme {
  display: grid;
  gap: 0.15rem;
  padding: 0.6rem 0.75rem;
  border: 1px solid var(--ec-border, #e5e7eb);
  border-radius: 0.5rem;
  background: transparent;
  font: inherit;
  text-align: left;
  cursor: pointer;
}
.scheme.on {
  border-color: var(--ec-primary, #1d4ed8);
}
.detail {
  display: grid;
  gap: 1rem;
}
.criteria {
  margin: 0;
  font-size: 0.875rem;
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
.case {
  max-width: 24rem;
}
.pdf {
  display: block;
  font-size: 0.8125rem;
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
.two {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 0.75rem;
}
.check {
  display: flex;
  align-items: center;
  gap: 0.5rem;
  font-size: 0.875rem;
}
</style>
