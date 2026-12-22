<script setup lang="ts">
import Message from "primevue/message";
import Select from "primevue/select";
import { computed, onMounted, ref, watch } from "vue";
import { useRoute, useRouter } from "vue-router";
import { formatDate, moneySymbol } from "@/core/format";
import EcPanel from "@/core/ui/EcPanel.vue";
import EcSkeleton from "@/core/ui/EcSkeleton.vue";
import EcTabs from "@/core/ui/EcTabs.vue";
import PageHeader from "@/core/ui/PageHeader.vue";
import { type Dashboard, type Measure, type Section, SECTION_LABELS, changeText, figure, getDashboard, getOverview } from "./api";

/**
 * Management: enrolment and admissions, results, fees and staff, each campus side by side with the total, against
 * the same date last year. Each leader sees the dashboards of their office, for their campuses and faculty.
 */
const route = useRoute();
const router = useRouter();
const sections = ref<Section[] | null>(null);
const section = ref<Section>((route.query.view as Section) || "enrolment");
const year = ref<string | number | null>(null);
const data = ref<Dashboard | null>(null);
const error = ref("");
const loading = ref(false);

async function load() {
  loading.value = true;
  try {
    data.value = await getDashboard(section.value, year.value);
    year.value = data.value.year;
    error.value = "";
  } catch (e) {
    error.value = e instanceof Error ? e.message : String(e);
  } finally {
    loading.value = false;
  }
}
onMounted(async () => {
  try {
    sections.value = (await getOverview()).sections;
    if (!sections.value.includes(section.value)) section.value = sections.value[0]!;
    await load();
  } catch (e) {
    error.value = e instanceof Error ? e.message : String(e);
  }
});
watch(section, (s) => {
  year.value = null;
  data.value = null;
  void router.replace({ query: { ...route.query, view: s } });
  void load();
});
function chooseYear(y: string | number) {
  year.value = y;
  void load();
}

const tabs = computed(() => (sections.value ?? []).map((s) => ({ value: s, label: SECTION_LABELS[s] })));
const several = computed(() => (data.value?.campuses.length ?? 0) > 1);
const short = (campus: string) => campus.replace(/ Campus$/, "");
const heading = computed(() => {
  const d = data.value;
  if (!d) return "";
  return d.section === "enrolment" ? `${d.year} intake` : yearLabel(d.year);
});
/** a year as the university writes it: its financial year label where the server gives one */
function yearLabel(y: string | number): string {
  return data.value?.year_labels?.[String(y)] ?? String(y);
}
const yearOptions = computed(() => (data.value?.years ?? []).map((y) => ({ label: yearLabel(y), value: y })));
const when = computed(() => {
  const d = data.value;
  if (!d) return "";
  if (!d.as_of) return `The ${d.year} academic year against ${Number(d.year) - 1}`;
  return `To ${formatDate(d.as_of)}, against the same date last year (${formatDate(d.last_as_of)})`;
});
/** a campus's last-year figure, on hover */
function lastTip(m: Measure, campus: string): string | undefined {
  const v = m.last_values?.[campus];
  return v === null || v === undefined ? undefined : `Last year ${figure(v, m.kind)}`;
}
/** the export value: the figure as a plain number Excel can add up */
const raw = (v: number | null | undefined, kind: string) =>
  v === null || v === undefined ? "" : kind === "percent" ? `${v}%` : kind === "money" ? `${moneySymbol()} ${v}` : String(v);
</script>

<template>
  <section class="page">
    <PageHeader title="Management" subtitle="The campuses side by side, against the same date last year">
      <template v-if="data && data.years.length > 1" #actions>
        <Select
          :model-value="data.year"
          :options="yearOptions"
          option-label="label"
          option-value="value"
          aria-label="Year"
          @update:model-value="chooseYear"
        />
      </template>
    </PageHeader>
    <Message v-if="error" severity="error" :closable="false">{{ error }}</Message>
    <template v-else-if="sections">
      <EcTabs v-if="tabs.length > 1" v-model="section" :tabs="tabs" label="Dashboards" />
      <div v-if="!data" class="ec-card"><EcSkeleton shape="lines" :rows="8" label="Loading" /></div>
      <template v-else>
        <EcPanel :title="`${SECTION_LABELS[data.section]}, ${heading}`" :note="when" flush>
          <div class="scroll" :aria-busy="loading">
            <table class="ec-table figures">
              <thead>
                <tr>
                  <th scope="col">Measure</th>
                  <th v-for="c in data.campuses" :key="c" scope="col" class="num">{{ several ? short(c) : c }}</th>
                  <th v-if="several" scope="col" class="num">Total</th>
                  <th scope="col" class="num">Last year</th>
                  <th scope="col" class="num">Change</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="m in data.measures" :key="m.label">
                  <th scope="row" :data-export="m.label">{{ m.label }}<span v-if="m.note" class="sub">{{ m.note }}</span></th>
                  <td v-for="c in data.campuses" :key="c" class="num" :title="lastTip(m, c)" :data-export="raw(m.values[c], m.kind)">{{ figure(m.values[c], m.kind) }}</td>
                  <td v-if="several" class="num total" :data-export="raw(m.total, m.kind)">{{ figure(m.total, m.kind) }}</td>
                  <td class="num ec-muted" :data-export="raw(m.last, m.kind)">{{ figure(m.last, m.kind) }}</td>
                  <td class="num" :data-export="m.change === null ? '' : String(m.change)">{{ changeText(m) }}</td>
                </tr>
              </tbody>
            </table>
          </div>
        </EcPanel>

        <EcPanel v-for="t in data.tables" :key="t.title" :title="t.title" flush>
          <p v-if="!t.rows.length" class="empty ec-muted">No records yet.</p>
          <div v-else class="scroll">
            <table class="ec-table">
              <thead>
                <tr>
                  <th v-for="col in t.columns" :key="col.key" scope="col" :class="{ num: col.kind }">{{ col.label }}</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="(r, i) in t.rows" :key="i">
                  <td v-for="col in t.columns" :key="col.key" :class="{ num: col.kind }" :data-export="col.kind ? raw(r[col.key] as number | null, col.kind) : undefined">
                    {{ col.kind ? figure(r[col.key] as number | null, col.kind) : r[col.key] }}
                  </td>
                </tr>
              </tbody>
            </table>
          </div>
        </EcPanel>
      </template>
    </template>
    <div v-else class="ec-card"><EcSkeleton shape="lines" :rows="8" label="Loading" /></div>
  </section>
</template>

<style scoped>
.page {
  display: grid;
  gap: 1rem;
}

.scroll {
  overflow-x: auto;
}

.figures th[scope="row"] {
  font-weight: 500;
  text-align: left;
}

.sub {
  display: block;
  color: var(--ec-muted);
  font-size: 0.75rem;
  font-weight: 400;
}

.num {
  text-align: right;
  white-space: nowrap;
  font-variant-numeric: tabular-nums;
}

.total {
  font-weight: 600;
}

.empty {
  margin: 0;
  padding: 1rem;
  font-size: 0.875rem;
}
</style>
