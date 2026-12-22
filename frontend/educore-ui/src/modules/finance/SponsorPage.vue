<script setup lang="ts">
import { FileText, Plus } from "@lucide/vue";
import AutoComplete from "primevue/autocomplete";
import Checkbox from "primevue/checkbox";
import InputNumber from "primevue/inputnumber";
import InputText from "primevue/inputtext";
import Select from "primevue/select";
import Textarea from "primevue/textarea";
import { useToast } from "primevue/usetoast";
import { computed, ref, watch } from "vue";
import { useRoute, useRouter } from "vue-router";
import { sponsorStatementUrl } from "@/core/documents";
import { formatDate, formatMoney, moneySymbol } from "@/core/format";
import EcButton from "@/core/ui/EcButton.vue";
import EcField from "@/core/ui/EcField.vue";
import EcModal from "@/core/ui/EcModal.vue";
import EcPanel from "@/core/ui/EcPanel.vue";
import RecordPage from "@/core/ui/RecordPage.vue";
import StatusTag from "@/core/ui/StatusTag.vue";
import {
  giveSponsorLogin,
  takeSponsorLogin,
  type CoverType,
  type PaymentAllocation,
  type RemittanceOptions,
  type Sponsor,
  type SponsorDetails,
  type SponsoredStudent,
  addSponsoredStudent,
  approveSponsorship,
  declineSponsorship,
  findSponsorStudents,
  getRemittanceOptions,
  getSponsor,
  recordRemittance,
  saveSponsor,
  withdrawSponsorship,
} from "./sponsors";

/** One sponsor: the students it pays for in a year, what it was invoiced and paid, how it pays; "new" makes one */
const props = defineProps<{ name: string }>();
const route = useRoute();
const router = useRouter();
const toast = useToast();
const TYPES = ["Government fund", "Bursary", "Scholarship", "Employer", "Other"];
const COVERS: CoverType[] = ["Full fees", "Percent of fees", "Amount"];

const sponsor = ref<Sponsor | null>(null);
const error = ref("");
const busy = ref(false);
const editing = ref(false);
const year = ref<string | undefined>((route.query.year as string) || undefined);
const isNew = computed(() => props.name === "new");

const blank = (): SponsorDetails => ({ sponsor_name: "", sponsor_type: "Government fund", contact_person: null, email: null, phone: null, address: null, payment_days: 60, payment_allocation: "", disabled: 0 });
const form = ref<SponsorDetails>(blank());

async function load() {
  if (isNew.value) {
    sponsor.value = null;
    form.value = blank();
    editing.value = true;
    return;
  }
  try {
    sponsor.value = await getSponsor(props.name, year.value);
    if (!year.value && sponsor.value.academic_year) year.value = sponsor.value.academic_year;
  } catch (e) {
    error.value = e instanceof Error ? e.message : String(e);
  }
}
watch(
  () => props.name,
  () => {
    error.value = "";
    editing.value = false;
    void load();
  },
  { immediate: true },
);
watch(year, (value, before) => {
  if (before !== undefined && value !== sponsor.value?.academic_year) void load();
  void router.replace({ query: { ...route.query, ...(value ? { year: value } : {}) } });
});

const back = computed(() => ({ to: { name: "sponsors", query: { ...route.query } }, label: "Sponsors" }));
const title = computed(() => (isNew.value ? "New sponsor" : sponsor.value?.sponsor_name));
const subtitle = computed(() => (sponsor.value ? `${sponsor.value.name} · ${sponsor.value.sponsor_type}` : ""));
const outstanding = computed(() => {
  const waiting = sponsor.value?.totals.waiting ?? 0;
  return waiting ? [`${waiting} ${waiting === 1 ? "student" : "students"} to be invoiced once the registration is approved`] : [];
});

