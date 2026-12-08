<script setup lang="ts">
import Message from "primevue/message";
import ToggleSwitch from "primevue/toggleswitch";
import { useToast } from "primevue/usetoast";
import { computed, onMounted, ref } from "vue";
import { formatDate } from "@/core/format";
import {
  type Settings,
  type Topic,
  getSettings,
  pushOff,
  pushOn,
  pushSupported,
  removeDevice,
  saveSettings,
  testPush,
  thisDevice,
} from "@/core/push/api";
import EcButton from "@/core/ui/EcButton.vue";
import EcPanel from "@/core/ui/EcPanel.vue";
import EcSkeleton from "@/core/ui/EcSkeleton.vue";

/**
 * What reaches the person outside the app, by topic: email, and push notices on the devices they switch on.
 * The inbox (the bell) always gets everything, and decisions about them and legal deadlines are always emailed.
 */
const toast = useToast();
const settings = ref<Settings | null>(null);
const error = ref("");
const busy = ref(false);
const here = ref<string | null>(null);
const supported = pushSupported();

const pushHere = computed(() => Boolean(here.value && settings.value?.devices.some((d) => d.endpoint_hash === here.value)));
const blocked = computed(() => supported && Notification.permission === "denied");

onMounted(async () => {
  try {
    settings.value = await getSettings();
    here.value = await thisDevice().catch(() => null);
  } catch (e) {
    error.value = e instanceof Error ? e.message : String(e);
  }
});

async function run(work: () => Promise<Settings | void>, done?: string) {
  busy.value = true;
  try {
    const next = await work();
    if (next) settings.value = next;
    here.value = await thisDevice().catch(() => null);
    if (done) toast.add({ severity: "success", summary: done, life: 3000 });
  } catch (e) {
    toast.add({ severity: "error", summary: e instanceof Error ? e.message : String(e), life: 6000 });
    settings.value = await getSettings().catch(() => settings.value);
  } finally {
    busy.value = false;
  }
}

function toggle(topic: Topic, channel: "email" | "push", on: boolean) {
  if (!settings.value) return;
  topic[channel] = on;
  run(() => saveSettings(settings.value!.topics));
}
const switchHere = (on: boolean) =>
  run(() => (on ? pushOn(settings.value!.push_key) : pushOff()), on ? "Notices on for this device" : "Notices off for this device");
async function test() {
  await run(async () => {
    await testPush();
  }, "Sent: it should arrive in a few seconds");
}
</script>

<template>
  <EcPanel title="Notifications" note="Everything also appears under the bell in EduCore">
    <Message v-if="error" severity="error" :closable="false">{{ error }}</Message>
    <EcSkeleton v-else-if="!settings" shape="lines" :rows="4" label="Loading" />
    <p v-else-if="!settings.chooses" class="ec-muted">Your notices are set by the university.</p>
    <template v-else>
      <section class="device" aria-label="This device">
        <div>
          <p class="strong">Notices on this device</p>
          <p v-if="!supported" class="ec-muted hint">
            This browser cannot show notices. On an iPhone or iPad, add EduCore to the home screen first (Share, then "Add to Home Screen") and open it from there.
          </p>
          <p v-else-if="blocked" class="ec-muted hint">Notices are blocked for EduCore in this browser's settings. Allow them there, then switch this on.</p>
          <p v-else class="ec-muted hint">A notice appears on this computer or phone even when EduCore is closed.</p>
        </div>
        <div class="device-actions">
          <EcButton v-if="pushHere" label="Send a test" variant="ghost" size="sm" :disabled="busy" @click="test" />
          <ToggleSwitch :model-value="pushHere" :disabled="!supported || blocked || busy" aria-label="Notices on this device" @update:model-value="switchHere" />
        </div>
      </section>

      <ul v-if="settings.devices.length" class="devices" aria-label="Your devices">
        <li v-for="d in settings.devices" :key="d.name">
          <span>
            {{ d.device || "A device" }}<span v-if="d.endpoint_hash === here" class="ec-muted"> (this one)</span>
            <span class="ec-muted hint"> · since {{ formatDate(d.creation) }}</span>
          </span>
          <EcButton
            v-if="d.endpoint_hash !== here"
            label="Remove"
            variant="ghost"
            size="sm"
            :disabled="busy"
            :aria-label="`Remove ${d.device || 'device'}`"
            @click="run(() => removeDevice(d.name), 'Device removed')"
          />
        </li>
      </ul>

      <table class="topics" data-no-export>
        <thead>
          <tr>
            <th scope="col">Topic</th>
            <th scope="col">Email</th>
            <th scope="col">Push</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="t in settings.topics" :key="t.key">
            <th scope="row">
              <span class="strong">{{ t.label }}</span>
              <span class="ec-muted hint">{{ t.description }}</span>
            </th>
            <td><ToggleSwitch :model-value="t.email" :disabled="busy" :aria-label="`${t.label} by email`" @update:model-value="(v: boolean) => toggle(t, 'email', v)" /></td>
            <td><ToggleSwitch :model-value="t.push" :disabled="busy" :aria-label="`${t.label} as push`" @update:model-value="(v: boolean) => toggle(t, 'push', v)" /></td>
          </tr>
        </tbody>
      </table>
      <p class="ec-muted hint">Decisions about you and legal deadlines are always emailed, whatever you choose here: offers, results, leave decisions, disciplinary matters, leave about to lapse and payslips.</p>
      <p v-if="!settings.devices.length" class="ec-muted hint">Push notices go only to devices where you switch them on.</p>
    </template>
  </EcPanel>
</template>

<style scoped>
.device {
  display: flex;
  gap: 1rem;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 0.75rem;
}

.device p {
  margin: 0;
}

.device-actions {
  display: flex;
  gap: 0.5rem;
  align-items: center;
  flex: none;
}

.strong {
  font-weight: 600;
}

.hint {
  font-size: 0.8125rem;
}

.devices {
  list-style: none;
  margin: 0 0 1rem;
  padding: 0;
  display: grid;
  gap: 0.25rem;
}

.devices li {
  display: flex;
  justify-content: space-between;
  align-items: center;
  font-size: 0.875rem;
}

.topics {
  width: 100%;
  border-collapse: collapse;
}

.topics th,
.topics td {
  padding: 0.5rem 0.25rem;
  border-bottom: 1px solid var(--ec-border);
  text-align: center;
}

.topics th[scope="row"],
.topics thead th:first-child {
  text-align: left;
  font-weight: normal;
}

.topics th[scope="row"] span {
  display: block;
}

.topics thead th {
  color: var(--ec-muted);
  font-size: 0.8125rem;
  font-weight: normal;
}

.topics td {
  width: 4.5rem;
}
</style>
