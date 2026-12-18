<script setup lang="ts">
import Checkbox from "primevue/checkbox";
import DatePicker from "primevue/datepicker";
import InputNumber from "primevue/inputnumber";
import InputText from "primevue/inputtext";
import Message from "primevue/message";
import Select from "primevue/select";
import Textarea from "primevue/textarea";
import { useToast } from "primevue/usetoast";
import { computed, onMounted, ref } from "vue";
import { useRoute } from "vue-router";
import { formatDate, fromIsoDate, toIsoDate } from "@/core/format";
import EcButton from "@/core/ui/EcButton.vue";
import EcField from "@/core/ui/EcField.vue";
import EcModal from "@/core/ui/EcModal.vue";
import EcPanel from "@/core/ui/EcPanel.vue";
import EcSkeleton from "@/core/ui/EcSkeleton.vue";
import EcTabs from "@/core/ui/EcTabs.vue";
import PageHeader from "@/core/ui/PageHeader.vue";
import {
  type Announcement,
  type AnnouncementsOverview,
  type Draft,
  discardAnnouncement,
  getAnnouncements,
  publishAnnouncement,
  saveAnnouncement,
  withdrawAnnouncement,
} from "./api";

/**
 * Announcements (educore.institution.announcements): what the student has received, and for a sender what they
 * wrote, to whom, and how many students have read it. A sender reaches only the students of their own campuses,
 * faculty or classes, whatever group they choose.
 */
type Tab = "received" | "sent";
const route = useRoute();
const toast = useToast();
const data = ref<AnnouncementsOverview | null>(null);
const error = ref("");
const busy = ref(false);
const tab = ref<Tab>("received");

async function load() {
  try {
    data.value = await getAnnouncements();
  } catch (e) {
    error.value = e instanceof Error ? e.message : String(e);
  }
}
onMounted(async () => {
  await load();
  if (data.value && (data.value.can_send || data.value.sent.length) && !data.value.received.length) tab.value = "sent";
});
const tabs = computed(() => {
  const d = data.value;
  if (!d) return [];
  const out: { value: Tab; label: string }[] = [];
  if (d.received.length || !(d.can_send || d.sent.length)) out.push({ value: "received", label: "Received" });
  if (d.can_send || d.sent.length) out.push({ value: "sent", label: "Sent" });
  return out;
});
const focus = computed(() => (typeof route.query.id === "string" ? route.query.id : null));

function failed(e: unknown) {
  toast.add({ severity: "error", summary: "Not done", detail: e instanceof Error ? e.message : String(e), life: 8000 });
}

