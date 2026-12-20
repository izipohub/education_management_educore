<script setup lang="ts">
import Message from "primevue/message";
import Textarea from "primevue/textarea";
import { useToast } from "primevue/usetoast";
import { computed, onMounted, ref } from "vue";
import EcButton from "@/core/ui/EcButton.vue";
import EcField from "@/core/ui/EcField.vue";
import EcPanel from "@/core/ui/EcPanel.vue";
import EcSegmented from "@/core/ui/EcSegmented.vue";
import RecordPage from "@/core/ui/RecordPage.vue";
import { formatDate } from "@/core/format";
import { type ExaminerSheet, type Verdict, examinerSheet, reportOnSecondSitting, reportOnSheet } from "./externalExaminers";

/**
 * A moderated class's marks for the external examiner: student numbers and marks, the department's moderation notes,
 * and the examiner's verdict for the examination board. The examiner changes no mark. The second sitting
 * (supplementary and special examinations) is reviewed the same way once the department has moderated it.
 */
const props = defineProps<{ group: string }>();
const toast = useToast();
const sheet = ref<ExaminerSheet | null>(null);
const error = ref("");
const verdict = ref<Verdict>("Endorsed");
const report = ref("");
const saving = ref(false);

const suppVerdict = ref<Verdict>("Endorsed");
const suppReport = ref("");
onMounted(async () => {
  try {
    sheet.value = await examinerSheet(props.group);
    if (sheet.value.examiner) {
      verdict.value = sheet.value.examiner.verdict;
      report.value = sheet.value.examiner.report ?? "";
    }
    const second = sheet.value.second_sitting?.examiner;
    if (second) {
      suppVerdict.value = second.verdict;
      suppReport.value = second.report ?? "";
    }
  } catch (e) {
    error.value = e instanceof Error ? e.message : String(e);
  }
});

const back = { to: { name: "examiner" }, label: "External moderation" };
const title = computed(() => (sheet.value ? `${sheet.value.code} ${sheet.value.course}` : undefined));
const subtitle = computed(() => {
  const s = sheet.value;
  if (!s) return undefined;
  return [s.campus, s.academic_year, s.moderated_on ? `moderated ${formatDate(s.moderated_on)}` : null].filter(Boolean).join(" · ");
});
const verdicts = [
  { value: "Endorsed" as Verdict, label: "Endorse the marks" },
  { value: "Concerns raised" as Verdict, label: "Raise concerns" },
];
const ready = computed(() => verdict.value === "Endorsed" || report.value.trim().length > 0);
const show = (n: number | null) => (n === null || n === undefined ? "—" : String(n));

const suppReady = computed(() => suppVerdict.value === "Endorsed" || suppReport.value.trim().length > 0);
async function saveSupp() {
  if (!suppReady.value) return;
  saving.value = true;
  try {
    sheet.value = await reportOnSecondSitting(props.group, suppVerdict.value, suppReport.value);
    toast.add({ severity: "success", summary: "Review recorded", detail: "The examination board sees it with the second-sitting marks", life: 3000 });
  } catch (e) {
    toast.add({ severity: "error", summary: "Not saved", detail: e instanceof Error ? e.message : String(e), life: 8000 });
  } finally {
    saving.value = false;
  }
}

async function save() {
  if (!ready.value) return;
  saving.value = true;
  try {
    sheet.value = await reportOnSheet(props.group, verdict.value, report.value);
    toast.add({ severity: "success", summary: "Review recorded", detail: "The examination board sees it with the marks", life: 3000 });
  } catch (e) {
    toast.add({ severity: "error", summary: "Not saved", detail: e instanceof Error ? e.message : String(e), life: 8000 });
  } finally {
    saving.value = false;
  }
}
</script>

