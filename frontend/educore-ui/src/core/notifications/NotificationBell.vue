<script setup lang="ts">
import { Bell } from "@lucide/vue";
import Popover from "primevue/popover";
import { onBeforeUnmount, onMounted, ref } from "vue";
import { useRouter } from "vue-router";
import { type Notice, ago, getInbox, getUnread, markRead } from "./api";

/**
 * The bell in the top bar: the person's notices (every email EduCore sent them, and the morning summary of what
 * waits). The count refreshes every minute and when the window comes back into focus.
 */
const router = useRouter();
const panel = ref<InstanceType<typeof Popover> | null>(null);
const unread = ref(0);
const rows = ref<Notice[] | null>(null);
let timer: number | undefined;

async function refreshCount() {
  try {
    unread.value = (await getUnread()).unread;
  } catch {
    // signed out or offline: the bell waits for the next try
  }
}
async function toggle(event: Event) {
  panel.value?.toggle(event);
  const inbox = await getInbox();
  rows.value = inbox.rows;
  unread.value = inbox.unread;
}
async function open(n: Notice) {
  if (!n.read) {
    const inbox = await markRead(n.name);
    rows.value = inbox.rows;
    unread.value = inbox.unread;
  }
  panel.value?.hide();
  // a back-office record opens in the Desk, everything else in the app
  if (n.link?.startsWith("/app/")) window.location.assign(n.link);
  else if (n.link) await router.push(n.link);
}
function seeAll() {
  panel.value?.hide();
  void router.push({ name: "notifications" });
}
async function readAll() {
  const inbox = await markRead();
  rows.value = inbox.rows;
  unread.value = inbox.unread;
}
const onFocus = () => document.visibilityState === "visible" && refreshCount();

onMounted(() => {
  refreshCount();
  timer = window.setInterval(refreshCount, 60_000);
  document.addEventListener("visibilitychange", onFocus);
});
onBeforeUnmount(() => {
  window.clearInterval(timer);
  document.removeEventListener("visibilitychange", onFocus);
});
</script>

<template>
  <button
    type="button"
    class="bell"
    :aria-label="unread ? `Notifications, ${unread} unread` : 'Notifications'"
    title="Notifications"
    aria-haspopup="dialog"
    @click="toggle"
  >
    <Bell :size="18" aria-hidden="true" />
    <span v-if="unread" class="badge" aria-hidden="true">{{ unread > 99 ? "99+" : unread }}</span>
  </button>
  <Popover ref="panel" class="ec-notices">
    <section class="notices" role="dialog" aria-label="Notifications">
      <header>
        <h2>Notifications</h2>
        <span class="head-actions">
          <button v-if="unread" type="button" class="link" @click="readAll">Mark all as read</button>
          <button type="button" class="link" @click="seeAll">See all</button>
        </span>
      </header>
      <p v-if="rows && !rows.length" class="empty">Nothing yet. Decisions about you and what waits for you appear here.</p>
      <ul v-else-if="rows">
        <li v-for="n in rows" :key="n.name">
          <button type="button" class="notice" :class="{ unread: !n.read }" @click="open(n)">
            <span class="subject">{{ n.subject }}<span v-if="n.kind === 'Waiting' && !n.read" class="needs">Action required</span></span>
            <span v-if="n.message" class="message">{{ n.message }}</span>
            <span class="when">{{ ago(n.creation) }}</span>
          </button>
        </li>
      </ul>
    </section>
  </Popover>
</template>

<style scoped>
.bell {
  position: relative;
  display: inline-grid;
  place-items: center;
  width: 2.25rem;
  height: 2.25rem;
  border: 0;
  border-radius: 999px;
  background: transparent;
  color: inherit;
  cursor: pointer;
}

.bell:hover,
.bell:focus-visible {
  background: rgb(255 255 255 / 0.1);
}

.badge {
  position: absolute;
  top: 0.1rem;
  right: 0.05rem;
  min-width: 1.1rem;
  padding: 0 0.25rem;
  border-radius: 999px;
  background: var(--ec-loud);
  color: var(--ec-on-loud);
  font-size: 0.6875rem;
  font-weight: 700;
  line-height: 1.1rem;
  text-align: center;
}

.notices {
  width: min(24rem, calc(100vw - 2rem));
}

.head-actions {
  display: flex;
  gap: 0.75rem;
}

.needs {
  margin-left: 0.4rem;
  padding: 0.05rem 0.4rem;
  border-radius: 999px;
  background: var(--ec-loud-soft);
  color: var(--ec-ink);
  font-size: 0.6875rem;
  font-weight: 700;
  vertical-align: middle;
}

header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 0.5rem;
}

h2 {
  margin: 0;
  font-size: 1rem;
}

.link {
  border: 0;
  background: none;
  color: var(--ec-accent);
  font-size: 0.8125rem;
  cursor: pointer;
}

.empty {
  margin: 0.5rem 0;
  color: var(--ec-muted);
  font-size: 0.875rem;
}

ul {
  max-height: min(28rem, 70vh);
  margin: 0;
  padding: 0;
  overflow-y: auto;
  list-style: none;
}

.notice {
  display: grid;
  gap: 0.15rem;
  width: 100%;
  padding: 0.6rem 0.5rem;
  border: 0;
  border-bottom: 1px solid var(--ec-border-soft);
  background: none;
  text-align: left;
  cursor: pointer;
}

.notice:hover {
  background: var(--ec-surface-muted);
}

.notice.unread .subject {
  font-weight: 700;
}

.notice.unread .subject::before {
  content: "";
  display: inline-block;
  width: 0.45rem;
  height: 0.45rem;
  margin-right: 0.4rem;
  border-radius: 999px;
  background: var(--ec-loud);
  vertical-align: middle;
}

.subject {
  font-size: 0.875rem;
}

.message {
  display: -webkit-box;
  overflow: hidden;
  color: var(--ec-muted);
  font-size: 0.8125rem;
  white-space: pre-line;
  -webkit-line-clamp: 3;
  -webkit-box-orient: vertical;
}

.when {
  color: var(--ec-muted);
  font-size: 0.75rem;
}
</style>