// --- writing ----------------------------------------------------------------------------------------------------
const editing = ref(false);
const editingName = ref<string | null>(null);
const blank = (): Draft => ({
  title: "",
  message: "",
  audience: null,
  campus: null,
  faculty: null,
  program: null,
  year: null,
  student_group: null,
  by_email: false,
  by_text: false,
  to_guardians: false,
  shown_until: null,
});
const draft = ref<Draft>(blank());
const until = ref<Date | null>(null);
const opts = computed(() => data.value?.options);
function start(from?: Announcement) {
  editingName.value = from?.name ?? null;
  draft.value = from
    ? {
        title: from.title,
        message: from.message,
        audience: from.audience,
        campus: from.campus,
        faculty: from.faculty,
        program: from.program,
        year: from.year || null,
        student_group: from.student_group,
        by_email: !!from.by_email,
        by_text: !!from.by_text,
        to_guardians: !!from.to_guardians,
        shown_until: from.shown_until,
      }
    : blank();
  until.value = from?.shown_until ? fromIsoDate(from.shown_until) : null;
  editing.value = true;
}
const needs = computed(() => {
  const a = draft.value.audience;
  return {
    campus: a === "Campus",
    optionalCampus: a === "All students" || a === "Programme" || a === "Year group",
    faculty: a === "Faculty",
    program: a === "Programme" || a === "Year group",
    year: a === "Year group",
    group: a === "Class",
  };
});
const ready = computed(() => {
  const d = draft.value;
  const n = needs.value;
  return (
    !!d.title.trim() &&
    !!d.message.trim() &&
    !!d.audience &&
    (!n.campus || !!d.campus) &&
    (!n.faculty || !!d.faculty) &&
    (!n.program || !!d.program) &&
    (!n.year || (d.year ?? 0) > 0) &&
    (!n.group || !!d.student_group)
  );
});
async function save(thenPublish: boolean) {
  if (!ready.value) return;
  busy.value = true;
  try {
    const saved = await saveAnnouncement({ ...draft.value, shown_until: until.value ? toIsoDate(until.value) : null }, editingName.value);
    editingName.value = saved.name;
    if (thenPublish) {
      const sent = await publishAnnouncement(saved.name);
      toast.add({ severity: "success", summary: "Announcement sent", detail: `${sent.recipients} students`, life: 4000 });
      editing.value = false;
    } else {
      toast.add({ severity: "success", summary: "Draft saved", detail: `It reaches ${saved.recipients} students`, life: 4000 });
    }
    await load();
    tab.value = "sent";
  } catch (e) {
    failed(e);
  } finally {
    busy.value = false;
  }
}
const withdrawing = ref<Announcement | null>(null);
async function withdraw() {
  if (!withdrawing.value) return;
  busy.value = true;
  try {
    await withdrawAnnouncement(withdrawing.value.name);
    withdrawing.value = null;
    toast.add({ severity: "success", summary: "Announcement withdrawn", life: 3000 });
    await load();
  } catch (e) {
    failed(e);
  } finally {
    busy.value = false;
  }
}
async function discard(a: Announcement) {
  try {
    await discardAnnouncement(a.name);
    await load();
  } catch (e) {
    failed(e);
  }
}
function to(a: Announcement) {
  const where = a.audience === "Campus" ? a.campus : a.audience === "Faculty" ? a.faculty : a.audience === "Class" ? a.student_group : a.program;
  const extra = a.audience === "Year group" ? `, year ${a.year}` : "";
  const campus = a.campus && a.audience !== "Campus" ? `, ${a.campus}` : "";
  return a.audience === "All students" ? `All students${campus}` : `${where ?? a.audience}${extra}${campus}`;
}
</script>

