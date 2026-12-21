import { setCurrency, setFramework, setTimeZone } from "@/core/format";
import { defineStore } from "pinia";
import { computed, ref } from "vue";
import { ApiError, get, post, setCsrfToken } from "@/core/api/client";
import { connection, markSignedIn } from "@/core/api/connection";
import type { Me } from "@/types/session";

/**
 * The signed-in user. Today this is Frappe's own session (email + password, an HttpOnly cookie); single
 * sign-on through OIDC is an open decision (AGENT.md 7, 14) and will replace login()/logout() here only.
 * Hiding screens by role is convenience: the server checks every request.
 */
export const useSession = defineStore("session", () => {
  const me = ref<Me | null>(null);
  const loaded = ref(false);

  const isSignedIn = computed(() => me.value !== null);
  const isStudent = computed(() => Boolean(me.value?.student));

  function hasRole(...roles: string[]) {
    return roles.some((role) => me.value?.roles.includes(role));
  }

  /** Holds any of these approvals of the approval matrix */
  function holds(...approvals: string[]) {
    return approvals.some((key) => me.value?.approvals?.includes(key));
  }

  async function load() {
    try {
      const data = await get<Me>("educore.api.v1.session.me");
      me.value = data;
      setTimeZone(data.time_zone);
      setCurrency(data.currency);
      setFramework(data.framework);
      setCsrfToken(data.csrf_token);
      markSignedIn(true);
      connection.unreachable = false;
    } catch (error) {
      // a guest gets 403 from a login-only method: not signed in, not an error
      if (!(error instanceof ApiError) || (error.status !== 401 && error.status !== 403)) {
        // the server could not be reached, or failed: the shell says so, with Retry
        if (!loaded.value && error instanceof ApiError && (error.status === 0 || error.status >= 500)) connection.unreachable = true;
        throw error;
      }
      me.value = null;
      setCsrfToken(null);
      markSignedIn(false);
    } finally {
      loaded.value = true;
    }
  }

  async function login(usr: string, pwd: string) {
    try {
      await post("login", { usr, pwd });
    } catch (error) {
      // a server fault (not wrong details, not too many attempts) is retried once: Frappe's login can fail when the
      // same user signs in twice at the same moment (a deadlock on the User row; Frappe v16.60), and a second try
      // goes through
      if (!(error instanceof ApiError) || error.status < 500) throw error;
      await post("login", { usr, pwd });
    }
    await load();
    if (!me.value) throw new ApiError("Signed in, but the session could not be loaded. Try again.", 0, null);
  }

  async function logout() {
    try {
      await post("logout");
    } finally {
      me.value = null;
      setCsrfToken(null);
      markSignedIn(false);
    }
  }

  return { me, loaded, isSignedIn, isStudent, hasRole, holds, load, login, logout };
});
