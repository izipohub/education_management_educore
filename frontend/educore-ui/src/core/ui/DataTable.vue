<script setup lang="ts" generic="T extends Record<string, unknown>">
import { Bookmark, Columns3, LayoutGrid, List } from "@lucide/vue";
import { computed, ref, watch } from "vue";
import type { RouteLocationRaw } from "vue-router";
import { useRoute, useRouter } from "vue-router";
import { type SavedView, isCurrent, readHidden, readViews, removeView, saveView, toCsv, writeHidden } from "./tableViews";
import EcSkeleton from "./EcSkeleton.vue";
import EmptyState from "./EmptyState.vue";

/**
 * A list of records, as a table or as a grid of cards (the viewer's choice, remembered per list on this
 * browser), with the toolbar (search, filters) above. A row or card opens its record page (`to`); the first
 * column holds the link, so the list works from the keyboard too. Cells are plain values unless a `cell-<key>`
 * slot shapes them; a card shows the same cells, the first as its title.
 *
 * The viewer can hide columns (the first always stays) and save the list's filters as named views; both are kept on
 * this browser (./tableViews). With `selectable`, rows can be ticked: the selection can be exported as CSV, and a
 * `bulk` slot offers the list's own actions on it.
 */
export interface Column {
  key: string;
  label: string;
  align?: "left" | "right";
  /** hidden on narrow screens */
  wide?: boolean;
  width?: string;
}

const props = withDefaults(
  defineProps<{
    columns: Column[];
    rows: T[];
    rowKey: keyof T & string;
    /** where a row leads; null: the row has no page (yet) */
    to?: (row: T) => RouteLocationRaw | null;
    loading?: boolean;
    emptyTitle?: string;
    emptyHint?: string;
    /** what the table lists, for screen readers and the count below ("applications") */
    noun: string;
    /** rows can be ticked, for export and the `bulk` slot's actions */
    selectable?: boolean;
  }>(),
  { to: undefined, loading: false, emptyTitle: "No records", emptyHint: undefined, selectable: false },
);
/** the keys of the ticked rows */
const selected = defineModel<string[]>("selected", { default: () => [] });

type View = "list" | "grid";
const viewKey = () => `ec-view:${props.noun}`;
function readView(): View {
  try {
    return localStorage.getItem(viewKey()) === "grid" ? "grid" : "list";
  } catch {
    return "list";
  }
}
const view = ref<View>(readView());
watch(view, (value) => {
  try {
    localStorage.setItem(viewKey(), value);
  } catch {
    // private browsing: the choice lasts for this visit
  }
});

const router = useRouter();
const route = useRoute();

// --- columns the viewer hid (the first always stays) ---
const hidden = ref<string[]>(readHidden(props.noun));
watch(hidden, (keys) => writeHidden(props.noun, keys), { deep: true });
const shown = computed(() => props.columns.filter((c, i) => i === 0 || !hidden.value.includes(c.key)));
function toggleColumn(key: string) {
  hidden.value = hidden.value.includes(key) ? hidden.value.filter((k) => k !== key) : [...hidden.value, key];
}

// --- saved views: the list's filters, as they stand in the address ---
const views = ref<SavedView[]>(readViews(props.noun, route.path));
const viewName = ref("");
function keepView() {
  if (!viewName.value.trim()) return;
  views.value = saveView(props.noun, route.path, viewName.value, route.query);
  viewName.value = "";
}
function openView(v: SavedView) {
  void router.replace({ query: v.query });
}
function dropView(v: SavedView) {
  views.value = removeView(props.noun, route.path, v.name);
}

// --- ticked rows ---
const key = (row: T) => String(row[props.rowKey]);
const tickedRows = computed(() => props.rows.filter((r) => selected.value.includes(key(r))));
const allTicked = computed(() => props.rows.length > 0 && props.rows.every((r) => selected.value.includes(key(r))));
function tick(row: T, on: boolean) {
  const k = key(row);
  selected.value = on ? [...new Set([...selected.value, k])] : selected.value.filter((s) => s !== k);
}
function tickAll(on: boolean) {
  selected.value = on ? props.rows.map(key) : [];
}
// rows that left the list (a new filter) leave the selection
watch(
  () => props.rows,
  (rows) => {
    const keys = new Set(rows.map(key));
    if (selected.value.some((s) => !keys.has(s))) selected.value = selected.value.filter((s) => keys.has(s));
  },
);
function exportTicked() {
  const blob = new Blob([toCsv(tickedRows.value, shown.value)], { type: "text/csv;charset=utf-8" });
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob);
  a.download = `${props.noun} (${tickedRows.value.length}).csv`;
  a.click();
  URL.revokeObjectURL(a.href);
}

