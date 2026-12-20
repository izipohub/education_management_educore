<script setup lang="ts">
/**
 * One search box in the top bar (Ctrl+K or / to reach it): the screens in this person's menu, and, for those who
 * keep student records, students by name or number. Enter opens the first result; the arrow keys move through them.
 */
import { Search } from "@lucide/vue";
import { computed, onBeforeUnmount, onMounted, ref, watch } from "vue";
import { useRouter } from "vue-router";
import { type StudentRow, listStudents } from "@/modules/records/api";
import { type Screen, asksForStudent, matchScreens } from "./search";

const props = defineProps<{ screens: Screen[]; findsStudents: boolean }>();
const router = useRouter();

const query = ref("");
const open = ref(false);
const active = ref(0);
const input = ref<HTMLInputElement | null>(null);
const students = ref<StudentRow[]>([]);
const looking = ref(false);

interface Result {
  key: string;
  label: string;
  note: string;
  to: string;
}
const screenResults = computed<Result[]>(() =>
  matchScreens(props.screens, query.value).map((s) => ({ key: `screen:${s.to}`, label: s.label, note: s.section ?? "Screen", to: s.to })),
);
const studentResults = computed<Result[]>(() =>
  students.value.slice(0, 5).map((s) => ({
    key: `student:${s.name}`,
    label: s.student_name,
    note: [s.name, s.program, s.campus].filter(Boolean).join(" · "),
    to: `/students/${encodeURIComponent(s.name)}`,
  })),
);
const results = computed(() => [...studentResults.value, ...screenResults.value]);

// students are looked up a moment after typing stops, and only the newest answer counts
let timer: ReturnType<typeof setTimeout> | undefined;
let asked = 0;
watch(query, (q) => {
  active.value = 0;
  clearTimeout(timer);
  if (!props.findsStudents || !asksForStudent(q)) {
    students.value = [];
    return;
  }
  timer = setTimeout(async () => {
    const mine = ++asked;
    looking.value = true;
    try {
      const page = await listStudents({ search: q.trim() });
      if (mine === asked) students.value = page.rows;
    } catch {
      if (mine === asked) students.value = [];
    } finally {
      if (mine === asked) looking.value = false;
    }
  }, 250);
});

function go(r: Result | undefined) {
  if (!r) return;
  void router.push(r.to);
  query.value = "";
  open.value = false;
  input.value?.blur();
}
function onKey(e: KeyboardEvent) {
  if (e.key === "ArrowDown") {
    e.preventDefault();
    active.value = Math.min(active.value + 1, results.value.length - 1);
  } else if (e.key === "ArrowUp") {
    e.preventDefault();
    active.value = Math.max(active.value - 1, 0);
  } else if (e.key === "Enter") {
    e.preventDefault();
    go(results.value[active.value]);
  } else if (e.key === "Escape") {
    open.value = false;
    input.value?.blur();
  }
}
/** Ctrl+K (Cmd+K) anywhere, or / when not typing in a field */
function onGlobalKey(e: KeyboardEvent) {
  const typing = e.target instanceof HTMLElement && (e.target.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(e.target.tagName));
  if (((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") || (e.key === "/" && !typing)) {
    e.preventDefault();
    input.value?.focus();
  }
}
onMounted(() => window.addEventListener("keydown", onGlobalKey));
onBeforeUnmount(() => {
  window.removeEventListener("keydown", onGlobalKey);
  clearTimeout(timer);
});
const placeholder = computed(() => (props.findsStudents ? "Search students and screens" : "Search screens"));
</script>

<template>
  <div class="search" role="search">
    <label class="box">
      <Search :size="16" aria-hidden="true" />
      <input
        ref="input"
        v-model="query"
        type="search"
        :placeholder="placeholder"
        :aria-label="placeholder"
        aria-controls="ec-search-results"
        :aria-expanded="open && query.length > 0"
        autocomplete="off"
        @focus="open = true"
        @blur="open = false"
        @keydown="onKey"
      />
      <kbd class="hint">Ctrl K</kbd>
    </label>
    <ul v-if="open && query.trim()" id="ec-search-results" class="results" role="listbox">
      <li
        v-for="(r, i) in results"
        :key="r.key"
        role="option"
        :aria-selected="i === active"
        :class="{ active: i === active }"
        @mousedown.prevent="go(r)"
        @mouseenter="active = i"
      >
        <span class="label">{{ r.label }}</span>
        <span class="note">{{ r.note }}</span>
      </li>
      <li v-if="!results.length" class="empty">{{ looking ? "Looking…" : "Nothing found. Try a student number or a screen's name." }}</li>
    </ul>
  </div>
</template>

<style scoped>
.search {
  position: relative;
  flex: 1;
  max-width: 32rem;
}

.box {
  display: flex;
  align-items: center;
  gap: 0.5rem;
  height: 2.25rem;
  padding: 0 0.75rem;
  border-radius: var(--ec-radius-sm);
  background: var(--ec-second-raised);
  color: var(--ec-on-second-muted);
}

.box input {
  flex: 1;
  min-width: 0;
  border: 0;
  background: transparent;
  color: var(--ec-on-second);
  font: inherit;
  font-size: 0.9rem;
  outline: none;
}

.box:focus-within {
  outline: 2px solid var(--ec-loud);
  outline-offset: 1px;
}

.hint {
  font: inherit;
  font-size: 0.7rem;
  opacity: 0.7;
}

.results {
  position: absolute;
  z-index: 20;
  top: calc(100% + 0.35rem);
  left: 0;
  right: 0;
  margin: 0;
  padding: 0.35rem;
  list-style: none;
  border: 1px solid var(--ec-border);
  border-radius: var(--ec-radius-sm);
  background: var(--ec-surface);
  box-shadow: var(--ec-shadow);
  color: var(--ec-text);
}

.results li {
  display: grid;
  padding: 0.5rem 0.65rem;
  border-radius: var(--ec-radius-sm);
  cursor: pointer;
}

.results li.active {
  background: var(--ec-surface-muted);
}

.label {
  font-weight: 600;
  color: var(--ec-ink);
}

.note {
  font-size: 0.78rem;
  color: var(--ec-muted);
}

.results .empty {
  cursor: default;
  color: var(--ec-muted);
  font-size: 0.875rem;
}

@media (max-width: 767px) {
  .hint {
    display: none;
  }
}
</style>