async function login(give: boolean) {
  const s = sponsor.value!;
  busy.value = true;
  try {
    if (give) await giveSponsorLogin(s.name);
    else await takeSponsorLogin(s.name);
    toast.add({ severity: "success", summary: give ? `Login given to ${s.email}` : "Login taken away", detail: give ? "They get an email to set their password." : undefined, life: 4000 });
    await load();
  } catch (e) {
    toast.add({ severity: "error", summary: "Not changed", detail: e instanceof Error ? e.message : String(e), life: 8000 });
  } finally {
    busy.value = false;
  }
}

async function act(run: () => Promise<Sponsor>, done: string) {
  busy.value = true;
  try {
    sponsor.value = await run();
    toast.add({ severity: "success", summary: done, life: 2500 });
    return true;
  } catch (e) {
    toast.add({ severity: "error", summary: "Not saved", detail: e instanceof Error ? e.message : String(e), life: 8000 });
    return false;
  } finally {
    busy.value = false;
  }
}

// the sponsor's details
function edit() {
  const s = sponsor.value!;
  form.value = { sponsor_name: s.sponsor_name, sponsor_type: s.sponsor_type, contact_person: s.contact_person, email: s.email, phone: s.phone, address: s.address, payment_days: s.payment_days, payment_allocation: s.payment_allocation ?? "", disabled: s.disabled };
  editing.value = true;
}
async function save() {
  if (isNew.value) {
    busy.value = true;
    try {
      const made = await saveSponsor(form.value);
      toast.add({ severity: "success", summary: `${made.sponsor_name} added`, life: 2500 });
      await router.replace({ name: "sponsor", params: { name: made.name }, query: route.query });
    } catch (e) {
      toast.add({ severity: "error", summary: "Not saved", detail: e instanceof Error ? e.message : String(e), life: 8000 });
    } finally {
      busy.value = false;
    }
    return;
  }
  if (await act(() => saveSponsor(form.value, props.name), "Saved")) editing.value = false;
}
function cancel() {
  if (isNew.value) void router.push(back.value.to);
  else editing.value = false;
}

// how its payments are set against its students
const ALLOCATIONS = computed<{ label: string; value: "" | PaymentAllocation }[]>(() => {
  const fallback = sponsor.value ? (sponsor.value.remittance_default ? "by remittance" : "oldest invoices first") : null;
  return [
    { label: fallback ? `The university's setting (${fallback})` : "The university's setting", value: "" },
    { label: "Oldest invoices first", value: "Oldest invoices first" },
    { label: "By remittance: Finance names the students", value: "By remittance" },
  ];
});

