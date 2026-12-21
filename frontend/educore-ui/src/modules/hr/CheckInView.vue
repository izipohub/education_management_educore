<script setup lang="ts">
import Message from "primevue/message";
import Textarea from "primevue/textarea";
import { useToast } from "primevue/usetoast";
import { computed, onMounted, ref } from "vue";
import { formatDate, fromIsoDate, todayIso } from "@/core/format";
import EcButton from "@/core/ui/EcButton.vue";
import EcField from "@/core/ui/EcField.vue";
import EcModal from "@/core/ui/EcModal.vue";
import EcPanel from "@/core/ui/EcPanel.vue";
import EcSkeleton from "@/core/ui/EcSkeleton.vue";
import PageHeader from "@/core/ui/PageHeader.vue";
import StatusTag from "@/core/ui/StatusTag.vue";
import { type Day, type MyAttendance, type NeedsReason, type Place, checkInOrOut, describeDay, explainDay, getMine, locate, shiftMonth } from "./attendance";

/**
 * Checking in and out: on campus by the device's location, away from campus with a reason the line manager sees.
 * Below, the month's days as judged against the working day, and an explanation for any flagged day.
 */
const toast = useToast();
const data = ref<MyAttendance | null>(null);
const error = ref("");
const busy = ref(false);
const month = ref<string | undefined>(undefined);

async function load() {
  try {
    data.value = await getMine(month.value);
  } catch (e) {
    error.value = e instanceof Error ? e.message : String(e);
  }
}
onMounted(load);

const fail = (e: unknown) => toast.add({ severity: "error", summary: e instanceof Error ? e.message : String(e), life: 6000 });
const today = computed(() => data.value?.today);
const checkingIn = computed(() => data.value?.next !== "OUT");
const state = computed(() => {
  const t = today.value;
  if (!t) return "";
  if (t.in_now) return `Checked in at ${t.first_in}`;
  if (t.last_out) return `Checked out at ${t.last_out}`;
  if (t.leave && !t.half_day) return `On ${t.leave.toLowerCase()} today`;
  if (t.holiday) return `${t.holiday}: no working day`;
  return "Not checked in today";
});
const monthLabel = computed(() => (data.value?.month ? fromIsoDate(data.value.month).toLocaleDateString("en-GB", { month: "long", year: "numeric" }) : ""));
const thisMonth = computed(() => !month.value || month.value.slice(0, 7) === todayIso().slice(0, 7));
async function go(by: number) {
  if (!data.value?.month) return;
  month.value = shiftMonth(data.value.month, by);
  await load();
}

// --- checking in and out ------------------------------------------------------------------------------
const place = ref<Place | null>(null);
const away = ref<NeedsReason | null>(null);
const reason = ref("");
async function check() {
  busy.value = true;
  try {
    place.value = await locate();
    await send();
  } finally {
    busy.value = false;
  }
}
async function send(withReason?: string) {
  try {
    const result = await checkInOrOut(place.value, withReason);
    if (result.needs_reason) {
      away.value = result;
      reason.value = "";
      return;
    }
    away.value = null;
    month.value = undefined;
    data.value = result;
    toast.add({ severity: "success", summary: `${result.log_type === "IN" ? "Checked in" : "Checked out"} at ${result.time.slice(11, 16)}`, life: 3000 });
  } catch (e) {
    fail(e);
  }
}
async function sendAway() {
  busy.value = true;
  try {
    await send(reason.value.trim());
  } finally {
    busy.value = false;
  }
}
const distance = (m: number) => (m >= 1000 ? `${(m / 1000).toFixed(1)} km` : `${m} m`);
const awayText = computed(() => {
  const a = away.value;
  if (!a) return "";
  if (!a.located) return "Your device did not give its location, so EduCore cannot confirm you are on campus.";
  return a.campus && a.distance !== null ? `You are about ${distance(a.distance)} from ${a.campus}.` : "You are not on a campus.";
});

// --- explaining a flagged day ---------------------------------------------------------------------------
const explaining = ref<Day | null>(null);
const explanation = ref("");
function openExplain(d: Day) {
  explaining.value = d;
  explanation.value = d.explanation ?? "";
}
async function storeExplanation() {
  const d = explaining.value;
  if (!d) return;
  busy.value = true;
  try {
    data.value = await explainDay(d.date, explanation.value.trim(), month.value);
    explaining.value = null;
    toast.add({ severity: "success", summary: "Explanation sent to your line manager", life: 3000 });
  } catch (e) {
    fail(e);
  } finally {
    busy.value = false;
  }
}
const weekday = (date: string) => fromIsoDate(date).toLocaleDateString("en-GB", { weekday: "short", day: "numeric", month: "short" });
</script>

