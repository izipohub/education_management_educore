<script setup lang="ts">
import InputText from "primevue/inputtext";
import Select from "primevue/select";
import Textarea from "primevue/textarea";
import { useToast } from "primevue/usetoast";
import { computed, ref, watch } from "vue";
import EcButton from "@/core/ui/EcButton.vue";
import EcField from "@/core/ui/EcField.vue";
import EcModal from "@/core/ui/EcModal.vue";
import { type CorrectableField, type Corrections, type StudentRecord, correctParticulars } from "./api";

/**
 * The Registry corrects who a student is: name, date of birth, gender, identity number. Only with the document the
 * correction rests on; the values before and after and the reason are kept, and the student is told.
 */
const props = defineProps<{ student: string; corrections: Corrections }>();
const emit = defineEmits<{ corrected: [record: StudentRecord] }>();
const open = defineModel<boolean>("open", { required: true });
const toast = useToast();
const FIELDS: { key: CorrectableField; label: string }[] = [
  { key: "first_name", label: "First name" },
  { key: "middle_name", label: "Middle name" },
  { key: "last_name", label: "Last name" },
  { key: "date_of_birth", label: "Date of birth (YYYY-MM-DD)" },
  { key: "educore_national_id", label: "National ID number" },
  { key: "educore_passport_number", label: "Passport number" },
];
const values = ref<Record<string, string>>({});
const reason = ref("");
const file = ref<File | null>(null);
const busy = ref(false);

watch(open, (v) => {
  if (!v) return;
  values.value = { ...(props.corrections.current ?? {}) };
  reason.value = "";
  file.value = null;
});
const changed = computed(() => {
  const out: Partial<Record<CorrectableField, string>> = {};
  for (const [k, v] of Object.entries(values.value)) {
    if ((props.corrections.current?.[k as CorrectableField] ?? "") !== (v ?? "").trim()) out[k as CorrectableField] = (v ?? "").trim();
  }
  return out;
});
const ready = computed(() => Object.keys(changed.value).length > 0 && reason.value.trim() && file.value);
async function save() {
  busy.value = true;
  try {
    const record = await correctParticulars(props.student, changed.value, reason.value.trim(), file.value!);
    open.value = false;
    emit("corrected", record);
    toast.add({ severity: "success", summary: "Particulars corrected", detail: "The student is told by email", life: 5000 });
  } catch (e) {
    toast.add({ severity: "error", summary: "Not corrected", detail: e instanceof Error ? e.message : String(e), life: 8000 });
  } finally {
    busy.value = false;
  }
}
</script>

<template>
  <EcModal v-model:open="open" title="Correct particulars" description="Only with the document the correction rests on" size="md">
    <div class="form">
      <div class="grid">
        <EcField v-for="f in FIELDS" :key="f.key" :label="f.label" :for="`pc-${f.key}`">
          <InputText :id="`pc-${f.key}`" v-model="values[f.key]" fluid />
        </EcField>
        <EcField label="Gender" for="pc-gender">
          <Select v-model="values.gender" input-id="pc-gender" :options="corrections.genders" placeholder="Choose" fluid />
        </EcField>
      </div>
      <EcField label="Reason" for="pc-reason" hint="For example: name changed by marriage, date of birth captured wrongly at application">
        <Textarea id="pc-reason" v-model="reason" rows="2" auto-resize fluid />
      </EcField>
      <EcField label="Supporting document" for="pc-file" hint="Birth certificate, identity document, marriage certificate or court order. PDF, JPG or PNG, up to 5 MB">
        <input id="pc-file" type="file" accept=".pdf,.jpg,.jpeg,.png" @change="(e) => (file = (e.target as HTMLInputElement).files?.[0] ?? null)" />
      </EcField>
      <p v-if="Object.keys(changed).length" class="ec-muted">Changing: {{ Object.keys(changed).map((k) => FIELDS.find((f) => f.key === k)?.label ?? "Gender").join(", ") }}</p>
    </div>
    <template #footer>
      <EcButton label="Cancel" variant="ghost" @click="open = false" />
      <EcButton label="Correct" variant="primary" :loading="busy" :disabled="!ready" @click="save" />
    </template>
  </EcModal>
</template>

<style scoped>
.form {
  display: grid;
  gap: 0.75rem;
}
.grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(12rem, 1fr));
  gap: 0.75rem;
}
</style>