<template>
  <section class="page">
    <PageHeader title="Announcements" :subtitle="data?.can_send ? 'Messages to groups of students within your campus, faculty or classes' : 'Messages from the university, your faculty and your lecturers'">
      <template v-if="data?.can_send" #actions>
        <EcButton label="New announcement" size="sm" @click="start()" />
      </template>
    </PageHeader>
    <Message v-if="error" severity="error" :closable="false">{{ error }}</Message>
    <EcSkeleton v-if="!data && !error" shape="list" :rows="4" />

    <template v-else-if="data">
      <EcTabs v-if="tabs.length > 1" v-model="tab" :tabs="tabs" label="Announcements" />

      <template v-if="tab === 'received'">
        <p v-if="!data.received.length" class="empty">No announcements at the moment.</p>
        <EcPanel v-for="n in data.received" :key="n.name" :title="n.title" :note="`${n.published_by}, ${formatDate(n.published_on)}`" :class="{ focus: focus === n.name }">
          <p class="message">{{ n.message }}</p>
        </EcPanel>
      </template>

      <EcPanel v-else title="Sent" flush>
        <p v-if="!data.sent.length" class="empty">You have not written an announcement yet.</p>
        <table v-else class="ec-table">
          <thead>
            <tr>
              <th>Announcement</th>
              <th>To</th>
              <th class="num">Students</th>
              <th class="num">Read</th>
              <th>Status</th>
              <th></th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="a in data.sent" :key="a.name" :class="{ focus: focus === a.name }">
              <td>{{ a.title }}<span class="sub">{{ a.published_on ? `${a.published_by}, ${formatDate(a.published_on)}` : "Not sent" }}</span></td>
              <td>{{ to(a) }}</td>
              <td class="num">{{ a.recipients }}</td>
              <td class="num">{{ a.status === "Draft" ? "" : a.read }}</td>
              <td>{{ a.status }}<span v-if="a.status === 'Published' && a.shown_until" class="sub">Shown until {{ formatDate(a.shown_until) }}</span></td>
              <td class="act">
                <template v-if="a.status === 'Draft'">
                  <EcButton label="Discard" size="sm" variant="quiet-danger" @click="discard(a)" />
                  <EcButton label="Continue" size="sm" variant="ghost" @click="start(a)" />
                </template>
                <EcButton v-else-if="a.status === 'Published' && data.can_send" label="Withdraw" size="sm" variant="quiet-danger" @click="withdrawing = a" />
              </td>
            </tr>
          </tbody>
        </table>
      </EcPanel>
    </template>

    <EcModal
      :open="editing"
      title="New announcement"
      description="Students you may reach get it in their EduCore inbox and on their Announcements page. Once sent it is not changed: withdraw it and send a new one."
      size="lg"
      @update:open="(v: boolean) => (editing = v)"
    >
      <div v-if="opts" class="form">
        <EcField label="To" for="ann-aud">
          <Select v-model="draft.audience" input-id="ann-aud" :options="opts.audiences" fluid />
        </EcField>
        <div class="row">
          <EcField v-if="needs.campus || needs.optionalCampus" :label="needs.campus ? 'Campus' : 'Campus (optional)'" for="ann-campus">
            <Select v-model="draft.campus" input-id="ann-campus" :options="opts.campuses" :show-clear="!needs.campus" fluid />
          </EcField>
          <EcField v-if="needs.faculty" label="Faculty" for="ann-fac">
            <Select v-model="draft.faculty" input-id="ann-fac" :options="opts.faculties" filter fluid />
          </EcField>
          <EcField v-if="needs.program" label="Programme" for="ann-prog">
            <Select v-model="draft.program" input-id="ann-prog" :options="opts.programmes" filter fluid />
          </EcField>
          <EcField v-if="needs.year" label="Year of study" for="ann-year">
            <InputNumber v-model="draft.year" input-id="ann-year" :min="1" :max="10" fluid />
          </EcField>
          <EcField v-if="needs.group" label="Class" for="ann-class" :hint="opts.classes.length ? undefined : 'You have no classes to write to'">
            <Select v-model="draft.student_group" input-id="ann-class" :options="opts.classes" filter fluid />
          </EcField>
        </div>
        <EcField label="Title" for="ann-title">
          <InputText id="ann-title" v-model="draft.title" maxlength="140" fluid />
        </EcField>
        <EcField label="Message" for="ann-msg">
          <Textarea id="ann-msg" v-model="draft.message" rows="6" auto-resize fluid />
        </EcField>
        <EcField label="Shown until" for="ann-until" :hint="`Leave empty for ${opts.days} days`">
          <DatePicker v-model="until" input-id="ann-until" :min-date="new Date()" date-format="d M yy" show-button-bar fluid />
        </EcField>
        <div class="checks">
          <label><Checkbox v-model="draft.by_email" binary /> Also by email</label>
          <label v-if="opts.by_text"><Checkbox v-model="draft.by_text" binary /> Also by text message (each text is charged)</label>
          <label v-if="opts.to_guardians"><Checkbox v-model="draft.to_guardians" binary /> Guardians see it too</label>
        </div>
      </div>
      <template #footer>
        <EcButton label="Cancel" variant="ghost" @click="editing = false" />
        <EcButton label="Save draft" variant="secondary" :loading="busy" :disabled="!ready" @click="save(false)" />
        <EcButton label="Send" :loading="busy" :disabled="!ready" @click="save(true)" />
      </template>
    </EcModal>

    <EcModal :open="!!withdrawing" :title="withdrawing ? `Withdraw: ${withdrawing.title}` : ''" description="It leaves the students' Announcements pages, and notices nobody has read yet are taken back. Emails and texts already sent stay sent." size="sm" @update:open="(v: boolean) => !v && (withdrawing = null)">
      <template #footer>
        <EcButton label="Cancel" variant="ghost" @click="withdrawing = null" />
        <EcButton label="Withdraw" variant="danger" :loading="busy" @click="withdraw" />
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
.message {
  margin: 0;
  white-space: pre-line;
  font-size: 0.9375rem;
}
.focus {
  outline: 2px solid var(--ec-accent, #2563eb);
  outline-offset: 2px;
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
.row {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(12rem, 1fr));
  gap: 0.5rem;
}
.checks {
  display: grid;
  gap: 0.5rem;
  font-size: 0.875rem;
}
.checks label {
  display: flex;
  gap: 0.5rem;
  align-items: center;
}
</style>