function open(row: T, event: MouseEvent) {
  // a click on the link itself (or with a modifier, for a new tab) is left to the link
  if (!props.to || (event.target as HTMLElement).closest("a, button, input") || event.metaKey || event.ctrlKey) return;
  const target = props.to(row);
  if (target) void router.push(target);
}
</script>

<template>
  <section class="data-table ec-card" :aria-label="noun">
    <div class="toolbar">
      <slot name="toolbar" />
      <details class="menu">
        <summary :title="'Saved views'" aria-label="Saved views"><Bookmark :size="16" aria-hidden="true" /><span>Views</span></summary>
        <div class="pop">
          <p v-if="!views.length" class="ec-muted hint">Save the filters you use often.</p>
          <ul v-else class="saved">
            <li v-for="v in views" :key="v.name">
              <button type="button" class="name" :aria-current="isCurrent(v, route.query) ? 'true' : undefined" @click="openView(v)">{{ v.name }}</button>
              <button type="button" class="drop" :aria-label="`Remove the view ${v.name}`" @click="dropView(v)">×</button>
            </li>
          </ul>
          <form class="save" @submit.prevent="keepView">
            <input v-model="viewName" type="text" maxlength="60" placeholder="Name these filters" aria-label="Name for the view" />
            <button type="submit" :disabled="!viewName.trim()">Save</button>
          </form>
        </div>
      </details>
      <details v-if="columns.length > 1" class="menu">
        <summary title="Columns" aria-label="Columns"><Columns3 :size="16" aria-hidden="true" /><span>Columns</span></summary>
        <div class="pop">
          <label v-for="c in columns.slice(1)" :key="c.key" class="col">
            <input type="checkbox" :checked="!hidden.includes(c.key)" @change="toggleColumn(c.key)" />
            {{ c.label }}
          </label>
        </div>
      </details>
      <div class="views" role="group" aria-label="Show as">
        <button type="button" :aria-pressed="view === 'list'" title="List" aria-label="List" @click="view = 'list'">
          <List :size="16" aria-hidden="true" />
        </button>
        <button type="button" :aria-pressed="view === 'grid'" title="Grid" aria-label="Grid" @click="view = 'grid'">
          <LayoutGrid :size="16" aria-hidden="true" />
        </button>
      </div>
    </div>

    <EcSkeleton v-if="loading && !rows.length" shape="list" :rows="6" :label="`Loading ${noun}`" class="loading" />
    <EmptyState v-else-if="!rows.length" :title="emptyTitle" :hint="emptyHint" />
    <template v-else>
      <ul v-if="view === 'grid'" class="grid" :aria-busy="loading">
        <li v-for="row in rows" :key="String(row[rowKey])" class="tile" :class="{ link: to }" @click="open(row, $event)">
          <input v-if="selectable" type="checkbox" class="tick" :checked="selected.includes(key(row))" :aria-label="`Select ${String(row[shown[0]!.key] ?? '')}`" @change="tick(row, ($event.target as HTMLInputElement).checked)" />
          <template v-for="(c, i) in shown" :key="c.key">
            <div v-if="i === 0" class="tile-title">
              <RouterLink v-if="to && to(row)" :to="to(row)!" class="primary">
                <slot :name="`cell-${c.key}`" :row="row">{{ row[c.key] }}</slot>
              </RouterLink>
              <slot v-else :name="`cell-${c.key}`" :row="row">{{ row[c.key] }}</slot>
            </div>
          </template>
          <dl class="tile-facts">
            <div v-for="c in shown.slice(1)" :key="c.key">
              <dt>{{ c.label }}</dt>
              <dd><slot :name="`cell-${c.key}`" :row="row">{{ row[c.key] ?? "" }}</slot></dd>
            </div>
          </dl>
        </li>
      </ul>
      <!-- shown as cards, the table stays (hidden) for Export to Excel -->
      <div class="scroll" :hidden="view === 'grid'" data-export-hidden>
        <table :aria-busy="loading">
          <thead>
            <tr>
              <th v-if="selectable" scope="col" class="tick-col">
                <input type="checkbox" :checked="allTicked" :indeterminate="selected.length > 0 && !allTicked" aria-label="Select all" @change="tickAll(($event.target as HTMLInputElement).checked)" />
              </th>
              <th v-for="c in shown" :key="c.key" scope="col" :class="[c.align, { wide: c.wide }]" :style="c.width ? { width: c.width } : undefined">
                {{ c.label }}
              </th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="row in rows" :key="String(row[rowKey])" :class="{ link: to, ticked: selected.includes(key(row)) }" @click="open(row, $event)">
              <td v-if="selectable" class="tick-col">
                <input type="checkbox" :checked="selected.includes(key(row))" :aria-label="`Select ${String(row[shown[0]!.key] ?? '')}`" @change="tick(row, ($event.target as HTMLInputElement).checked)" />
              </td>
              <td v-for="(c, i) in shown" :key="c.key" :class="[c.align, { wide: c.wide }]">
                <RouterLink v-if="i === 0 && to && to(row)" :to="to(row)!" class="primary">
                  <slot :name="`cell-${c.key}`" :row="row">{{ row[c.key] }}</slot>
                </RouterLink>
                <slot v-else :name="`cell-${c.key}`" :row="row">{{ row[c.key] ?? "" }}</slot>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
    </template>

    <footer v-if="rows.length" class="foot ec-muted">
      <span>{{ rows.length }} {{ rows.length === 1 ? noun.replace(/s$/, "") : noun }}</span>
      <span v-if="selected.length" class="bulk">
        <strong>{{ selected.length }} selected</strong>
        <slot name="bulk" :selected="tickedRows" />
        <button type="button" @click="exportTicked">Export selected</button>
        <button type="button" @click="tickAll(false)">Clear</button>
      </span>
    </footer>
  </section>
