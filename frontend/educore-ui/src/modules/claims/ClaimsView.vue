<script setup lang="ts">
import DatePicker from "primevue/datepicker";
import InputNumber from "primevue/inputnumber";
import InputText from "primevue/inputtext";
import Message from "primevue/message";
import Select from "primevue/select";
import Textarea from "primevue/textarea";
import { useToast } from "primevue/usetoast";
import { computed, onMounted, ref } from "vue";
import { useRoute } from "vue-router";
import { formatDate, formatMoney, fromIsoDate, toIsoDate } from "@/core/format";
import EcButton from "@/core/ui/EcButton.vue";
import EcField from "@/core/ui/EcField.vue";
import EcModal from "@/core/ui/EcModal.vue";
import EcPanel from "@/core/ui/EcPanel.vue";
import EcSkeleton from "@/core/ui/EcSkeleton.vue";
import EcTabs from "@/core/ui/EcTabs.vue";
import PageHeader from "@/core/ui/PageHeader.vue";
import {
  type Claim,
  type ClaimKind,
  type ClaimsOverview,
  KINDS,
  UNIT,
  approveClaim,
  getClaims,
  markClaimPaid,
  returnClaim,
  submitClaim,
  verifyClaim,
  withdrawClaim,
} from "./api";

/**
 * Claims for part-time teaching, marking, invigilation and external examining (educore.staff.claims). The claimant
 * submits a month's work at the university's rates; the Head of Department or the Examinations Officer verifies it,
 * the holder of the "Staff claims" approval approves it, and it is paid in the next payroll, or by Finance for an
 * external examiner.
 */
type Tab = "mine" | "verify" | "approve" | "pay";
const route = useRoute();
const toast = useToast();
const data = ref<ClaimsOverview | null>(null);
const error = ref("");
const busy = ref(false);
const tab = ref<Tab>("mine");

async function load(next?: ClaimsOverview) {
  try {
    data.value = next ?? (await getClaims());
  } catch (e) {
    error.value = e instanceof Error ? e.message : String(e);
  }
}
onMounted(async () => {
  await load();
  const wanted = route.query.tab as Tab | undefined;
  if (wanted && tabs.value.some((t) => t.value === wanted)) tab.value = wanted;
  else if (data.value && !data.value.can_claim) tab.value = tabs.value[0]?.value ?? "mine";
});

const tabs = computed(() => {
  const d = data.value;
  const out: { value: Tab; label: string; count?: number }[] = [];
  if (!d) return out;
  if (d.can_claim) out.push({ value: "mine", label: "My claims" });
  if (d.verify.length) out.push({ value: "verify", label: "To verify", count: d.verify.length });
  if (d.approve.length) out.push({ value: "approve", label: "To approve", count: d.approve.length });
  if (d.pay.length) out.push({ value: "pay", label: "To pay", count: d.pay.length });
  return out;
});
const rows = computed<Claim[]>(() => (data.value ? data.value[tab.value === "mine" ? "mine" : tab.value] : []));

async function run(action: () => Promise<ClaimsOverview>, done: string) {
  busy.value = true;
  try {
    await load(await action());
    toast.add({ severity: "success", summary: done, life: 3000 });
    return true;
  } catch (e) {
    toast.add({ severity: "error", summary: "Not done", detail: e instanceof Error ? e.message : String(e), life: 8000 });
    return false;
  } finally {
    busy.value = false;
  }
}

// --- a new claim, or a returned one corrected --------------------------------------------------------------------
interface Line {
  date: Date | null;
  student_group: string | null;
  description: string;
  quantity: number | null;
}
const editing = ref(false);
const resubmitting = ref<string | null>(null);
const kind = ref<ClaimKind>("Part-time teaching");
const appointment = ref<string | null>(null);
const lines = ref<Line[]>([]);
const blank = (): Line => ({ date: null, student_group: null, description: "", quantity: null });

