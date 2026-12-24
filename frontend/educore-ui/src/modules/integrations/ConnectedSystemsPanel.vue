<script setup lang="ts">
import Checkbox from "primevue/checkbox";
import InputText from "primevue/inputtext";
import Message from "primevue/message";
import Select from "primevue/select";
import ToggleSwitch from "primevue/toggleswitch";
import { useToast } from "primevue/usetoast";
import { computed, onMounted, ref } from "vue";
import { formatDate } from "@/core/format";
import EcButton from "@/core/ui/EcButton.vue";
import EcField from "@/core/ui/EcField.vue";
import EcModal from "@/core/ui/EcModal.vue";
import EcPanel from "@/core/ui/EcPanel.vue";
import EcSkeleton from "@/core/ui/EcSkeleton.vue";
import StatusTag from "@/core/ui/StatusTag.vue";
import {
  type ConnectedSystem,
  type Delivery,
  type Shown,
  type Systems,
  fetchKodebook,
  getDeliveries,
  getSystems,
  issueAccess,
  newSecret,
  saveSystem,
  sendAgain,
  testSystem,
} from "./api";

/**
 * Systems connected by signed events (educore.learning.events): KodeBook, a learning platform, a finance system.
 * Each gets the events it wants, signed with its own secret and tried again until it answers; a system that sends
 * marks signs in with its own API key, and its marks wait in the lecturer's gradebook to be checked and saved.
 * Secrets and keys are shown once, when made.
 */
const KINDS = ["Learning platform", "Finance system", "Identity system", "KodeBook", "Other"];
const toast = useToast();
const data = ref<Systems | null>(null);
const error = ref("");
const busy = ref(false);
const log = ref<Delivery[]>([]);
const editing = ref<ConnectedSystem | null | undefined>(undefined);
const draft = ref({ endpoint_name: "", enabled: true, kind: "Other", url: "", every: true, events: [] as string[], receives: false, kodebook_url: "", kodebook_key: "", webhook_secret: "" });
const shown = ref<(Shown & { system: string }) | null>(null);

async function load() {
  try {
    data.value = await getSystems();
    log.value = await getDeliveries();
  } catch (e) {
    error.value = e instanceof Error ? e.message : String(e);
  }
}
onMounted(load);

const failed = computed(() => log.value.filter((d) => d.status === "Failed"));

function edit(s: ConnectedSystem | null) {
  const listed = (s?.events ?? "").split("\n").filter(Boolean);
  Object.assign(draft.value, {
    endpoint_name: s?.endpoint_name ?? "",
    enabled: s ? Boolean(s.enabled) : true,
    kind: s?.kind ?? "Other",
    url: s?.url ?? "",
    every: listed.length === 0,
    events: listed,
    receives: Boolean(s?.receives),
    kodebook_url: s?.kodebook_url ?? "",
    kodebook_key: "",
    webhook_secret: "",
  });
  editing.value = s;
}

function fail(summary: string, e: unknown) {
  toast.add({ severity: "error", summary, detail: e instanceof Error ? e.message : String(e), life: 8000 });
}

async function save() {
  busy.value = true;
  try {
    const got = await saveSystem({
      ...(editing.value ? { name: editing.value.name } : {}),
      endpoint_name: draft.value.endpoint_name.trim(),
      enabled: draft.value.enabled ? 1 : 0,
      kind: draft.value.kind,
      url: draft.value.url.trim() || null,
      events: draft.value.every ? "" : draft.value.events.join("\n"),
      receives: draft.value.receives ? 1 : 0,
      kodebook_url: draft.value.kodebook_url.trim() || null,
      ...(draft.value.kodebook_key ? { kodebook_key: draft.value.kodebook_key } : {}),
      ...(draft.value.webhook_secret ? { webhook_secret: draft.value.webhook_secret } : {}),
    });
    editing.value = undefined;
    if (got.secret) shown.value = { system: got.endpoint_name, secret: got.secret };
    toast.add({ severity: "success", summary: "Saved", life: 2500 });
    await load();
  } catch (e) {
    fail("Not saved", e);
  } finally {
    busy.value = false;
  }
}