</template>

<style scoped>
.data-table {
  overflow: visible;
}

.menu {
  position: relative;
}

.menu > summary {
  display: inline-flex;
  align-items: center;
  gap: 0.35rem;
  padding: 0.35rem 0.6rem;
  border: 1px solid var(--ec-border);
  border-radius: var(--ec-radius-sm);
  background: var(--ec-surface-muted);
  color: var(--ec-muted);
  font-size: 0.8125rem;
  cursor: pointer;
  list-style: none;
}

.menu > summary::-webkit-details-marker {
  display: none;
}

.menu[open] > summary,
.menu > summary:hover {
  color: var(--ec-ink);
}

.pop {
  position: absolute;
  z-index: 20;
  top: calc(100% + 0.35rem);
  left: 0;
  display: grid;
  gap: 0.4rem;
  min-width: 14rem;
  padding: 0.6rem;
  border: 1px solid var(--ec-border);
  border-radius: var(--ec-radius-sm);
  background: var(--ec-surface);
  box-shadow: var(--ec-shadow);
}

.pop .hint {
  margin: 0;
  font-size: 0.8125rem;
}

.saved {
  display: grid;
  gap: 0.15rem;
  margin: 0;
  padding: 0;
  list-style: none;
}

.saved li {
  display: flex;
  align-items: center;
}

.saved .name {
  flex: 1;
  padding: 0.3rem 0.4rem;
  border: 0;
  border-radius: 4px;
  background: none;
  color: var(--ec-text);
  text-align: left;
  cursor: pointer;
}

.saved .name:hover,
.saved .name[aria-current="true"] {
  background: var(--ec-accent-soft);
}

.saved .drop {
  border: 0;
  background: none;
  color: var(--ec-muted);
  cursor: pointer;
}

.save {
  display: flex;
  gap: 0.35rem;
}

.save input {
  flex: 1;
  min-width: 0;
  padding: 0.3rem 0.45rem;
  border: 1px solid var(--ec-border);
  border-radius: 4px;
  background: var(--ec-surface);
  color: var(--ec-text);
}

.save button,
.bulk button {
  padding: 0.3rem 0.6rem;
  border: 1px solid var(--ec-border);
  border-radius: 4px;
  background: var(--ec-surface);
  color: var(--ec-ink);
  cursor: pointer;
}

