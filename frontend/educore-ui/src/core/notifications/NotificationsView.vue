<script setup lang="ts">
/**
 * Every notice the person has received, newest first, a page at a time: all of them, the unread ones, or those
 * that require their action. The bell shows only the latest; this is where the rest are found.
 */
import { computed, onMounted, ref, watch } from "vue";
import { useRouter } from "vue-router";
import EcButton from "@/core/ui/EcButton.vue";
import EcPanel from "@/core/ui/EcPanel.vue";
import EcSkeleton from "@/core/ui/EcSkeleton.vue";
import EcTabs from "@/core/ui/EcTabs.vue";
import EmptyState from "@/core/ui/EmptyState.vue";
import PageHeader from "@/core/ui/PageHeader.vue";
import { type InboxView, type Notice, ago, getInbox, markRead } from "./api";

const PAGE = 30;
const router = useRouter();
const view = ref<InboxView>("all");
const rows = ref<Notice[] | null>(null);
const unread = ref(0);
const waiting = ref(0);
const more = ref(false);
const loading = ref(false);
const error = ref("");

const tabs = computed(() => [
  { value: "all" as InboxView, label: "All" },
  { value: "waiting" as InboxView, label: "Action required", count: waiting.value },
  { value: "unread" as InboxView, label: "Unread", count: unread.value },
]);

async function load(append = false) {
  loading.value = true;
  error.value = "";
  try {
    const page = await getInbox({ view: view.value, start: append ? (rows.value?.length ?? 0) : 0, limit: PAGE });
    rows.value = append ? [...(rows.value ?? []), ...page.rows] : page.rows;
    unread.value = page.unread;
    waiting.value = page.waiting;
    more.value = page.rows.length === PAGE;
  } catch (e) {
    error.value = e instanceof Error ? e.message : String(e);
  } finally {
    loading.value = false;
  }
}
onMounted(() => load());
watch(view, () => load());

async function open(n: Notice) {
  if (!n.read) {
    await markRead(n.name);
    n.read = true;
    unread.value = Math.max(unread.value - 1, 0);
    if (n.kind === "Waiting") waiting.value = Math.max(waiting.value - 1, 0);
  }
  // a back-office record opens in the Desk, everything else in the app
  if (n.link?.startsWith("/app/")) window.location.assign(n.link);
  else if (n.link) await router.push(n.link);
}
async function readAll() {
  await markRead();
  await load();
}
const emptyTitle = computed(() => ({ all: "No notifications", waiting: "No items require your action", unread: "No unread notifications" })[view.value]);
</script>

<template>
  <section class="page">
    <PageHeader title="Notifications" subtitle="Decisions about you and items that require your action">
      <template #actions>
        <EcButton v-if="unread" label="Mark all as read" variant="secondary" @click="readAll" />
      </template>
    </PageHeader>
    <EcTabs v-model="view" :tabs="tabs" label="Notifications" />
    <p v-if="error" class="ec-muted" role="alert">{{ error }}</p>
    <EcSkeleton v-else-if="rows === null" shape="list" :rows="6" label="Loading notifications" />
    <EmptyState v-else-if="!rows.length" :title="emptyTitle" />
    <EcPanel v-else title="Notifications" :note="`${rows.length}${more ? '+' : ''} shown`" flush>
      <ul class="list">
        <li v-for="n in rows" :key="n.name">
          <button type="button" class="notice" :class="{ unread: !n.read }" @click="open(n)">
            <span class="subject">
              {{ n.subject }}
              <span v-if="n.kind === 'Waiting' && !n.read" class="tag">Action required</span>
            </span>
            <span v-if="n.message" class="message">{{ n.message }}</span>
            <span class="when">{{ ago(n.creation) }}</span>
          </button>
        </li>
      </ul>
      <template v-if="more" #footer>
        <EcButton label="Load more" variant="secondary" :loading="loading" @click="load(true)" />
      </template>
    </EcPanel>
  </section>
</template>

<style scoped>
.page {
  display: grid;
  gap: 1rem;
}

.list {
  margin: 0;
  padding: 0;
  list-style: none;
}

.list li + li {
  border-top: 1px solid var(--ec-border-soft);
}

.notice {
  display: grid;
  gap: 0.2rem;
  width: 100%;
  padding: 0.75rem 1.25rem;
  border: 0;
  background: none;
  color: var(--ec-text);
  font: inherit;
  text-align: left;
  cursor: pointer;
}

.notice:hover {
  background: var(--ec-surface-muted);
}

.subject {
  color: var(--ec-ink);
}

.unread .subject {
  font-weight: 700;
}

.tag {
  margin-left: 0.4rem;
  padding: 0.05rem 0.45rem;
  border-radius: 999px;
  background: var(--ec-loud-soft);
  font-size: 0.6875rem;
  font-weight: 700;
}

.message {
  font-size: 0.875rem;
  color: var(--ec-text);
}

.when {
  font-size: 0.78rem;
  color: var(--ec-muted);
}
</style>
