<script setup lang="ts">
import { BookOpen, IdCard, LogOut, Monitor, Moon, Sun, UserRound } from "@lucide/vue";
import Avatar from "primevue/avatar";
import Popover from "primevue/popover";
import { computed, ref } from "vue";
import { useRouter } from "vue-router";
import { useSession } from "@/core/auth/session";
import { type Theme, setTheme, theme } from "@/core/theme";

/** The avatar in the top bar: who is signed in, their profile, their own records, and signing out */
const emit = defineEmits<{ signOut: [] }>();
const props = defineProps<{ initials: string }>();
const session = useSession();
const router = useRouter();
const panel = ref<InstanceType<typeof Popover> | null>(null);

const links = computed(() => [
  { label: "My profile", icon: UserRound, to: "/profile" },
  ...(session.me?.staff_record ? [{ label: "My HR", icon: IdCard, to: "/my-hr" }] : []),
  ...(session.me?.student ? [{ label: "My studies", icon: BookOpen, to: "/my-studies" }] : []),
]);
async function go(to: string) {
  panel.value?.hide();
  await router.push(to);
}
const THEMES: { value: Theme; label: string; icon: typeof Sun }[] = [
  { value: "light", label: "Light", icon: Sun },
  { value: "dark", label: "Dark", icon: Moon },
  { value: "system", label: "Device", icon: Monitor },
];
function signOut() {
  panel.value?.hide();
  emit("signOut");
}
</script>

<template>
  <button type="button" class="avatar" aria-label="Your profile" aria-haspopup="menu" title="Your profile" @click="(e) => panel?.toggle(e)">
    <Avatar :label="props.initials" shape="circle" :image="session.me?.user_image || undefined" />
  </button>
  <Popover ref="panel">
    <div class="menu" role="menu" aria-label="Your profile">
      <div class="who">
        <Avatar :label="props.initials" shape="circle" size="large" :image="session.me?.user_image || undefined" />
        <div>
          <p class="name">{{ session.me?.full_name }}</p>
          <p class="sub">{{ session.me?.user }}</p>
          <p v-if="session.me?.positions.length" class="sub">{{ session.me.positions.join(", ") }}</p>
        </div>
      </div>
      <button v-for="l in links" :key="l.to" type="button" role="menuitem" class="item" @click="go(l.to)">
        <component :is="l.icon" :size="16" aria-hidden="true" />{{ l.label }}
      </button>
      <div class="theme" role="group" aria-label="Screens">
        <span class="sub">Screens</span>
        <div class="choices">
          <button v-for="t in THEMES" :key="t.value" type="button" :aria-pressed="theme === t.value" :title="t.label" @click="setTheme(t.value)">
            <component :is="t.icon" :size="14" aria-hidden="true" />{{ t.label }}
          </button>
        </div>
      </div>
      <button type="button" role="menuitem" class="item out" @click="signOut">
        <LogOut :size="16" aria-hidden="true" />Sign out of EduCore
      </button>
    </div>
  </Popover>
</template>

<style scoped>
.avatar {
  padding: 0;
  border: 0;
  border-radius: 999px;
  background: none;
  cursor: pointer;
}

.avatar:focus-visible {
  outline: 2px solid var(--ec-loud);
  outline-offset: 2px;
}

.menu {
  display: grid;
  min-width: 16rem;
  max-width: min(20rem, calc(100vw - 2rem));
}

.who {
  display: flex;
  gap: 0.75rem;
  align-items: center;
  padding: 0.25rem 0.25rem 0.75rem;
  border-bottom: 1px solid var(--ec-border-soft);
  margin-bottom: 0.35rem;
}

.who p {
  margin: 0;
}

.name {
  font-weight: 600;
}

.sub {
  color: var(--ec-muted);
  font-size: 0.8125rem;
  overflow-wrap: anywhere;
}

.item {
  display: flex;
  gap: 0.6rem;
  align-items: center;
  padding: 0.55rem 0.5rem;
  border: 0;
  border-radius: 0.4rem;
  background: none;
  color: var(--ec-text);
  font-size: 0.875rem;
  text-align: left;
  cursor: pointer;
}

.item:hover,
.item:focus-visible {
  background: var(--ec-surface-muted);
}

.theme {
  display: grid;
  gap: 0.35rem;
  padding: 0.5rem;
}

.choices {
  display: inline-flex;
  padding: 0.15rem;
  border: 1px solid var(--ec-border);
  border-radius: 0.45rem;
  background: var(--ec-surface-muted);
}

.choices button {
  display: inline-flex;
  flex: 1;
  align-items: center;
  justify-content: center;
  gap: 0.3rem;
  padding: 0.3rem 0.4rem;
  border: 0;
  border-radius: 0.35rem;
  background: none;
  color: var(--ec-muted);
  font-size: 0.8125rem;
  cursor: pointer;
}

.choices button[aria-pressed="true"] {
  background: var(--ec-surface);
  color: var(--ec-text);
  box-shadow: var(--ec-shadow);
}

.out {
  margin-top: 0.35rem;
  border-top: 1px solid var(--ec-border-soft);
  border-radius: 0;
}
</style>
