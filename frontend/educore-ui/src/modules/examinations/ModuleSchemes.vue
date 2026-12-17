<script setup lang="ts">
import InputNumber from "primevue/inputnumber";
import Select from "primevue/select";
import { useToast } from "primevue/usetoast";
import { computed, onMounted, ref } from "vue";
import EcButton from "@/core/ui/EcButton.vue";
import EcField from "@/core/ui/EcField.vue";
import EcModal from "@/core/ui/EcModal.vue";
import EcPanel from "@/core/ui/EcPanel.vue";
import { type CourseScheme, type Rules, courseSchemes, saveCourseScheme } from "./api";

/**
 * The modules that differ from the university's rules: their own CA weight (100 for a CA-only module, 0 for an
 * examination-only one), CA for examination admission and examination sub-minimum. Set by the faculty's dean or the
 * Registrar; a class takes it while its marks are with the lecturer, and keeps it after.
 */
const props = defineProps<{ rules: Pick<Rules, "ca_weight" | "exam_admission_ca" | "exam_subminimum"> }>();
const toast = useToast();
const courses = ref<CourseScheme[]>([]);
const canEdit = ref(false);
const loaded = ref(false);
const busy = ref(false);

onMounted(async () => {
  try {
    const r = await courseSchemes();
    courses.value = r.courses;
    canEdit.value = r.can_edit;
  } finally {
    loaded.value = true;
  }
});

const own = computed(() => courses.value.filter((c) => c.own));
const scheme = (c: CourseScheme) => {
  const w = Number(c.ca_weight ?? 0);
  if (w >= 100) return "CA only";
  const parts = [w <= 0 ? "Examination only" : `CA ${w}%`];
  if (w > 0) parts.push(`admission ${c.exam_admission_ca ?? 0}`);
  if (c.exam_subminimum) parts.push(`sub-minimum ${c.exam_subminimum}`);
  return parts.join(" · ");
};

const editing = ref(false);
const form = ref({ course: null as string | null, ca_weight: 0, exam_admission_ca: 0, exam_subminimum: 0 });
const options = computed(() => courses.value.map((c) => ({ value: c.course, label: `${c.code ?? c.course} ${c.course_name}` })));
function openEdit(c?: CourseScheme) {
  form.value = c
    ? { course: c.course, ca_weight: c.ca_weight ?? props.rules.ca_weight, exam_admission_ca: c.exam_admission_ca ?? props.rules.exam_admission_ca, exam_subminimum: c.exam_subminimum ?? props.rules.exam_subminimum }
    : { course: null, ca_weight: props.rules.ca_weight, exam_admission_ca: props.rules.exam_admission_ca, exam_subminimum: props.rules.exam_subminimum };
  editing.value = true;
}
async function save(course: string, keep: boolean) {
  busy.value = true;
  try {
    const f = form.value;
    const r = await saveCourseScheme(course, keep, keep ? { ca_weight: f.ca_weight, exam_admission_ca: f.exam_admission_ca, exam_subminimum: f.exam_subminimum } : {});
    courses.value = r.courses;
    editing.value = false;
    toast.add({ severity: "success", summary: keep ? "Module scheme saved" : "The module follows the university's rules again", life: 2500 });
  } catch (e) {
    toast.add({ severity: "error", summary: "Not saved", detail: e instanceof Error ? e.message : String(e), life: 8000 });
  } finally {
    busy.value = false;
  }
}
</script>

<template>
  <EcPanel v-if="loaded && (own.length || canEdit)" title="Modules with their own scheme" :note="canEdit ? undefined : 'The rest follow the rules above'" flush>
    <template v-if="canEdit" #note>
      <EcButton label="Add a module" size="sm" @click="openEdit()" />
    </template>
    <table v-if="own.length" class="ec-table">
      <tbody>
        <tr v-for="c in own" :key="c.course">
          <td>{{ c.code ?? c.course }}<div class="ec-muted">{{ c.course_name }}</div></td>
          <td>{{ scheme(c) }}</td>
          <td v-if="canEdit" class="acts">
            <button type="button" class="act" @click="openEdit(c)">Change</button>
            <button type="button" class="act" :disabled="busy" @click="save(c.course, false)">Use the university's</button>
          </td>
        </tr>
      </tbody>
    </table>
    <p v-else class="none ec-muted">Every module follows the university's rules</p>
  </EcPanel>

  <EcModal :open="editing" title="A module's own scheme" description="Classes whose marks are still with the lecturer take it now" @update:open="(v: boolean) => (editing = v)">
    <div class="form">
      <EcField label="Module" for="ms-course">
        <Select v-model="form.course" input-id="ms-course" :options="options" option-label="label" option-value="value" filter fluid />
      </EcField>
      <EcField label="Continuous assessment weight" for="ms-caw" hint="100: CA only, no examination. 0: examination only">
        <InputNumber v-model="form.ca_weight" input-id="ms-caw" :min="0" :max="100" suffix=" %" fluid />
      </EcField>
      <EcField label="CA for examination admission" for="ms-adm">
        <InputNumber v-model="form.exam_admission_ca" input-id="ms-adm" :min="0" :max="100" :disabled="form.ca_weight <= 0 || form.ca_weight >= 100" fluid />
      </EcField>
      <EcField label="Examination sub-minimum" for="ms-sub" hint="The examination mark needed to pass, whatever the CA. 0: none">
        <InputNumber v-model="form.exam_subminimum" input-id="ms-sub" :min="0" :max="100" :disabled="form.ca_weight >= 100" fluid />
      </EcField>
    </div>
    <template #footer>
      <EcButton label="Cancel" variant="ghost" @click="editing = false" />
      <EcButton label="Save" variant="primary" :loading="busy" :disabled="!form.course" @click="form.course && save(form.course, true)" />
    </template>
  </EcModal>
</template>

<style scoped>
.form {
  display: grid;
  gap: 0.85rem;
}

.acts {
  text-align: right;
  white-space: nowrap;
}

.act {
  margin-left: 0.75rem;
  padding: 0;
  border: 0;
  background: none;
  color: var(--ec-accent);
  font: inherit;
  font-size: 0.8125rem;
  font-weight: 600;
  cursor: pointer;
}

.none {
  margin: 0;
  padding: 1rem 1.25rem;
}
</style>