<template>
  <RecordPage :back="back" :title="title" :subtitle="subtitle" :error="error" :loading="!sheet && !error">
    <template v-if="sheet">
      <div class="sheet">
        <EcPanel title="Your review" :note="sheet.can_report ? 'Before the examination board meets' : 'The board has approved the marks'">
          <template v-if="sheet.can_report">
            <EcSegmented v-model="verdict" :options="verdicts" label="Verdict" />
            <EcField :label="verdict === 'Endorsed' ? 'Comments (optional)' : 'Your concerns'" for="examiner-report" hint="The examination board reads this with the marks">
              <Textarea id="examiner-report" v-model="report" rows="4" auto-resize fluid />
            </EcField>
          </template>
          <template v-else>
            <p v-if="sheet.examiner" class="verdict"><strong>{{ sheet.examiner.verdict }}</strong><template v-if="sheet.examiner.report">: {{ sheet.examiner.report }}</template></p>
            <p v-else class="ec-muted verdict">You did not record a review before the board approved these marks.</p>
          </template>
          <p v-if="sheet.examiner?.on" class="ec-muted when">Recorded {{ formatDate(sheet.examiner.on) }}</p>
          <template v-if="sheet.can_report" #footer>
            <EcButton :label="sheet.examiner ? 'Update review' : 'Record review'" :loading="saving" :disabled="!ready" @click="save" />
          </template>
        </EcPanel>

        <EcPanel v-if="sheet.second_sitting" title="Second sitting" :note="sheet.second_sitting.can_report ? 'Moderated, before the examination board meets' : 'The board has published these results'" flush>
          <table class="ec-table">
            <thead>
              <tr><th>Student number</th><th>Examination</th><th class="num">First attempt</th><th class="num">Mark</th><th class="num">Final</th><th>Result</th></tr>
            </thead>
            <tbody>
              <tr v-for="e in sheet.second_sitting.entries" :key="e.student">
                <td>{{ e.student }}</td>
                <td>{{ e.sitting }}</td>
                <td class="num">{{ e.sitting === "Special" ? "Absent" : show(e.first_final_mark) }}</td>
                <td class="num">{{ show(e.exam_mark) }}</td>
                <td class="num">{{ show(e.final_mark) }}</td>
                <td>{{ e.result || "—" }}</td>
              </tr>
            </tbody>
          </table>
          <div class="supp-review">
            <template v-if="sheet.second_sitting.can_report">
              <EcSegmented v-model="suppVerdict" :options="verdicts" label="Verdict on the second sitting" />
              <EcField :label="suppVerdict === 'Endorsed' ? 'Comments (optional)' : 'Your concerns'" for="supp-report" hint="The examination board reads this with the marks">
                <Textarea id="supp-report" v-model="suppReport" rows="3" auto-resize fluid />
              </EcField>
            </template>
            <p v-else-if="sheet.second_sitting.examiner" class="verdict"><strong>{{ sheet.second_sitting.examiner.verdict }}</strong><template v-if="sheet.second_sitting.examiner.report">: {{ sheet.second_sitting.examiner.report }}</template></p>
            <p v-else class="ec-muted verdict">You did not record a review before the board published these results.</p>
          </div>
          <template v-if="sheet.second_sitting.can_report" #footer>
            <EcButton :label="sheet.second_sitting.examiner ? 'Update review' : 'Record review'" :loading="saving" :disabled="!suppReady" @click="saveSupp" />
          </template>
        </EcPanel>

        <Message severity="info" :closable="false">
          Student numbers only: names and the rest of each student's record are not shown to examiners.
          Pass mark {{ show(sheet.rules.pass_mark) }}, CA {{ show(sheet.rules.ca_weight) }}% of the final mark.
        </Message>

        <EcPanel title="Marks" :note="sheet.summary.pass_rate !== null ? `Pass rate ${sheet.summary.pass_rate}% · average ${show(sheet.summary.average)}` : undefined" flush>
          <table class="ec-table">
            <thead>
              <tr>
                <th>Student number</th>
                <th class="num">CA</th>
                <th class="num">Examination</th>
                <th class="num">Final</th>
                <th>Grade</th>
                <th>Result</th>
                <th>Moderation</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="e in sheet.entries" :key="e.student">
                <td>{{ e.student }}</td>
                <td class="num">{{ show(e.ca_mark) }}</td>
                <td class="num">{{ show(e.exam_mark) }}</td>
                <td class="num">{{ show(e.final_mark) }}</td>
                <td>{{ e.grade || "—" }}</td>
                <td>{{ e.result || "—" }}</td>
                <td class="note">{{ e.moderation_note || "" }}</td>
              </tr>
            </tbody>
          </table>
        </EcPanel>
      </div>
    </template>
  </RecordPage>
</template>

<style scoped>
.sheet {
  display: grid;
  gap: 1rem;
}
.verdict,
.when {
  margin: 0;
}
.when {
  margin-top: 0.5rem;
  font-size: 0.8125rem;
}
.supp-review {
  display: grid;
  gap: 0.75rem;
  padding: 1rem 1.25rem;
}
.note {
  color: var(--ec-muted);
  font-size: 0.8125rem;
}
</style>