// a remittance: the students a payment is for
type RemittanceLine = RemittanceOptions["invoices"][number] & { ticked: boolean; amount: number | null };
const remitting = ref(false);
const remitOptions = ref<RemittanceOptions | null>(null);
const remitPayment = ref<string | null>(null);
const remitLines = ref<RemittanceLine[]>([]);
const remitReference = ref("");
const remitNote = ref("");
const remitCsv = ref("");
const remitError = ref("");
async function openRemittance(payment?: string) {
  if (!sponsor.value) return;
  remitError.value = "";
  remitReference.value = "";
  remitNote.value = "";
  remitCsv.value = "";
  try {
    const options = await getRemittanceOptions(sponsor.value.name);
    remitOptions.value = options;
    remitPayment.value = payment ?? options.payments[0]?.name ?? null;
    remitLines.value = options.invoices.map((i) => ({ ...i, ticked: false, amount: null }));
    remitting.value = true;
  } catch (e) {
    toast.add({ severity: "error", summary: "Could not open", detail: e instanceof Error ? e.message : String(e), life: 8000 });
  }
}
const remitAvailable = computed(() => remitOptions.value?.payments.find((p) => p.name === remitPayment.value)?.unallocated_amount ?? 0);
const remitTotal = computed(() => Math.round(remitLines.value.reduce((sum, l) => sum + (l.ticked ? (l.amount ?? 0) : 0), 0) * 100) / 100);
const remitOver = computed(() => remitTotal.value - remitAvailable.value > 0.005);
const canRemit = computed(() => !!remitPayment.value && remitTotal.value > 0 && !remitOver.value && remitLines.value.every((l) => !l.ticked || ((l.amount ?? 0) > 0 && (l.amount ?? 0) - l.owing <= 0.005)));
function tick(line: RemittanceLine) {
  if (line.ticked && !line.amount) line.amount = line.owing;
}
/** a pasted list from the sponsor: a student number and an amount on each line (comma, semicolon or tab) */
function readList() {
  remitError.value = "";
  const missing: string[] = [];
  for (const l of remitLines.value) {
    l.ticked = false;
    l.amount = null;
  }
  for (const raw of remitCsv.value.split(/\r?\n/)) {
    const cells = raw.split(/[,;\t]/).map((c) => c.trim().replace(/^"|"$/g, ""));
    if (!cells[0]) continue;
    const number = cells[0].toUpperCase();
    let amount = Number((cells[1] ?? "").replace(/[^0-9.]/g, ""));
    const lines = remitLines.value.filter((l) => (l.student ?? "").toUpperCase() === number);
    if (!lines.length) {
      if (!/^(student|number)/i.test(cells[0])) missing.push(cells[0]);
      continue;
    }
    // oldest invoice first; no amount: what is owing
    for (const l of lines) {
      const part = cells[1] ? Math.min(amount, l.owing - (l.amount ?? 0)) : l.owing;
      if (part <= 0) continue;
      l.ticked = true;
      l.amount = Math.round(((l.amount ?? 0) + part) * 100) / 100;
      amount -= part;
    }
  }
  if (missing.length) remitError.value = `Nothing owing by this sponsor for ${missing.join(", ")}`;
}
async function saveRemittance() {
  if (!sponsor.value || !remitPayment.value || !canRemit.value) return;
  const rows = remitLines.value.filter((l) => l.ticked && (l.amount ?? 0) > 0).map((l) => ({ invoice: l.invoice, amount: l.amount! }));
  const ok = await act(
    () => recordRemittance({ name: sponsor.value!.name, payment_entry: remitPayment.value!, rows, reference: remitReference.value || undefined, note: remitNote.value || undefined }),
    `${formatMoney(remitTotal.value)} set against ${rows.length} ${rows.length === 1 ? "student" : "students"}`,
  );
  if (ok) remitting.value = false;
}

// a student the sponsor pays for
const adding = ref(false);
const student = ref<{ name: string; student_name: string; label: string } | null>(null);
const suggestions = ref<{ name: string; student_name: string; label: string }[]>([]);
const cover = ref<CoverType>("Full fees");
const coverValue = ref<number | null>(null);
const reference = ref("");
async function searchStudents(event: { query: string }) {
  const found = await findSponsorStudents(event.query).catch(() => []);
  suggestions.value = found.map((s) => ({ ...s, label: `${s.student_name} · ${s.name}` }));
}
function openAdd(named?: { student: string; student_name: string }) {
  student.value = named ? { name: named.student, student_name: named.student_name, label: `${named.student_name} · ${named.student}` } : null;
  cover.value = "Full fees";
  coverValue.value = null;
  reference.value = "";
  adding.value = true;
}
const canAdd = computed(() => !!student.value && typeof student.value === "object" && (cover.value === "Full fees" || (coverValue.value ?? 0) > 0));
async function add() {
  if (!sponsor.value || !year.value || !canAdd.value) return;
  const ok = await act(
    () =>
      addSponsoredStudent({
        sponsor_id: sponsor.value!.name,
        student: student.value!.name,
        academic_year: year.value!,
        cover_type: cover.value,
        cover_value: coverValue.value ?? undefined,
        sponsor_reference: reference.value || undefined,
      }),
    `${student.value!.student_name} added`,
  );
  if (ok) adding.value = false;
}