async function secret(s: ConnectedSystem) {
  busy.value = true;
  try {
    const got = await newSecret(s.name);
    shown.value = { system: s.endpoint_name, secret: got.secret };
    await load();
  } catch (e) {
    fail("No new secret", e);
  } finally {
    busy.value = false;
  }
}

async function access(s: ConnectedSystem) {
  busy.value = true;
  try {
    const got = await issueAccess(s.name);
    shown.value = { system: s.endpoint_name, api_key: got.api_key, api_secret: got.api_secret };
    await load();
  } catch (e) {
    fail("No API key issued", e);
  } finally {
    busy.value = false;
  }
}

async function test(s: ConnectedSystem) {
  busy.value = true;
  try {
    const r = await testSystem(s.name);
    if (r.ok) toast.add({ severity: "success", summary: `${s.endpoint_name} received the test`, detail: `Answered ${r.response_code}`, life: 5000 });
    else toast.add({ severity: "error", summary: `${s.endpoint_name} did not receive the test`, detail: r.error ?? "", life: 8000 });
    log.value = await getDeliveries();
  } catch (e) {
    fail("Test not sent", e);
  } finally {
    busy.value = false;
  }
}

async function again(d: Delivery) {
  busy.value = true;
  try {
    const r = await sendAgain(d.name);
    toast.add(r.ok ? { severity: "success", summary: "Received", life: 2500 } : { severity: "warn", summary: "Still not received", detail: r.last_error ?? "", life: 6000 });
    await load();
  } catch (e) {
    fail("Not sent", e);
  } finally {
    busy.value = false;
  }
}

async function kodebook(s: ConnectedSystem) {
  busy.value = true;
  try {
    const r = await fetchKodebook(s.name);
    toast.add({
      severity: "success",
      summary: `Marks from ${s.endpoint_name}`,
      detail: `${r.new} new, ${r.changed} changed${r.skipped ? `, ${r.skipped} for students or courses not in EduCore` : ""}`,
      life: 6000,
    });
    await load();
  } catch (e) {
    fail("Marks not fetched", e);
  } finally {
    busy.value = false;
  }
}

async function copy(text: string | null | undefined) {
  if (!text) return;
  await navigator.clipboard?.writeText(text);
  toast.add({ severity: "success", summary: "Copied", life: 1500 });
}
</script>