const kinds = computed(() => {
  const d = data.value;
  if (!d) return [];
  return KINDS.filter((k) => (k === "External examining" ? d.appointments.length > 0 : d.is_staff)).map((k) => ({
    value: k,
    label: k === "External examining" ? k : `${k} (${formatMoney(d.rates[k] ?? 0)} per ${UNIT[k] === "hours" ? "hour" : "script"})`,
  }));
});
const classOptions = computed(() =>
  (data.value?.classes ?? []).map((c) => ({ value: c.name, label: `${c.student_group_name}${c.academic_year ? `, ${c.academic_year}` : ""}` })),
);
const appointmentOptions = computed(() =>
  (data.value?.appointments ?? []).filter((a) => !a.claimed && a.fee > 0).map((a) => ({ value: a.name, label: `${a.course}, ${a.academic_year} (${formatMoney(a.fee)})` })),
);
const usesClass = computed(() => kind.value === "Part-time teaching" || kind.value === "Marking");
const rate = computed(() => data.value?.rates[kind.value] ?? 0);
const total = computed(() =>
  kind.value === "External examining"
    ? (data.value?.appointments.find((a) => a.name === appointment.value)?.fee ?? 0)
    : lines.value.reduce((sum, l) => sum + (l.quantity ?? 0) * rate.value, 0),
);
const ready = computed(() => {
  if (kind.value === "External examining") return !!appointment.value;
  return (
    lines.value.length > 0 &&
    lines.value.every((l) => l.date && (l.quantity ?? 0) > 0 && (usesClass.value ? l.student_group : kind.value !== "Invigilation" || l.description.trim()))
  );
});

function start(from?: Claim) {
  resubmitting.value = from?.name ?? null;
  kind.value = from?.kind ?? (data.value?.is_staff ? "Part-time teaching" : "External examining");
  appointment.value = from?.appointment ?? null;
  lines.value = from?.lines.length
    ? from.lines.map((l) => ({ date: fromIsoDate(l.date), student_group: l.student_group, description: l.description ?? "", quantity: l.quantity }))
    : [blank()];
  editing.value = true;
}
async function send() {
  if (!ready.value) return;
  const ok = await run(
    () =>
      submitClaim({
        kind: kind.value,
        appointment: kind.value === "External examining" ? appointment.value : null,
        lines:
          kind.value === "External examining"
            ? []
            : lines.value.map((l) => ({
                date: toIsoDate(l.date as Date),
                student_group: usesClass.value ? l.student_group : null,
                description: l.description.trim() || null,
                quantity: l.quantity ?? 0,
              })),
        name: resubmitting.value,
      }),
    resubmitting.value ? "Claim submitted again" : "Claim submitted",
  );
  if (ok) editing.value = false;
}

// --- acting on someone's claim ------------------------------------------------------------------------------------
type Act = "verify" | "approve" | "return" | "pay" | "withdraw";
const acting = ref<{ claim: Claim; act: Act } | null>(null);
const note = ref("");
const ACT_TITLE: Record<Act, string> = {
  verify: "Verify the claim",
  approve: "Approve the claim",
  return: "Return the claim",
  pay: "Record the payment",
  withdraw: "Withdraw the claim",
};
function open(claim: Claim, act: Act) {
  note.value = "";
  acting.value = { claim, act };
}
const actReady = computed(() => !acting.value || !["return", "pay"].includes(acting.value.act) || note.value.trim().length > 0);
async function act() {
  if (!acting.value || !actReady.value) return;
  const { claim, act: what } = acting.value;
  const calls: Record<Act, [() => Promise<ClaimsOverview>, string]> = {
    verify: [() => verifyClaim(claim.name), "Claim verified"],
    approve: [() => approveClaim(claim.name), "Claim approved"],
    return: [() => returnClaim(claim.name, note.value), "Claim returned"],
    pay: [() => markClaimPaid(claim.name, note.value), "Payment recorded"],
    withdraw: [() => withdrawClaim(claim.name), "Claim withdrawn"],
  };
  const [call, done] = calls[what];
  if (await run(call, done)) acting.value = null;
}

function month(period: string) {
  return fromIsoDate(period).toLocaleDateString(undefined, { month: "long", year: "numeric" });
}
function stage(c: Claim) {
  if (c.status === "Paid") return c.payroll_run ? `Paid in ${c.payroll_run}` : `Paid${c.paid_reference ? `, ${c.paid_reference}` : ""}`;
  if (c.status === "Approved") return c.employee ? "Approved, paid in the next payroll" : "Approved, Finance pays it";
  if (c.status === "Returned") return c.return_reason ? `Returned: ${c.return_reason}` : "Returned";
  return c.status;
}
const groupName = (name: string | null) => data.value?.classes.find((c) => c.name === name)?.student_group_name ?? name ?? "";
</script>

