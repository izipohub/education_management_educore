<script setup lang="ts">
import Message from "primevue/message";
import Textarea from "primevue/textarea";
import { useToast } from "primevue/usetoast";
import { onMounted, ref } from "vue";
import { formatDate } from "@/core/format";
import EcButton from "@/core/ui/EcButton.vue";
import EcField from "@/core/ui/EcField.vue";
import EcModal from "@/core/ui/EcModal.vue";
import EcPanel from "@/core/ui/EcPanel.vue";
import { type IssuedDocument, type IssuedDocuments, listIssued, revokeDocument } from "./issuedDocuments";

/**
 * Every proof of registration, academic record and certificate printed for the student. Each one's QR code confirms
 * that document; the Registrar revokes one issued in error or obtained dishonestly, and its code then shows it is not
 * valid.
 */
const props = defineProps<{ student: string }>();
const toast = useToast();
const page = ref<IssuedDocuments | null>(null);
const loadError = ref("");

async function load() {
  loadError.value = "";
  try {
    page.value = await listIssued(props.student);
  } catch (e) {
    loadError.value = e instanceof Error ? e.message : String(e);
  }
}
onMounted(load);

const revoking = ref<IssuedDocument | null>(null);
const reason = ref("");
const busy = ref(false);
function startRevoke(doc: IssuedDocument) {
  revoking.value = doc;
  reason.value = "";
}
async function confirmRevoke() {
  if (!revoking.value) return;
  busy.value = true;
  try {
    page.value = await revokeDocument(revoking.value.name, reason.value.trim());
    toast.add({ severity: "success", summary: `${revoking.value.document_type} revoked`, life: 4000 });
    revoking.value = null;
  } catch (e) {
    toast.add({ severity: "error", summary: "Not revoked", detail: e instanceof Error ? e.message : String(e), life: 6000 });
  } finally {
    busy.value = false;
  }
}
</script>

<template>
  <EcPanel title="Documents issued" note="Each code confirms that document only" flush>
    <Message v-if="loadError" severity="error" :closable="false">{{ loadError }}</Message>
    <table v-else-if="page?.documents.length" class="ec-table">
      <thead>
        <tr><th>Document</th><th>Issued</th><th>Status</th><th aria-hidden="true"></th></tr>
      </thead>
      <tbody>
        <tr v-for="d in page.documents" :key="d.name">
          <td>
            {{ d.document_type }}
            <div class="ec-muted">{{ d.name }}<template v-if="d.reference"> · {{ d.reference }}</template></div>
          </td>
          <td>{{ formatDate(d.issued_on) }}</td>
          <td>
            <span v-if="d.status === 'Valid'">Valid</span>
            <span v-else class="gone">{{ d.status }}<template v-if="d.revoked_on"> {{ formatDate(d.revoked_on) }}</template></span>
            <div v-if="d.revoked_reason" class="ec-muted">{{ d.revoked_reason }}</div>
          </td>
          <td class="num">
            <EcButton v-if="page.can_revoke && d.status === 'Valid'" label="Revoke" variant="ghost" size="sm" @click="startRevoke(d)" />
          </td>
        </tr>
      </tbody>
    </table>
    <p v-else class="none ec-muted">No documents issued yet</p>
  </EcPanel>

  <EcModal :open="revoking !== null" :title="`Revoke ${revoking?.document_type.toLowerCase() ?? 'document'}`" description="Anyone who scans its code will see that it is not valid" size="sm" @update:open="(v) => !v && (revoking = null)">
    <EcField label="Why it is revoked" for="revoke-reason" hint="Kept on the register; not shown to whoever scans the code">
      <Textarea id="revoke-reason" v-model="reason" rows="2" auto-resize fluid />
    </EcField>
    <template #footer>
      <EcButton label="Cancel" variant="ghost" @click="revoking = null" />
      <EcButton label="Revoke" variant="danger" :loading="busy" :disabled="!reason.trim()" @click="confirmRevoke" />
    </template>
  </EcModal>
</template>

<style scoped>
.none {
  padding: 1rem;
}
.gone {
  color: var(--ec-danger);
}
</style>