<template>
  <EcPanel title="Connected systems" :note="data ? `${data.systems.filter((s) => s.enabled).length} on` : ''">
    <Message v-if="error" severity="error" :closable="false">{{ error }}</Message>
    <EcSkeleton v-else-if="!data" shape="lines" :rows="4" label="Loading" />
    <template v-else>
      <p class="ec-muted lead">
        A learning platform, a finance system or a coding lab such as KodeBook hears what happens in EduCore as signed events: students
        admitted, enrolled and leaving, and results published. Marks a system sends come in as evidence for the
        lecturer to check in the gradebook.
      </p>
      <p v-if="!data.systems.length" class="ec-muted">No system is connected yet.</p>
      <table v-else class="ec-table">
        <thead>
          <tr><th>System</th><th>Events</th><th>Last received</th><th class="num">Waiting</th><th class="num">Not received</th><th /></tr>
        </thead>
        <tbody>
          <tr v-for="s in data.systems" :key="s.name">
            <td>
              <button type="button" class="link" @click="edit(s)">{{ s.endpoint_name }}</button>
              <span class="ec-muted small"> · {{ s.kind }}{{ s.enabled ? "" : " · off" }}{{ s.receives ? " · sends marks" : "" }}</span>
              <div v-if="s.last_error" class="error small">{{ s.last_error }}</div>
            </td>
            <td class="small">{{ s.events ? s.events.split("\n").length : "All" }}</td>
            <td class="small">{{ s.last_sent_on ? formatDate(s.last_sent_on) : "Not yet" }}</td>
            <td class="num">{{ s.waiting }}</td>
            <td class="num">{{ s.failed }}</td>
            <td class="actions">
              <EcButton v-if="s.kind === 'KodeBook'" label="Fetch marks" variant="ghost" size="sm" :disabled="busy || !s.has_kodebook_key" @click="kodebook(s)" />
              <EcButton v-if="s.url" label="Test" variant="ghost" size="sm" :disabled="busy" @click="test(s)" />
              <EcButton :label="s.has_access ? 'New API key' : 'Issue API key'" variant="ghost" size="sm" :disabled="busy" @click="access(s)" />
              <EcButton label="New secret" variant="ghost" size="sm" :disabled="busy" @click="secret(s)" />
            </td>
          </tr>
        </tbody>
      </table>

      <template v-if="failed.length">
        <h4 class="sub">Not received</h4>
        <table class="ec-table">
          <thead><tr><th>Event</th><th>System</th><th>Happened</th><th>Last answer</th><th /></tr></thead>
          <tbody>
            <tr v-for="d in failed" :key="d.name">
              <td>{{ d.event }}</td>
              <td>{{ d.endpoint }}</td>
              <td class="small">{{ formatDate(d.occurred_at) }}</td>
              <td class="small">{{ d.last_error }}</td>
              <td class="actions"><EcButton label="Send again" variant="ghost" size="sm" :disabled="busy" @click="again(d)" /></td>
            </tr>
          </tbody>
        </table>
      </template>

      <template v-if="log.length">
        <h4 class="sub">Latest events</h4>
        <table class="ec-table">
          <thead><tr><th>Event</th><th>System</th><th>Happened</th><th>Status</th></tr></thead>
          <tbody>
            <tr v-for="d in log.slice(0, 20)" :key="d.name">
              <td>{{ d.event }}</td>
              <td>{{ d.endpoint }}</td>
              <td class="small">{{ formatDate(d.occurred_at) }}</td>
              <td><StatusTag kind="delivery" :value="d.status" /></td>
            </tr>
          </tbody>
        </table>
      </template>
    </template>
    <template #footer>
      <EcButton label="Connect a system" variant="primary" :disabled="!data" @click="edit(null)" />
    </template>
  </EcPanel>

  <EcModal :open="editing !== undefined" :title="editing ? editing.endpoint_name : 'Connect a system'" size="md" @update:open="(v: boolean) => !v && (editing = undefined)">
    <div class="form">
      <EcField v-if="!editing" label="Name" for="cs-name">
        <InputText id="cs-name" v-model="draft.endpoint_name" placeholder="e.g. Finance system" fluid />
      </EcField>
      <EcField label="Kind" for="cs-kind">
        <Select v-model="draft.kind" input-id="cs-kind" :options="KINDS" fluid />
      </EcField>
      <template v-if="draft.kind === 'KodeBook'">
        <EcField label="KodeBook address" for="cs-kb-url">
          <InputText id="cs-kb-url" v-model="draft.kodebook_url" placeholder="https://kodebook.example.edu" fluid />
        </EcField>
        <EcField label="KodeBook API key" :note="editing?.has_kodebook_key ? 'Saved; type a new one to replace it' : 'From KodeBook: Admin, Integrations, with the grades:read scope'" for="cs-kb-key">
          <InputText id="cs-kb-key" v-model="draft.kodebook_key" type="password" autocomplete="off" fluid />
        </EcField>
        <EcField label="KodeBook webhook secret" :note="editing?.has_webhook_secret ? 'Saved; type a new one to replace it' : 'Shown by KodeBook when its results.released webhook is made'" for="cs-kb-secret">
          <InputText id="cs-kb-secret" v-model="draft.webhook_secret" type="password" autocomplete="off" fluid />
        </EcField>
        <p v-if="editing?.webhook_url" class="ec-muted small">
          In KodeBook, point the results.released webhook at <code>{{ editing.webhook_url }}</code>.
        </p>
      </template>
      <EcField label="Events are sent to" note="The https address in the other system that receives EduCore's events" for="cs-url">
        <InputText id="cs-url" v-model="draft.url" placeholder="https://" fluid />
      </EcField>
      <EcField label="Events" for="cs-every">
        <div class="check"><Checkbox v-model="draft.every" input-id="cs-every" binary /><label for="cs-every">Every event</label></div>
        <template v-if="!draft.every">
          <div v-for="e in data?.events ?? []" :key="e.event" class="check">
            <Checkbox v-model="draft.events" :input-id="`cs-${e.event}`" :value="e.event" />
            <label :for="`cs-${e.event}`">{{ e.label }} <span class="ec-muted small">{{ e.event }}</span></label>
          </div>
        </template>
      </EcField>
      <div class="check">
        <ToggleSwitch v-model="draft.receives" input-id="cs-receives" />
        <label for="cs-receives">Sends marks to EduCore, for lecturers to check in the gradebook</label>
      </div>
      <div class="check">
        <ToggleSwitch v-model="draft.enabled" input-id="cs-on" />
        <label for="cs-on">On</label>
      </div>
      <p v-if="draft.receives && data" class="ec-muted small">
        It sends marks to <code>{{ data.receive_method }}</code>, signed in with its API key and signed with its secret.
      </p>
    </div>
    <template #footer>
      <EcButton label="Cancel" variant="ghost" @click="editing = undefined" />
      <EcButton label="Save" variant="primary" :loading="busy" :disabled="!editing && !draft.endpoint_name.trim()" @click="save" />
    </template>
  </EcModal>

  <EcModal :open="shown !== null" :title="`For ${shown?.system ?? ''}`" description="Shown once: copy it into the other system now. Making a new one stops this one working." size="md" @update:open="(v: boolean) => !v && (shown = null)">
    <div class="form">
      <EcField v-if="shown?.secret" label="Signing secret" for="cs-secret">
        <div class="copy"><InputText id="cs-secret" :model-value="shown.secret" readonly fluid /><EcButton label="Copy" variant="ghost" @click="copy(shown?.secret)" /></div>
      </EcField>
      <template v-if="shown?.api_key">
        <EcField label="API key" for="cs-key">
          <div class="copy"><InputText id="cs-key" :model-value="shown.api_key" readonly fluid /><EcButton label="Copy" variant="ghost" @click="copy(shown?.api_key)" /></div>
        </EcField>
        <EcField label="API secret" for="cs-api-secret">
          <div class="copy"><InputText id="cs-api-secret" :model-value="shown.api_secret" readonly fluid /><EcButton label="Copy" variant="ghost" @click="copy(shown?.api_secret)" /></div>
        </EcField>
      </template>
    </div>
    <template #footer>
      <EcButton label="Done" variant="primary" @click="shown = null" />
    </template>
  </EcModal>
</template>

<style scoped>
.lead {
  margin: 0 0 0.75rem;
  font-size: 0.875rem;
}
.small {
  font-size: 0.8125rem;
}
.error {
  color: var(--p-red-600, var(--ec-danger));
}
.sub {
  margin: 1rem 0 0.5rem;
  font-size: 0.875rem;
}
.actions {
  text-align: right;
  white-space: nowrap;
}
.link {
  background: none;
  border: 0;
  padding: 0;
  color: var(--ec-primary, inherit);
  font: inherit;
  cursor: pointer;
  text-decoration: underline;
}
.form {
  display: grid;
  gap: 0.75rem;
}
.check {
  display: flex;
  align-items: center;
  gap: 0.5rem;
  margin: 0.25rem 0;
}
.copy {
  display: flex;
  gap: 0.5rem;
}
</style>
