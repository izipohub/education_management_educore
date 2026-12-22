<script setup lang="ts">
import { useToast } from "primevue/usetoast";
import { computed, onMounted, ref } from "vue";
import { useSession } from "@/core/auth/session";
import { formatDate } from "@/core/format";
import EcButton from "@/core/ui/EcButton.vue";
import EcModal from "@/core/ui/EcModal.vue";
import { type ToAccept, acceptPolicy, documentUrl, policiesToAccept } from "./policies";

/** After sign-in: the policies this person is asked to accept (a code of conduct, ICT acceptable use, student
 * rules), one version at a time. Later puts it off until the next sign-in. */
const session = useSession();
const toast = useToast();
const rows = ref<ToAccept[]>([]);
const later = ref(false);
const busy = ref(false);
const first = computed(() => rows.value[0] ?? null);
const open = computed(() => Boolean(first.value) && !later.value && !session.me?.viewing_by);

onMounted(async () => {
  if (session.me?.viewing_by) return;
  rows.value = (await policiesToAccept().catch(() => ({ rows: [] }))).rows;
});

async function accept() {
  if (!first.value) return;
  busy.value = true;
  try {
    rows.value = (await acceptPolicy(first.value.policy)).rows;
  } catch (e) {
    toast.add({ severity: "error", summary: "Not recorded", detail: e instanceof Error ? e.message : String(e), life: 8000 });
  } finally {
    busy.value = false;
  }
}
</script>

<template>
  <EcModal :open="open" :title="first ? `Please read: ${first.title}` : ''" :description="first ? `Version ${first.version}, in force from ${formatDate(first.effective_from)}` : ''" :closable="false">
    <p v-if="first">The university asks you to read this policy and accept it.<template v-if="rows.length > 1"> {{ rows.length - 1 }} more after this one.</template></p>
    <p v-if="first?.has_document"><a :href="documentUrl(first.policy)" target="_blank" rel="noopener">Open the policy</a></p>
    <template #footer>
      <EcButton label="Later" variant="ghost" :disabled="busy" @click="later = true" />
      <EcButton label="I have read it and accept it" variant="primary" :loading="busy" @click="accept" />
    </template>
  </EcModal>
</template>
