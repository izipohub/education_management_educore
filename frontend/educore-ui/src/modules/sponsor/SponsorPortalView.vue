<script setup lang="ts">
import Message from "primevue/message";
import Select from "primevue/select";
import Textarea from "primevue/textarea";
import { useToast } from "primevue/usetoast";
import { onMounted, ref, watch } from "vue";
import { academicRecordUrl, sponsorStatementUrl } from "@/core/documents";
import { formatDate, formatMoney } from "@/core/format";
import EcButton from "@/core/ui/EcButton.vue";
import EcField from "@/core/ui/EcField.vue";
import EcModal from "@/core/ui/EcModal.vue";
import EcPanel from "@/core/ui/EcPanel.vue";
import EcSkeleton from "@/core/ui/EcSkeleton.vue";
import PageHeader from "@/core/ui/PageHeader.vue";
import StatTile from "@/core/ui/StatTile.vue";
import { type SponsorPortal, type SponsorPortalStudent, askToEndSponsorship, confirmSponsorship, getSponsorPortal } from "./api";

/**
 * A sponsor's own page: the students it pays for in a year, their progress, its invoices, payments and statement.
 * It confirms each student, or asks Financial Aid to end a sponsorship (ending cancels invoices, so Finance does it).
 */
const toast = useToast();
const data = ref<SponsorPortal | null>(null);
const error = ref("");
const year = ref<string | null>(null);
const busy = ref(false);
const ending = ref<SponsorPortalStudent | null>(null);
const reason = ref("");

async function load() {
  try {
    data.value = await getSponsorPortal(year.value);
    if (!year.value) year.value = data.value.academic_year;
  } catch (e) {
    error.value = e instanceof Error ? e.message : String(e);
  }
}
onMounted(load);
watch(year, (value, before) => {
  if (before !== null && value !== data.value?.academic_year) void load();
});

async function run(action: () => Promise<SponsorPortal>, done: string) {
  busy.value = true;
  try {
    data.value = await action();
    toast.add({ severity: "success", summary: done, life: 3000 });
    return true;
  } catch (e) {
    toast.add({ severity: "error", summary: "Not saved", detail: e instanceof Error ? e.message : String(e), life: 8000 });
    return false;
  } finally {
    busy.value = false;
  }
}

async function askToEnd() {
  const s = ending.value!;
  if (await run(() => askToEndSponsorship(s.sponsorship, reason.value), `Financial Aid is told to end ${s.name}'s sponsorship`)) {
    ending.value = null;
    reason.value = "";
  }
}
</script>