.col {
  display: flex;
  align-items: center;
  gap: 0.45rem;
  font-size: 0.875rem;
  color: var(--ec-text);
}

.tick-col {
  width: 2.25rem;
}

tr.ticked td {
  background: var(--ec-accent-soft);
}

.tile {
  position: relative;
}

.tick {
  position: absolute;
  top: 0.75rem;
  right: 0.75rem;
}

.bulk {
  display: inline-flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 0.5rem;
  margin-left: auto;
  color: var(--ec-text);
}

.toolbar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 0.5rem;
  padding: 0.75rem 1rem;
  border-bottom: 1px solid var(--ec-border-soft);
}

.views {
  display: inline-flex;
  margin-left: auto;
  padding: 0.15rem;
  border: 1px solid var(--ec-border);
  border-radius: var(--ec-radius-sm);
  background: var(--ec-surface-muted);
}

.views button {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 1.9rem;
  height: 1.7rem;
  border: 0;
  border-radius: calc(var(--ec-radius-sm) - 2px);
  background: none;
  color: var(--ec-muted);
  cursor: pointer;
}

.views button:hover {
  color: var(--ec-ink);
}

.views button[aria-pressed="true"] {
  background: var(--ec-surface);
  color: var(--ec-ink);
  box-shadow: var(--ec-shadow);
}

.grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(min(100%, 16.5rem), 1fr));
  gap: 0.75rem;
  margin: 0;
  padding: 1rem;
  list-style: none;
  background: var(--ec-surface-muted);
}

.tile {
  display: grid;
  align-content: start;
  gap: 0.75rem;
  padding: 0.9rem 1rem;
  border: 1px solid var(--ec-border);
  border-radius: var(--ec-radius-sm);
  background: var(--ec-surface);
  font-size: 0.875rem;
}

.tile.link {
  cursor: pointer;
}

.tile.link:hover {
  border-color: color-mix(in srgb, var(--ec-accent) 35%, var(--ec-border));
}

.tile-title {
  min-width: 0;
  overflow-wrap: anywhere;
  padding-bottom: 0.65rem;
  border-bottom: 1px solid var(--ec-border-soft);
}

.tile-facts {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 0.6rem 1rem;
  margin: 0;
}

/* a card leaves out what a record does not have (a table keeps the empty cell, for the column) */
.tile-facts div:has(> dd:empty),
.tile-facts div:has(> dd > span:only-child:empty) {
  display: none;
}

.tile-facts dt {
  color: var(--ec-muted);
  font-size: 0.75rem;
}

.tile-facts dd {
  margin: 0.1rem 0 0;
  min-width: 0;
  overflow-wrap: anywhere;
}

/* a card cell is half a card wide: what a table keeps on one line wraps here, rather than run into its neighbour */
.grid .tile :deep(*) {
  white-space: normal;
}

.loading {
  padding: 1rem;
}

.scroll {
  overflow-x: auto;
}

table {
  width: 100%;
  border-collapse: collapse;
  font-size: 0.875rem;
}

th {
  padding: 0.6rem 1rem;
  background: var(--ec-surface-muted);
  border-bottom: 1px solid var(--ec-border);
  color: var(--ec-muted);
  font-size: 0.75rem;
  font-weight: 600;
  text-align: left;
  white-space: nowrap;
}

td {
  padding: 0.7rem 1rem;
  border-bottom: 1px solid var(--ec-border-soft);
  vertical-align: middle;
}

tbody tr:last-child td {
  border-bottom: 0;
}

tr.link {
  cursor: pointer;
}

tr.link:hover td {
  background: var(--ec-surface-muted);
}

.right {
  text-align: right;
  font-variant-numeric: tabular-nums;
}

.primary {
  color: var(--ec-ink);
  font-weight: 600;
  text-decoration: none;
}

.primary:hover {
  text-decoration: underline;
}

.foot {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 0.5rem;
  padding: 0.6rem 1rem;
  border-top: 1px solid var(--ec-border-soft);
}

@media (max-width: 767px) {
  .wide {
    display: none;
  }

  th,
  td {
    padding-left: 0.75rem;
    padding-right: 0.75rem;
  }
}
</style>
