<script setup lang="ts">
import AutoComplete from "primevue/autocomplete";
import Message from "primevue/message";
import Textarea from "primevue/textarea";
import { computed, ref } from "vue";
import EcButton from "@/core/ui/EcButton.vue";
import EcField from "@/core/ui/EcField.vue";
import PageHeader from "@/core/ui/PageHeader.vue";
import { type Viewable, findPeople, startViewAs } from "./api";

/** View as, for ICT: open EduCore as the person who reported a problem. Read-only; the person is told why. */
const person = ref<Viewable | null>(null);
const found = ref<Viewable[]>([]);
const reason = ref("");
const busy = ref(false);
const error = ref("");

async function search(event: { query: string }) {
  try {
    found.value = await findPeople(event.query);
  } catch (e) {
    error.value = e instanceof Error ? e.message : String(e);
  }
}
const label = (p: Viewable) => `${p.full_name}${p.positions.length ? ` · ${p.positions.join(", ")}` : ""}`;
const ready = computed(() => Boolean(person.value?.user) && reason.value.trim().length >= 10);

async function start() {
  if (!person.value) return;
  busy.value = true;
  error.value = "";
  try {
    await startViewAs(person.value.user, reason.value.trim());
    // a new session: load the app afresh, as them
    window.location.assign("/");
  } catch (e) {
    error.value = e instanceof Error ? e.message : String(e);
    busy.value = false;
  }
}
</script>

<template>
  <div class="page">
    <PageHeader title="View as user" subtitle="See EduCore as the person who asked for help" />
    <section class="card">
      <p class="lead">
        You will see exactly what they see, and nothing can be changed. They are told that you viewed as them, and why.
        Sign out to end it.
      </p>
      <EcField label="Person" for="view-as-person">
        <AutoComplete
          v-model="person"
          input-id="view-as-person"
          :suggestions="found"
          :option-label="label"
          placeholder="Name or login"
          force-selection
          fluid
          @complete="search"
        />
      </EcField>
      <EcField label="Reason" for="view-as-reason" hint="They read this: e.g. the fee statement they reported looks wrong">
        <Textarea id="view-as-reason" v-model="reason" rows="3" auto-resize fluid />
      </EcField>
      <Message v-if="error" severity="error" :closable="false">{{ error }}</Message>
      <div class="actions">
        <EcButton label="View as them" variant="primary" :disabled="!ready" :loading="busy" @click="start" />
      </div>
    </section>
  </div>
</template>

<style scoped>
.page {
  display: grid;
  gap: 1rem;
  max-width: 40rem;
}
.card {
  display: grid;
  gap: 1rem;
}
.lead {
  margin: 0;
  font-size: 0.875rem;
  color: var(--ec-muted);
}
.actions {
  display: flex;
  justify-content: flex-end;
}
</style>