<template>
  <section class="page">
    <PageHeader
      title="Check-in"
      :subtitle="data?.hours ? `Working day ${data.hours.starts_at} to ${data.hours.ends_at}, ${data.hours.grace_minutes} minutes' grace` : 'Your working day'"
    />
    <Message v-if="error" severity="error" :closable="false">{{ error }}</Message>
    <div v-else-if="!data" class="card"><EcSkeleton shape="lines" :rows="5" label="Loading" /></div>
    <Message v-else-if="!data.checks_in" severity="info" :closable="false">Your position does not check in.</Message>

    <template v-else>
      <article class="now ec-card">
        <div>
          <p class="state">{{ state }}</p>
          <p class="ec-muted">
            {{ formatDate(today!.date) }}
            <template v-if="today!.away.length"> · away: {{ today!.away.join("; ") }}</template>
          </p>
        </div>
        <EcButton :label="checkingIn ? 'Check in' : 'Check out'" variant="primary" :loading="busy && !away" @click="check" />
      </article>
      <Message v-if="data.to_explain" severity="warn" :closable="false">
        {{ data.to_explain === 1 ? "One day is" : `${data.to_explain} days are` }} flagged without your explanation. Your line manager decides each one.
      </Message>

      <EcPanel :title="monthLabel" flush>
        <template #note>
          <EcButton label="Previous month" variant="ghost" size="sm" @click="go(-1)" />
          <EcButton v-if="!thisMonth" label="Next month" variant="ghost" size="sm" @click="go(1)" />
        </template>
        <p v-if="!data.days?.length" class="empty ec-muted">No days yet.</p>
        <table v-else class="ec-table">
          <thead>
            <tr><th>Day</th><th>Times</th><th>Flagged</th><th>Decision</th><th></th></tr>
          </thead>
          <tbody>
            <tr v-for="d in data.days" :key="d.date" :class="{ off: !d.judged }">
              <td>{{ weekday(d.date) }}</td>
              <td>
                {{ describeDay(d) }}
                <span v-if="d.away.length" class="sub">Away: {{ d.away.join("; ") }}</span>
              </td>
              <td>
                <span class="tags"><StatusTag v-for="f in d.flags" :key="f" kind="attendance" :value="f" /></span>
                <span v-if="d.explanation" class="sub">{{ d.explanation }}</span>
              </td>
              <td>
                <StatusTag v-if="d.outcome" kind="attendance" :value="d.outcome" />
                <span v-if="d.decision_note" class="sub">{{ d.decision_note }}</span>
              </td>
              <td class="act">
                <EcButton v-if="d.flags.length && !d.outcome" :label="d.explanation ? 'Change explanation' : 'Explain'" variant="ghost" size="sm" @click="openExplain(d)" />
              </td>
            </tr>
          </tbody>
        </table>
      </EcPanel>
    </template>
  </section>

  <EcModal
    :open="away !== null"
    :title="away?.log_type === 'OUT' ? 'Check out away from campus' : 'Check in away from campus'"
    :description="awayText"
    @update:open="(v: boolean) => !v && (away = null)"
  >
    <EcField label="Where you are and why" for="away-reason" hint="Your line manager sees this.">
      <Textarea id="away-reason" v-model="reason" rows="2" auto-resize fluid />
    </EcField>
    <template #footer>
      <EcButton label="Cancel" variant="ghost" @click="away = null" />
      <EcButton :label="away?.log_type === 'OUT' ? 'Check out' : 'Check in'" variant="primary" :disabled="!reason.trim()" :loading="busy" @click="sendAway" />
    </template>
  </EcModal>

  <EcModal
    :open="explaining !== null"
    :title="explaining ? `${weekday(explaining.date)}: ${explaining.flags.join(', ').toLowerCase()}` : ''"
    description="Your line manager reads this before deciding."
    @update:open="(v: boolean) => !v && (explaining = null)"
  >
    <EcField label="Explanation" for="explain-text">
      <Textarea id="explain-text" v-model="explanation" rows="3" auto-resize fluid />
    </EcField>
    <template #footer>
      <EcButton label="Cancel" variant="ghost" @click="explaining = null" />
      <EcButton label="Send" variant="primary" :disabled="!explanation.trim()" :loading="busy" @click="storeExplanation" />
    </template>
  </EcModal>
</template>

<style scoped>
.page {
  display: grid;
  gap: 1rem;
}

.now {
  display: flex;
  flex-wrap: wrap;
  gap: 1rem;
  align-items: center;
  justify-content: space-between;
  padding: 1.25rem;
}

.now p {
  margin: 0;
}

.state {
  font-size: 1.25rem;
  font-weight: 600;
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

.tags {
  display: inline-flex;
  flex-wrap: wrap;
  gap: 0.25rem;
}

.off td {
  color: var(--ec-muted);
}

.act {
  text-align: right;
  white-space: nowrap;
}
</style>