<template>
  <section class="page">
    <PageHeader title="Claims" subtitle="Part-time teaching, marking, invigilation and external examining, paid at the university's rates">
      <template v-if="data?.can_claim" #actions>
        <EcButton label="New claim" size="sm" @click="start()" />
      </template>
    </PageHeader>
    <Message v-if="error" severity="error" :closable="false">{{ error }}</Message>
    <EcSkeleton v-if="!data && !error" shape="list" :rows="4" />

    <template v-else-if="data">
      <EcTabs v-if="tabs.length > 1" v-model="tab" :tabs="tabs" label="Claims" />
      <p v-if="!tabs.length" class="empty">No claims are waiting for you.</p>

      <EcPanel v-else :title="tabs.find((t) => t.value === tab)?.label ?? 'Claims'" flush>
        <p v-if="!rows.length" class="empty">{{ tab === "mine" ? "You have not made a claim yet." : "Nothing is waiting here." }}</p>
        <table v-else class="ec-table">
          <thead>
            <tr>
              <th v-if="tab !== 'mine'">Claimant</th>
              <th>Work</th>
              <th>Month</th>
              <th class="num">Amount</th>
              <th>Status</th>
              <th></th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="c in rows" :key="c.name">
              <td v-if="tab !== 'mine'">{{ c.claimant_name }}<span class="sub">{{ c.department || c.claimant }}</span></td>
              <td class="work">
                {{ c.kind }}
                <span v-for="(l, i) in c.lines" :key="i" class="sub">
                  {{ formatDate(l.date) }}: {{ [groupName(l.student_group), l.description].filter(Boolean).join(", ") }}
                  <template v-if="c.kind !== 'External examining'">, {{ l.quantity }} {{ UNIT[c.kind] }}</template>
                </span>
              </td>
              <td>{{ month(c.period) }}</td>
              <td class="num">{{ formatMoney(c.total) }}</td>
              <td>{{ stage(c) }}</td>
              <td class="act">
                <template v-if="tab === 'mine'">
                  <EcButton v-if="c.status === 'Returned'" label="Correct" size="sm" variant="ghost" @click="start(c)" />
                  <EcButton v-if="c.status === 'Submitted' || c.status === 'Returned'" label="Withdraw" size="sm" variant="quiet-danger" @click="open(c, 'withdraw')" />
                </template>
                <template v-else>
                  <EcButton v-if="c.can_verify || c.can_approve" label="Return" size="sm" variant="quiet-danger" @click="open(c, 'return')" />
                  <EcButton v-if="c.can_verify" label="Verify" size="sm" variant="primary" @click="open(c, 'verify')" />
                  <EcButton v-if="c.can_approve" label="Approve" size="sm" variant="primary" @click="open(c, 'approve')" />
                  <EcButton v-if="c.can_pay" label="Record payment" size="sm" variant="primary" @click="open(c, 'pay')" />
                </template>
              </td>
            </tr>
          </tbody>
        </table>
      </EcPanel>
    </template>

    <EcModal
      :open="editing"
      :title="resubmitting ? 'Correct and submit again' : 'New claim'"
      :description="
        kind === 'External examining'
          ? 'Your fee for an appointment, as the Registrar set it. Finance pays it once it is approved.'
          : `One month and one department at a time. ${data?.own_classes_only && kind === 'Part-time teaching' ? 'Teaching is claimed for the classes you are allocated to. ' : ''}It is paid in the payroll after it is approved.`
      "
      size="lg"
      @update:open="(v: boolean) => (editing = v)"
    >
      <div class="form">
        <EcField label="What for" for="clm-kind">
          <Select v-model="kind" input-id="clm-kind" :options="kinds" option-label="label" option-value="value" :disabled="!!resubmitting" fluid />
        </EcField>

        <EcField v-if="kind === 'External examining'" label="Appointment" for="clm-appt" :hint="appointmentOptions.length ? undefined : 'Every appointment with a fee is claimed already'">
          <Select v-model="appointment" input-id="clm-appt" :options="appointmentOptions" option-label="label" option-value="value" fluid />
        </EcField>

        <template v-else>
          <div v-for="(l, i) in lines" :key="i" class="line">
            <EcField label="Date" :for="`clm-date-${i}`">
              <DatePicker v-model="l.date" :input-id="`clm-date-${i}`" :max-date="new Date()" date-format="d M yy" fluid />
            </EcField>
            <EcField v-if="usesClass" label="Class" :for="`clm-class-${i}`">
              <Select v-model="l.student_group" :input-id="`clm-class-${i}`" :options="classOptions" option-label="label" option-value="value" filter fluid />
            </EcField>
            <EcField v-else label="Examination" :for="`clm-desc-${i}`">
              <InputText :id="`clm-desc-${i}`" v-model="l.description" placeholder="Paper and venue" fluid />
            </EcField>
            <EcField :label="UNIT[kind] === 'scripts' ? 'Scripts' : 'Hours'" :for="`clm-qty-${i}`">
              <InputNumber v-model="l.quantity" :input-id="`clm-qty-${i}`" :min="0" :max-fraction-digits="UNIT[kind] === 'scripts' ? 0 : 2" fluid />
            </EcField>
            <EcButton label="Remove" size="sm" variant="ghost" :disabled="lines.length === 1" @click="lines.splice(i, 1)" />
          </div>
          <div>
            <EcButton label="Add a line" size="sm" variant="secondary" @click="lines.push(blank())" />
          </div>
          <Message v-if="usesClass && !classOptions.length" severity="warn" :closable="false">You are not allocated to any class, so there is nothing to claim for yet.</Message>
        </template>
        <p class="total">Total {{ formatMoney(total) }}</p>
      </div>
      <template #footer>
        <EcButton label="Cancel" variant="ghost" @click="editing = false" />
        <EcButton :label="resubmitting ? 'Submit again' : 'Submit claim'" :loading="busy" :disabled="!ready" @click="send" />
      </template>
    </EcModal>

    <EcModal
      :open="!!acting"
      :title="acting ? `${ACT_TITLE[acting.act]}: ${acting.claim.claimant_name}` : ''"
      :description="acting ? `${acting.claim.kind}, ${month(acting.claim.period)}, ${formatMoney(acting.claim.total)}` : undefined"
      size="md"
      @update:open="(v: boolean) => !v && (acting = null)"
    >
      <EcField v-if="acting?.act === 'return'" label="Why it goes back" for="clm-note" hint="The claimant sees this and corrects the claim">
        <Textarea id="clm-note" v-model="note" rows="3" auto-resize fluid />
      </EcField>
      <EcField v-else-if="acting?.act === 'pay'" label="Payment reference" for="clm-note">
        <InputText id="clm-note" v-model="note" fluid />
      </EcField>
      <p v-else-if="acting?.act === 'verify'" class="say">You confirm the work was done as claimed.</p>
      <p v-else-if="acting?.act === 'approve'" class="say">
        {{ acting.claim.employee ? "It is paid in the next payroll the Payroll Officer prepares." : "Finance pays it and records the payment reference." }}
      </p>
      <p v-else-if="acting?.act === 'withdraw'" class="say">The claim is closed. You can make a new one later.</p>
      <template #footer>
        <EcButton label="Cancel" variant="ghost" @click="acting = null" />
        <EcButton
          :label="acting ? ACT_TITLE[acting.act].replace(' the claim', '') : 'Done'"
          :variant="acting?.act === 'withdraw' || acting?.act === 'return' ? 'danger' : 'primary'"
          :loading="busy"
          :disabled="!actReady"
          @click="act"
        />
      </template>
    </EcModal>
  </section>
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
.work {
  max-width: 28rem;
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
.line {
  display: grid;
  grid-template-columns: 10rem 1fr 7rem auto;
  gap: 0.5rem;
  align-items: end;
}
@media (max-width: 700px) {
  .line {
    grid-template-columns: 1fr;
  }
}
.total {
  margin: 0;
  font-weight: 600;
  text-align: right;
}
.say {
  margin: 0;
  font-size: 0.875rem;
}
</style>
