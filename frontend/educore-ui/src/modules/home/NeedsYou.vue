<script setup lang="ts">
/**
 * The top of every staff home: what is waiting for this person, one block per part of their job (a Head of
 * Department who teaches sees Department, then Teaching), what is late first. Each row opens its queue.
 */
import { ChevronRight } from "@lucide/vue";
import { computed } from "vue";
import EcPanel from "@/core/ui/EcPanel.vue";
import type { WorkItem } from "./api";
import { groupNote, groupWork, waitLabel } from "./work";

const props = defineProps<{ items: WorkItem[]; today: string }>();
const groups = computed(() => groupWork(props.items));
/** headings only when there is more than one part of the job */
const headed = computed(() => groups.value.length > 1);
const total = computed(() => groups.value.reduce((n, g) => n + g.total, 0));
</script>

<template>
  <EcPanel title="Needs you" :note="total ? `${total} waiting` : undefined" :flush="groups.length > 0">
    <template v-if="groups.length">
      <section v-for="g in groups" :key="g.area" class="group" :aria-label="g.area">
        <header v-if="headed" class="group-head">
          <h3>{{ g.area }}</h3>
          <span class="ec-muted">{{ groupNote(g) }}</span>
        </header>
        <ul class="work">
          <li v-for="w in g.items" :key="w.label">
            <RouterLink :to="w.to" class="work-item" :class="{ late: w.urgent }">
              <span class="work-count">{{ w.count }}</span>
              <span class="work-label">
                {{ w.label }}
                <span v-if="waitLabel(w, today)" class="wait ec-muted">{{ waitLabel(w, today) }}</span>
              </span>
              <span v-if="w.urgent" class="flag">Late</span>
              <ChevronRight :size="16" aria-hidden="true" class="work-go" />
            </RouterLink>
          </li>
        </ul>
      </section>
    </template>
    <p v-else class="none ec-muted">Nothing is waiting for you. You're up to date.</p>
  </EcPanel>
</template>

<style scoped>
.group + .group {
  border-top: 1px solid var(--ec-border);
}

.group-head {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 0.75rem;
  padding: 0.75rem 1rem 0.35rem;
}

.group-head h3 {
  margin: 0;
  font-size: 0.875rem;
  font-weight: 700;
  color: var(--ec-ink);
}

.group-head .ec-muted {
  font-size: 0.8125rem;
}

.work {
  margin: 0;
  padding: 0;
  list-style: none;
}

.work li + li {
  border-top: 1px solid var(--ec-border-soft);
}

.work-item {
  display: flex;
  align-items: center;
  gap: 0.9rem;
  min-height: 2.75rem;
  padding: 0.55rem 1rem;
  color: var(--ec-text);
  text-decoration: none;
}

.work-item:hover {
  background: var(--ec-surface-muted);
}

/* the number is information, set quietly; the label says what it is */
.work-count {
  display: inline-grid;
  place-items: center;
  min-width: 2rem;
  height: 1.6rem;
  padding: 0 0.45rem;
  border-radius: 999px;
  background: var(--ec-loud-soft);
  color: var(--ec-ink);
  font-size: 0.875rem;
  font-weight: 700;
  font-variant-numeric: tabular-nums;
}

.late .work-count {
  background: color-mix(in srgb, var(--ec-danger) 14%, white);
  color: var(--ec-danger);
}

.work-label {
  flex: 1;
  min-width: 0;
}

.wait {
  display: block;
  font-size: 0.78rem;
}

.flag {
  flex: none;
  color: var(--ec-danger);
  font-size: 0.75rem;
  font-weight: 700;
}

.work-go {
  flex: none;
  color: var(--ec-muted);
}

.none {
  margin: 0;
  padding: 1rem 1.25rem;
}
</style>