// approving or declining one someone else recorded (the approval matrix's Sponsorships)
const deciding = ref<{ row: SponsoredStudent; approve: boolean } | null>(null);
const decisionNote = ref("");
function decide(row: SponsoredStudent, approve: boolean) {
  decisionNote.value = "";
  deciding.value = { row, approve };
}
async function sendDecision() {
  const d = deciding.value;
  if (!d) return;
  const note = decisionNote.value.trim();
  const ok = await act(
    () => (d.approve ? approveSponsorship(d.row.name, note || undefined) : declineSponsorship(d.row.name, note)),
    d.approve ? "Approved" : "Declined",
  );
  if (ok) deciding.value = null;
}

// withdrawing one
const withdrawing = ref<SponsoredStudent | null>(null);
async function withdraw() {
  if (!withdrawing.value) return;
  if (await act(() => withdrawSponsorship(withdrawing.value!.name), "Withdrawn")) withdrawing.value = null;
}
</script>

<template>
  <RecordPage :back="back" :title="title" :subtitle="subtitle" :error="error" :outstanding="outstanding">
    <template #tags>
      <span v-if="sponsor?.disabled" class="left">No longer sponsoring</span>
    </template>

    <template v-if="sponsor" #actions>
      <a v-if="year && sponsor.totals.invoiced" class="pdf" :href="sponsorStatementUrl(sponsor.name, year)" target="_blank" rel="noopener">
        <FileText :size="16" aria-hidden="true" /> Statement {{ year }}
      </a>
      <EcButton v-if="!sponsor.disabled" label="Add student" :icon="Plus" variant="primary" @click="openAdd()" />
      <Select v-model="year" :options="sponsor.academic_years" placeholder="Year" aria-label="Academic year" size="small" class="year" />
    </template>

    <EcPanel v-if="isNew || editing" :title="isNew ? 'Sponsor' : 'Edit sponsor'">
      <div class="form">
        <EcField label="Name" for="sponsor-name">
          <InputText id="sponsor-name" v-model="form.sponsor_name" fluid />
        </EcField>
        <EcField label="Type" for="sponsor-type">
          <Select v-model="form.sponsor_type" input-id="sponsor-type" :options="TYPES" fluid />
        </EcField>
        <EcField label="Contact person" for="sponsor-contact">
          <InputText id="sponsor-contact" v-model="form.contact_person" fluid />
        </EcField>
        <EcField label="Email" for="sponsor-email">
          <InputText id="sponsor-email" v-model="form.email" type="email" fluid />
        </EcField>
        <EcField label="Telephone" for="sponsor-phone">
          <InputText id="sponsor-phone" v-model="form.phone" fluid />
        </EcField>
        <EcField label="Pays within (days)" for="sponsor-days" hint="Due date of its invoices">
          <InputNumber v-model="form.payment_days" input-id="sponsor-days" :min="0" fluid />
        </EcField>
        <EcField label="Its payments are set against" for="sponsor-allocation" hint="By remittance: a payment waits until Finance names the students it is for">
          <Select v-model="form.payment_allocation" input-id="sponsor-allocation" :options="ALLOCATIONS" option-label="label" option-value="value" fluid />
        </EcField>
        <EcField label="Postal address" for="sponsor-address" class="wide">
          <Textarea id="sponsor-address" v-model="form.address" rows="3" auto-resize fluid />
        </EcField>
        <label v-if="!isNew" class="check wide">
          <Checkbox v-model="form.disabled" :true-value="1" :false-value="0" binary input-id="sponsor-disabled" />
          <span>No longer sponsoring</span>
        </label>
      </div>
      <template #footer>
        <EcButton label="Cancel" variant="ghost" size="sm" @click="cancel" />
        <EcButton :label="isNew ? 'Add sponsor' : 'Save'" variant="primary" size="sm" :loading="busy" :disabled="!form.sponsor_name.trim()" @click="save" />
      </template>
    </EcPanel>

    <template v-if="sponsor">
      <EcPanel :title="`Students ${sponsor.academic_year ?? ''}`" :note="sponsor.totals.students ? `${sponsor.totals.students} · ${formatMoney(sponsor.totals.invoiced)} invoiced` : undefined" :flush="sponsor.students.length > 0">
        <table v-if="sponsor.students.length" class="ec-table">
          <thead>
            <tr><th>Student</th><th>Cover</th><th class="num">Invoiced</th><th class="num">Owing</th><th>Status</th><th aria-hidden="true"></th></tr>
          </thead>
          <tbody>
            <tr v-for="s in sponsor.students" :key="s.name">
              <td>
                {{ s.student_name }}
                <div class="ec-muted">{{ [s.student, s.program, s.campus?.replace(" Campus", "")].filter(Boolean).join(" · ") }}</div>
              </td>
              <td>
                {{ s.cover }}
                <div v-if="s.sponsor_reference" class="ec-muted ec-nowrap">{{ s.sponsor_reference }}</div>
                <div v-if="s.sponsor_confirmed_on" class="ec-muted ec-nowrap">Confirmed by the sponsor {{ formatDate(s.sponsor_confirmed_on) }}</div>
                <div v-if="s.end_requested_on && s.status !== 'Withdrawn'" class="ask-end">The sponsor asks to end this: {{ s.end_reason }}</div>
                <div v-if="s.decision_note" class="ec-muted">{{ s.decision_note }}</div>
              </td>
              <td class="num ec-nowrap">{{ s.amount ? formatMoney(s.amount) : "" }}</td>
              <td class="num ec-nowrap">{{ s.status === "Invoiced" ? formatMoney(s.owing) : "" }}</td>
              <td><StatusTag kind="sponsorship" :value="s.status" /></td>
              <td class="num">
                <EcButton v-if="s.can_approve" label="Approve" size="sm" @click="decide(s, true)" />
                <EcButton v-if="s.can_approve" label="Decline" size="sm" variant="quiet-danger" @click="decide(s, false)" />
                <EcButton v-if="s.can_withdraw" label="Withdraw" size="sm" variant="quiet-danger" @click="withdrawing = s" />
              </td>
            </tr>
          </tbody>
        </table>
        <p v-else class="none ec-muted">No students for {{ sponsor.academic_year }}</p>
      </EcPanel>

      <EcPanel v-if="sponsor.named.length" title="Named on their application" :note="`${sponsor.named.length} without a sponsorship for ${sponsor.academic_year}`" flush>
        <table class="ec-table">
          <tbody>
            <tr v-for="n in sponsor.named" :key="n.student">
              <td>
                {{ n.student_name }}
                <div class="ec-muted">{{ [n.student, n.program, n.campus?.replace(" Campus", "")].filter(Boolean).join(" · ") }}</div>
              </td>
              <td class="num"><EcButton v-if="!sponsor.disabled" label="Add" size="sm" variant="ghost" @click="openAdd(n)" /></td>
            </tr>
          </tbody>
        </table>
      </EcPanel>

      <EcPanel title="Payments" :note="sponsor.by_remittance ? 'Each waits until Finance names the students it is for' : undefined" :flush="sponsor.payments.length > 0">
        <table v-if="sponsor.payments.length" class="ec-table">
          <thead>
            <tr><th>Date</th><th>Bank reference</th><th class="num">Amount</th><th class="num">Not yet set</th><th v-if="sponsor.can_allocate"></th></tr>
          </thead>
          <tbody>
            <tr v-for="p in sponsor.payments" :key="p.name">
              <td class="ec-nowrap">{{ formatDate(p.posting_date) }}</td>
              <td>{{ p.reference_no }}</td>
              <td class="num ec-nowrap">{{ formatMoney(p.paid_amount) }}</td>
              <td class="num ec-nowrap">{{ p.unallocated_amount ? formatMoney(p.unallocated_amount) : "" }}</td>
              <td v-if="sponsor.can_allocate" class="num">
                <EcButton v-if="p.unallocated_amount > 0" label="Set against students" variant="ghost" size="sm" @click="openRemittance(p.name)" />
              </td>
            </tr>
          </tbody>
        </table>
        <p v-else class="none ec-muted">No payments yet</p>
      </EcPanel>

      <EcPanel v-if="sponsor.remittances.length" title="Remittances" note="The students each payment was for" flush>
        <table class="ec-table">
          <thead>
            <tr><th>Recorded</th><th>Sponsor's reference</th><th class="num">Students</th><th class="num">Amount</th><th>By</th></tr>
          </thead>
          <tbody>
            <tr v-for="r in sponsor.remittances" :key="r.name">
              <td class="ec-nowrap">{{ r.recorded_on ? formatDate(r.recorded_on) : "" }}</td>
              <td>{{ r.reference }}</td>
              <td class="num">{{ r.students }}</td>
              <td class="num ec-nowrap">{{ formatMoney(r.total) }}</td>
              <td>{{ r.recorded_by_name }}</td>
            </tr>
          </tbody>
        </table>
      </EcPanel>
    </template>

    <template v-if="sponsor" #aside>
      <EcPanel title="Account">
        <dl class="ec-facts stacked">
          <div><dt>Owing</dt><dd>{{ formatMoney(sponsor.totals.owing) }}</dd></div>
          <div v-if="sponsor.totals.owing_year !== sponsor.totals.owing"><dt>Owing for {{ sponsor.academic_year }}</dt><dd>{{ formatMoney(sponsor.totals.owing_year) }}</dd></div>
          <div><dt>Pays by EFT with the reference</dt><dd class="reference">{{ sponsor.name }}</dd></div>
          <div><dt>Pays within</dt><dd>{{ sponsor.payment_days }} days</dd></div>
          <div><dt>Its payments are set against</dt><dd>{{ sponsor.by_remittance ? "The students it names (remittance)" : "Its oldest invoices first" }}</dd></div>
        </dl>
      </EcPanel>

      <EcPanel title="Contact">
        <dl class="ec-facts stacked">
          <div><dt>Contact person</dt><dd>{{ sponsor.contact_person || "Not recorded" }}</dd></div>
          <div v-if="sponsor.email"><dt>Email</dt><dd>{{ sponsor.email }}</dd></div>
          <div v-if="sponsor.phone"><dt>Telephone</dt><dd>{{ sponsor.phone }}</dd></div>
          <div v-if="sponsor.address"><dt>Postal address</dt><dd class="address">{{ sponsor.address }}</dd></div>
          <div v-if="sponsor.logins_on">
            <dt>Sponsor login</dt>
            <dd>
              {{ sponsor.portal_user ? `${sponsor.portal_user} signs in to see its students, invoices and statement` : "No login yet" }}
              <span v-if="sponsor.can_give_login" class="login-act">
                <EcButton v-if="!sponsor.portal_user && sponsor.email && !sponsor.disabled" label="Give a login" variant="ghost" size="sm" :loading="busy" @click="login(true)" />
                <EcButton v-if="sponsor.portal_user" label="Take the login away" variant="quiet-danger" size="sm" :loading="busy" @click="login(false)" />
              </span>
            </dd>
          </div>
        </dl>
        <template v-if="!editing" #footer>
          <EcButton label="Edit" variant="ghost" size="sm" @click="edit" />
        </template>
      </EcPanel>
    </template>
  </RecordPage>

  <EcModal :open="adding" :title="`Add a student for ${year ?? ''}`" :description="sponsor?.sponsor_name" size="md" @update:open="(v: boolean) => (adding = v)">
    <div class="modal-form">
      <EcField label="Student" for="sponsored-student" hint="Name, student number or ID number">
        <AutoComplete v-model="student" input-id="sponsored-student" :suggestions="suggestions" option-label="label" fluid @complete="searchStudents" />
      </EcField>
      <EcField label="Pays" for="sponsored-cover">
        <Select v-model="cover" input-id="sponsored-cover" :options="COVERS" fluid />
      </EcField>
      <EcField v-if="cover !== 'Full fees'" :label="cover === 'Amount' ? `Amount (${moneySymbol()})` : 'Percent of the fees'" for="sponsored-value">
        <InputNumber v-model="coverValue" input-id="sponsored-value" :min="0" :max="cover === 'Amount' ? undefined : 100" :max-fraction-digits="2" fluid />
      </EcField>
      <EcField label="Sponsor's reference" for="sponsored-reference" hint="Its bursary, loan or award number">
        <InputText id="sponsored-reference" v-model="reference" fluid />
      </EcField>
    </div>
    <template #footer>
      <EcButton label="Cancel" variant="ghost" @click="adding = false" />
      <EcButton label="Add student" variant="primary" :loading="busy" :disabled="!canAdd" @click="add" />
    </template>
  </EcModal>

  <EcModal :open="remitting" title="Set a payment against students" :description="sponsor?.sponsor_name" size="lg" @update:open="(v: boolean) => (remitting = v)">
    <div v-if="remitOptions" class="modal-form">
      <EcField label="Payment" for="remit-payment">
        <Select
          v-model="remitPayment"
          input-id="remit-payment"
          :options="remitOptions.payments.map((p) => ({ value: p.name, label: `${formatDate(p.posting_date)} · ${p.reference_no ?? p.name} · ${formatMoney(p.unallocated_amount)} not yet set` }))"
          option-label="label"
          option-value="value"
          fluid
        />
      </EcField>
      <EcField label="Sponsor's remittance reference" for="remit-reference" hint="On its list of students">
        <InputText id="remit-reference" v-model="remitReference" fluid />
      </EcField>
      <EcField label="Paste the sponsor's list" for="remit-csv" hint="One student per line: student number, amount. No amount: what the sponsor owes for them.">
        <Textarea id="remit-csv" v-model="remitCsv" rows="3" auto-resize fluid />
      </EcField>
      <div class="remit-read">
        <EcButton label="Read the list" variant="ghost" size="sm" :disabled="!remitCsv.trim()" @click="readList" />
        <span v-if="remitError" class="remit-warn">{{ remitError }}</span>
      </div>
      <table v-if="remitLines.length" class="ec-table remit-table">
        <thead>
          <tr><th></th><th>Student</th><th>Year</th><th class="num">Owing</th><th class="num">Paid for</th></tr>
        </thead>
        <tbody>
          <tr v-for="l in remitLines" :key="l.invoice">
            <td><Checkbox v-model="l.ticked" binary :input-id="`remit-${l.invoice}`" @update:model-value="tick(l)" /></td>
            <td><label :for="`remit-${l.invoice}`">{{ l.student_name ?? l.invoice }}</label> <span class="ec-muted">{{ l.student }}</span></td>
            <td>{{ l.academic_year }}</td>
            <td class="num ec-nowrap">{{ formatMoney(l.owing) }}</td>
            <td class="num"><InputNumber v-model="l.amount" :disabled="!l.ticked" :min="0" :max="l.owing" :max-fraction-digits="2" size="small" /></td>
          </tr>
        </tbody>
      </table>
      <p v-else class="none ec-muted">The sponsor owes nothing</p>
      <EcField label="Note" for="remit-note">
        <InputText id="remit-note" v-model="remitNote" fluid />
      </EcField>
      <p class="none" :class="{ 'remit-warn': remitOver }">
        {{ formatMoney(remitTotal) }} of {{ formatMoney(remitAvailable) }}{{ remitOver ? ": more than the payment has left" : `; ${formatMoney(Math.max(remitAvailable - remitTotal, 0))} stays as money paid ahead` }}
      </p>
    </div>
    <template #footer>
      <EcButton label="Cancel" variant="ghost" @click="remitting = false" />
      <EcButton label="Set against students" variant="primary" :loading="busy" :disabled="!canRemit" @click="saveRemittance" />
    </template>
  </EcModal>

  <EcModal
    :open="deciding !== null"
    :title="deciding?.approve ? 'Approve sponsorship' : 'Decline sponsorship'"
    :description="
      deciding
        ? deciding.approve
          ? `${deciding.row.student_name}'s ${sponsor?.academic_year} fees (${deciding.row.cover}) move to the sponsor once the year is invoiced.`
          : `Nothing moves; ${deciding.row.student_name} keeps paying their own fees.`
        : undefined
    "
    @update:open="(v: boolean) => !v && (deciding = null)"
  >
    <EcField :label="deciding?.approve ? 'Note (optional)' : 'Why it is declined'" for="sponsorship-note">
      <Textarea id="sponsorship-note" v-model="decisionNote" rows="2" auto-resize fluid />
    </EcField>
    <template #footer>
      <EcButton label="Cancel" variant="ghost" @click="deciding = null" />
      <EcButton
        :label="deciding?.approve ? 'Approve' : 'Decline'"
        :variant="deciding?.approve ? 'primary' : 'danger'"
        :loading="busy"
        :disabled="!deciding?.approve && !decisionNote.trim()"
        @click="sendDecision"
      />
    </template>
  </EcModal>

  <EcModal
    :open="withdrawing !== null"
    title="Withdraw sponsorship"
    :description="withdrawing ? `${withdrawing.student_name} pays the ${sponsor?.academic_year} fees again; the invoice to the sponsor is cancelled.` : undefined"
    @update:open="(v: boolean) => !v && (withdrawing = null)"
  >
    <template #footer>
      <EcButton label="Cancel" variant="ghost" @click="withdrawing = null" />
      <EcButton label="Withdraw" variant="danger" :loading="busy" @click="withdraw" />
    </template>
  </EcModal>
