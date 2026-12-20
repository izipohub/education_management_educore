<script setup lang="ts">
import LoadError from "@/core/ui/LoadError.vue";
import InputText from "primevue/inputtext";
import Select from "primevue/select";
import Textarea from "primevue/textarea";
import { useToast } from "primevue/usetoast";
import { onMounted, ref } from "vue";
import EcButton from "@/core/ui/EcButton.vue";
import EcField from "@/core/ui/EcField.vue";
import EcPanel from "@/core/ui/EcPanel.vue";
import { type MyDetails, getMyDetails, updateMyDetails } from "./api";

/** A student keeps their contact details and next of kin up to date; their name, ID and date of birth are the Registry's */
const toast = useToast();
const data = ref<MyDetails | null>(null);
const form = ref<Record<string, string>>({});
const editing = ref(false);
const saving = ref(false);

const failed = ref(false);
async function load() {
  failed.value = false;
  data.value = await getMyDetails().catch(() => {
    failed.value = true;
    return null;
  });
}
onMounted(load);

function edit() {
  form.value = { ...(data.value?.values ?? {}) };
  editing.value = true;
}
async function save() {
  saving.value = true;
  try {
    data.value = await updateMyDetails(form.value);
    editing.value = false;
    const changed = data.value.changed ?? [];
    toast.add({ severity: "success", summary: changed.length ? "Contact details updated" : "No changes made", detail: changed.join(", ") || undefined, life: 3000 });
  } catch (e) {
    toast.add({ severity: "error", summary: "Not saved", detail: e instanceof Error ? e.message : String(e), life: 8000 });
  } finally {
    saving.value = false;
  }
}
const v = (k: string) => data.value?.values[k] || "Not recorded";
</script>

<template>
  <LoadError v-if="failed" what="your contact details" @retry="load" />
  <EcPanel v-if="data" title="Contact details" note="Changes take effect immediately">
    <template v-if="!editing">
      <dl class="ec-facts">
        <div><dt>Mobile number</dt><dd>{{ v("student_mobile_number") }}</dd></div>
        <div><dt>Alternative number</dt><dd>{{ v("educore_alternative_phone") }}</dd></div>
        <div><dt>Residential address</dt><dd>{{ [data.values.address_line_1, data.values.address_line_2, data.values.city].filter(Boolean).join(", ") || "Not recorded" }}</dd></div>
        <div><dt>Postal address</dt><dd>{{ v("educore_postal_address") }}</dd></div>
        <div><dt>Next of kin</dt><dd>{{ v("educore_kin_name") }}<template v-if="data.values.educore_kin_relationship"> ({{ data.values.educore_kin_relationship }})</template></dd></div>
        <div><dt>Next of kin's phone</dt><dd>{{ v("educore_kin_phone") }}</dd></div>
      </dl>
      <p class="ec-muted note">To correct your name, ID number or date of birth, make an enquiry to the Registry with a certified copy of your document.</p>
    </template>
    <div v-else class="form">
      <EcField label="Mobile number" for="d-mobile"><InputText id="d-mobile" v-model="form.student_mobile_number" fluid /></EcField>
      <EcField label="Alternative number" for="d-alt"><InputText id="d-alt" v-model="form.educore_alternative_phone" fluid /></EcField>
      <EcField label="Residential address" for="d-addr1"><InputText id="d-addr1" v-model="form.address_line_1" fluid /></EcField>
      <EcField label="Residential address (line 2)" for="d-addr2"><InputText id="d-addr2" v-model="form.address_line_2" fluid /></EcField>
      <EcField label="Town or city" for="d-city"><InputText id="d-city" v-model="form.city" fluid /></EcField>
      <EcField label="Postal address" for="d-postal"><Textarea id="d-postal" v-model="form.educore_postal_address" rows="2" auto-resize fluid /></EcField>
      <EcField label="Next of kin" for="d-kin"><InputText id="d-kin" v-model="form.educore_kin_name" fluid /></EcField>
      <EcField label="Relationship" for="d-rel"><Select v-model="form.educore_kin_relationship" input-id="d-rel" :options="data.relationships" fluid /></EcField>
      <EcField label="Next of kin's phone" for="d-kphone"><InputText id="d-kphone" v-model="form.educore_kin_phone" fluid /></EcField>
      <EcField label="Next of kin's email" for="d-kemail"><InputText id="d-kemail" v-model="form.educore_kin_email" fluid /></EcField>
      <EcField label="Next of kin's address" for="d-kaddr"><Textarea id="d-kaddr" v-model="form.educore_kin_address" rows="2" auto-resize fluid /></EcField>
    </div>
    <template #footer>
      <EcButton v-if="!editing" label="Update contact details" variant="ghost" size="sm" @click="edit" />
      <template v-else>
        <EcButton label="Cancel" variant="ghost" size="sm" @click="editing = false" />
        <EcButton label="Save" size="sm" :loading="saving" @click="save" />
      </template>
    </template>
  </EcPanel>
</template>

<style scoped>
.form {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(15rem, 1fr));
  gap: 0.75rem 1rem;
}
.note {
  margin: 0.75rem 0 0;
  font-size: 0.8125rem;
}
</style>