<template>
  <section class="page">
    <PageHeader :title="data?.sponsor.name ?? 'Sponsored students'" :subtitle="data ? `Sponsor number ${data.sponsor.number}: quote it on every payment` : undefined">
      <template v-if="data" #actions>
        <a v-if="year" class="pdf" :href="sponsorStatementUrl(data.sponsor.number, year)" target="_blank" rel="noopener">Statement {{ year }} (PDF)</a>
        <Select v-if="data.academic_years.length > 1" v-model="year" :options="data.academic_years" aria-label="Academic year" size="small" />
      </template>
    </PageHeader>
    <Message v-if="error" severity="error" :closable="false">{{ error }}</Message>
    <div v-else-if="!data" class="card"><EcSkeleton shape="lines" :rows="6" label="Loading" /></div>
    <template v-else>
      <div class="tiles">
        <StatTile label="Students" :value="data.students.filter((s) => s.status !== 'Withdrawn').length" />
        <StatTile label="You owe" :value="formatMoney(data.owing)" />
      </div>

      <EcPanel :title="`Students ${data.academic_year ?? ''}`" flush>
        <p v-if="!data.students.length" class="none ec-muted">No students recorded for this year.</p>
        <table v-else class="ec-table">
          <thead>
            <tr><th>Student</th><th>Cover</th><th v-if="data.sees_results">Progress</th><th class="num">Due</th><th></th></tr>
          </thead>
          <tbody>
            <tr v-for="s in data.students" :key="s.sponsorship">
              <td>
                {{ s.name }}
                <span class="sub">{{ [s.student, s.program, s.year_of_study ? `year ${s.year_of_study}` : null].filter(Boolean).join(" · ") }}</span>
                <span v-if="s.reference" class="sub">Your reference {{ s.reference }}</span>
              </td>
              <td>{{ s.cover }}<span class="sub">{{ s.status === "Withdrawn" ? "Ended" : s.status === "Waiting for approval" ? "Being confirmed by the university" : s.status === "Recorded" ? "Invoiced once registered" : formatMoney(s.amount) }}</span></td>
              <td v-if="data.sees_results">
                <template v-if="s.progress && s.progress.results">
                  {{ s.progress.passed }} of {{ s.progress.results }} modules passed
                  <span class="sub">{{ s.progress.credits }} credits</span>
                  <a class="sub" :href="academicRecordUrl(s.student)" target="_blank" rel="noopener">Progress report (PDF)</a>
                </template>
                <span v-else class="ec-muted">No published results yet</span>
              </td>
              <td class="num">{{ s.status === "Invoiced" ? formatMoney(s.owing) : "" }}</td>
              <td class="act">
                <template v-if="s.status !== 'Withdrawn'">
                  <span v-if="s.end_requested_on" class="sub warn">You asked to end this on {{ formatDate(s.end_requested_on) }}</span>
                  <template v-else>
                    <span v-if="s.confirmed_on" class="sub">Confirmed {{ formatDate(s.confirmed_on) }}</span>
                    <EcButton v-else label="Confirm" size="sm" variant="ghost" :loading="busy" @click="run(() => confirmSponsorship(s.sponsorship), `${s.name} confirmed`)" />
                    <EcButton label="Ask to end" size="sm" variant="quiet-danger" @click="ending = s" />
                  </template>
                </template>
              </td>
            </tr>
          </tbody>
        </table>
      </EcPanel>

      <EcPanel title="Invoices" flush>
        <p v-if="!data.invoices.length" class="none ec-muted">No invoices yet.</p>
        <table v-else class="ec-table">
          <thead><tr><th>Invoice</th><th>Date</th><th>Due by</th><th class="num">Amount</th><th class="num">Still due</th></tr></thead>
          <tbody>
            <tr v-for="i in data.invoices" :key="i.name">
              <td>{{ i.name }}</td>
              <td>{{ formatDate(i.posting_date) }}</td>
              <td>{{ formatDate(i.due_date) }}</td>
              <td class="num">{{ formatMoney(i.grand_total) }}</td>
              <td class="num">{{ formatMoney(i.outstanding_amount) }}</td>
            </tr>
          </tbody>
        </table>
      </EcPanel>

      <EcPanel title="Payments received" flush>
        <p v-if="!data.payments.length" class="none ec-muted">No payments recorded yet.</p>
        <table v-else class="ec-table">
          <thead><tr><th>Date</th><th>Your reference</th><th class="num">Amount</th></tr></thead>
          <tbody>
            <tr v-for="p in data.payments" :key="p.name">
              <td>{{ formatDate(p.posting_date) }}</td>
              <td>{{ p.reference_no || "None" }}</td>
              <td class="num">{{ formatMoney(p.paid_amount) }}</td>
            </tr>
          </tbody>
        </table>
      </EcPanel>
    </template>

    <EcModal :open="!!ending" :title="`Ask to end ${ending?.name ?? ''}'s sponsorship`" description="Financial Aid ends it and cancels what is still to be paid" size="md" @update:open="(v: boolean) => !v && (ending = null)">
      <EcField label="Why" for="end-reason">
        <Textarea id="end-reason" v-model="reason" rows="3" auto-resize />
      </EcField>
      <template #footer>
        <EcButton label="Cancel" variant="ghost" @click="ending = null" />
        <EcButton label="Ask to end" variant="danger" :loading="busy" :disabled="!reason.trim()" @click="askToEnd" />
      </template>
    </EcModal>
  </section>
</template>

<style scoped>
.page {
  display: grid;
  gap: 1rem;
}
.tiles {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(12rem, 1fr));
  gap: 1rem;
}
.none {
  margin: 0;
  padding: 1rem;
  font-size: 0.875rem;
}
.sub {
  display: block;
  color: var(--ec-muted);
  font-size: 0.8125rem;
}
.warn {
  color: var(--ec-danger, #b42318);
}
.act {
  text-align: right;
  white-space: nowrap;
}
.act :deep(button + button) {
  margin-left: 0.4rem;
}
</style>