</template>

<style scoped>
.none {
  margin: 0;
}
.remit-read {
  display: flex;
  align-items: center;
  gap: 0.75rem;
}
.remit-warn {
  color: var(--ec-danger, #b42318);
}
.remit-table :deep(.p-inputnumber input) {
  width: 8rem;
  text-align: right;
}

.left {
  color: var(--ec-muted);
  font-size: 0.8125rem;
}

.year {
  width: 7.5rem;
}

.form {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 0.75rem 1rem;
}

.form .wide {
  grid-column: 1 / -1;
}

@media (max-width: 640px) {
  .form {
    grid-template-columns: 1fr;
  }
}

.modal-form {
  display: grid;
  gap: 0.75rem;
}

.check {
  display: inline-flex;
  align-items: center;
  gap: 0.5rem;
  font-size: 0.875rem;
}

.reference {
  font-family: ui-monospace, monospace;
  font-weight: 600;
}

.address {
  white-space: pre-line;
}

.pdf {
  display: inline-flex;
  align-items: center;
  gap: 0.45rem;
  height: 2.375rem;
  padding: 0 0.95rem;
  border: 1px solid var(--ec-border);
  border-radius: var(--ec-radius-sm);
  background: var(--ec-surface);
  color: var(--ec-ink);
  font-size: 0.875rem;
  font-weight: 600;
  text-decoration: none;
}

.pdf:hover {
  border-color: color-mix(in srgb, var(--ec-accent) 40%, var(--ec-border));
}
.ask-end {
  color: var(--ec-danger, #b42318);
  font-size: 0.8125rem;
}
.login-act {
  display: block;
  margin-top: 0.25rem;
}
</style>
