<script setup lang="ts">
import { RULE_ROLES } from "@/modules/institution/rules";
import { RESIDENCE_ROLES } from "@/modules/residences/api";
import { BURSARY_ROLES } from "@/modules/bursaries/api";
import { CLAIM_ROLES } from "@/modules/claims/api";
import { CORRECTION_ROLES, COUNTER_ROLES } from "@/modules/fees/api";
import { REGISTER_ROLES } from "@/modules/integrity/api";
import { SEND_ROLES as ANNOUNCE_ROLES } from "@/modules/announcements/api";
import { POST_REQUEST_ROLES } from "@/modules/recruitment/api";
import { LIBRARY_ROLES } from "@/modules/library/api";
import {
  Award,
  BadgeCheck,
  Banknote,
  Coins,
  Receipt,
  Scale,
  BedDouble,
  BookMarked,
  FileSpreadsheet,
  BookOpen,
  CalendarRange,
  CalendarCog,
  ClipboardCheck,
  Contact,
  FileCheck,
  FileText,
  GraduationCap,
  HandCoins,
  House,
  IdCard,
  CalendarCheck,
  Clock,
  MapPinCheck,
  ShoppingCart,
  ReceiptText,
  KeyRound,
  Landmark,
  BookPlus,
  UserCog,
  LibraryBig,
  LogOut,
  PanelLeftClose,
  PanelLeftOpen,
  Plug,
  Eye,
  ShieldAlert,
  Presentation,
  Settings,
  ShieldCheck,
  CalendarDays,
  CalendarClock,
  ClipboardList,
  DoorOpen,
  ChartColumn,
  CalendarPlus,
  Wrench,
  Gauge,
  Gavel,
  ClipboardPen,
  Megaphone,
  Inbox,
  ListChecks,
  ListTree,
  MessagesSquare,
  Microscope,
  NotebookPen,
  PenLine,
  ScrollText,
  Shapes,
  Stamp,
  Wallet,
  BadgePercent,
  Undo2,
  SlidersHorizontal,
  UserCheck,
  UserPlus,
  BriefcaseBusiness,
  UsersRound,
  Users,
} from "@lucide/vue";
import Button from "primevue/button";
import { type Component, computed, ref, watch } from "vue";
import { useRoute, useRouter } from "vue-router";
import { ADMISSION, CURRICULUM, EXAMS } from "@/core/auth/approvals";
import { ROOM_ROLES } from "@/modules/facilities/api";
import { MANAGEMENT_ROLES } from "@/modules/management/api";
import { HR_ROLES } from "@/modules/hr/api";
import AssistantChat from "@/core/assistant/AssistantChat.vue";
import InstallApp from "@/core/pwa/InstallApp.vue";
import NotificationBell from "@/core/notifications/NotificationBell.vue";
import GlobalSearch from "@/core/search/GlobalSearch.vue";
import { Menu, MoreHorizontal, Pin, PinOff, X } from "@lucide/vue";
import ProfileMenu from "@/core/profile/ProfileMenu.vue";
import { PAYROLL_ROLES } from "@/modules/hr/payroll";
import { useSession } from "@/core/auth/session";
import { useBranding } from "@/core/branding";
import EcButton from "@/core/ui/EcButton.vue";
import EcModal from "@/core/ui/EcModal.vue";
import { CURRICULUM_ROLES } from "@/modules/curriculum/api";
import { CATALOGUE_APPROVALS, CATALOGUE_ROLES } from "@/modules/catalogue/api";
import { ACCESS_APPROVALS, ACCESS_ROLES } from "@/modules/hr/access";
import { ACCREDITATION_ROLES } from "@/modules/accreditation/api";
import { FEE_SETTINGS_ROLES, FINANCE_ROLES, PAYMENT_ROLES } from "@/modules/finance/api";
import { APPROVAL_ROLES, EXAMINATION_ROLES } from "@/modules/examinations/api";
import { APPOINT_ROLES, EXAMINER_ROLES } from "@/modules/examinations/externalExaminers";
import { DECIDE_ROLES } from "@/modules/records/studiesRequests";
import { ISSUE_ROLES } from "@/modules/records/transcripts";
import { CATEGORY_ROLES, SERVICE_ROLES } from "@/modules/records/serviceRequests";
import { DISCIPLINE_ROLES } from "@/modules/records/discipline";
import { RESEARCH_ROLES } from "@/modules/records/research";
import { GRADUATION_ROLES } from "@/modules/graduation/api";
import { AUDIT_ROLES } from "@/modules/audit/api";
import { CARD_ROLES } from "@/core/documents";
import { ICT_ROLES } from "@/modules/integrations/api";
import { RETURN_ROLES } from "@/modules/institution/returns";
import { ALLOCATION_ROLES } from "@/modules/teaching/allocation";
import { RECORD_ROLES } from "@/modules/records/api";
import { REGISTRATION_ROLES } from "@/modules/registration/groups";
import { STAFF_ROLES } from "@/modules/staff/api";
import { SPONSOR_ROLES } from "@/modules/finance/sponsors";
import { CLEARANCE_ROLES } from "@/modules/finance/clearance";
import { REFUND_ROLES } from "@/modules/finance/refunds";
import { WAIVER_ROLES } from "@/modules/finance/waivers";
import { TIMETABLE_ROLES } from "@/modules/teaching/timetable";
import PolicyAcceptPrompt from "@/modules/institution/PolicyAcceptPrompt.vue";

const session = useSession();
const router = useRouter();
const route = useRoute();
/** queues fill the window (list and record side by side); other screens scroll as a page */
const fill = computed(() => Boolean(route.meta.fill));
const { branding } = useBranding();

/** the menu folds to its icons; remembered on this browser */
const COLLAPSED_KEY = "ec-sidebar-collapsed";
function readCollapsed() {
  try {
    return localStorage.getItem(COLLAPSED_KEY) === "1";
  } catch {
    return false;
  }
}
const collapsed = ref(readCollapsed());
watch(collapsed, (value) => {
  try {
    localStorage.setItem(COLLAPSED_KEY, value ? "1" : "0");
  } catch {
    // private browsing: the choice lasts for this visit
  }
});

interface NavItem {
  label: string;
  icon: Component;
  to: string;
  /** shown to users with any of these roles; omitted: everyone */
  roles?: string[];
  /** …and to those holding any of these approvals (the approval matrix) */
  approvals?: string[];
  /** …and to those the session says this of: a staff record, staff who report to them */
  flag?: "staff_record" | "manages_staff" | "checks_in";
  /** the menu's sections: headed when a person sees more than one */
  section?: Section;
  /** a record opened from this item's list keeps it marked (the record's address carries ?from=) */
  from?: string;
}
type Section = "Studies" | "Teaching" | "Academic" | "Examinations" | "Finance" | "Staff" | "Campus" | "Institution" | "Setup";

/** Staff; students, applicants, guardians, sponsors and external examiners each land on their own page */
const STAFF_HOME = ["University Staff"];
const LECTURER = ["Lecturer"];
const STUDENT = ["Student"];

/** Each module adds its entry here as it is built; the server still checks every request. An operation people do
 * often has its own entry, rather than a tab of another screen. */
const NAV: NavItem[] = [
  { label: "Home", icon: House, to: "/", roles: STAFF_HOME },
  { label: "Management", icon: ChartColumn, to: "/management", roles: MANAGEMENT_ROLES },
  { label: "My application", icon: FileText, to: "/application", roles: ["Applicant"] },
  { label: "My wards", icon: UsersRound, to: "/my-wards", roles: ["Guardian"] },
  { label: "Sponsored students", icon: HandCoins, to: "/my-sponsorships", roles: ["Sponsor"] },
  { label: "My HR", icon: IdCard, to: "/my-hr", roles: [], flag: "staff_record" },
  { label: "My studies", icon: BookOpen, to: "/my-studies", roles: STUDENT, section: "Studies" },
  { label: "Assessments", icon: ListChecks, to: "/my-studies/assessments", roles: STUDENT, section: "Studies" },
  { label: "Timetable", icon: CalendarDays, to: "/my-studies/timetable", roles: STUDENT, section: "Studies" },
  { label: "Fees", icon: Wallet, to: "/my-studies/fees", roles: STUDENT, section: "Studies" },
  { label: "Requests", icon: Inbox, to: "/my-studies/requests", roles: STUDENT, section: "Studies" },
  { label: "Registration", icon: ClipboardCheck, to: "/registration", roles: STUDENT, section: "Studies" },
  { label: "Calendar", icon: CalendarRange, to: "/calendar", roles: STUDENT, section: "Studies" },
  { label: "Announcements", icon: Megaphone, to: "/announcements", roles: STUDENT, section: "Studies" },
  { label: "Policies", icon: BookMarked, to: "/policies", roles: STUDENT, section: "Studies" },
  { label: "Maintenance", icon: Wrench, to: "/maintenance", roles: STUDENT, section: "Studies" },
  { label: "University policies", icon: BookMarked, to: "/policies", roles: ["Applicant"] },
  { label: "My modules", icon: GraduationCap, to: "/my-modules", roles: LECTURER, section: "Teaching" },
  { label: "Attendance", icon: ClipboardList, to: "/attendance", roles: LECTURER, section: "Teaching", from: "my-attendance" },
  { label: "Gradebook", icon: NotebookPen, to: "/gradebook", roles: LECTURER, section: "Teaching", from: "my-gradebook" },
  { label: "Marks", icon: PenLine, to: "/marks", roles: LECTURER, section: "Teaching", from: "my-marks" },
  { label: "My timetable", icon: CalendarClock, to: "/my-timetable", roles: LECTURER, section: "Teaching" },
  { label: "Admissions", icon: UserPlus, to: "/admissions", roles: ["Admissions Officer", "Registrar"], approvals: ADMISSION, section: "Academic" },
  { label: "Registration", icon: UserCheck, to: "/registrations", roles: REGISTRATION_ROLES, approvals: ["registration"], section: "Academic" },
  { label: "Students", icon: Users, to: "/students", roles: RECORD_ROLES, section: "Academic" },
  { label: "Library holds", icon: LibraryBig, to: "/library-holds", roles: LIBRARY_ROLES, section: "Academic" },
  { label: "Student cards", icon: IdCard, to: "/student-cards", roles: CARD_ROLES, section: "Academic" },
  { label: "Status changes", icon: Inbox, to: "/changes-to-studies", roles: DECIDE_ROLES, approvals: ["studies_request"], section: "Academic" },
  { label: "Transcripts", icon: ScrollText, to: "/transcripts", roles: ISSUE_ROLES, section: "Academic" },
  { label: "Student enquiries", icon: MessagesSquare, to: "/enquiries", roles: SERVICE_ROLES, section: "Academic" },
  { label: "Announcements", icon: Megaphone, to: "/announcements", roles: [...ANNOUNCE_ROLES, "Internal Auditor"], section: "Academic" },
  { label: "Discipline", icon: Gavel, to: "/discipline", roles: DISCIPLINE_ROLES, approvals: ["discipline_appeal"], section: "Academic" },
  { label: "Postgraduate research", icon: Microscope, to: "/research", roles: RESEARCH_ROLES, approvals: ["research_board"], section: "Academic" },
  { label: "Catalogue", icon: BookPlus, to: "/catalogue", roles: CATALOGUE_ROLES, approvals: CATALOGUE_APPROVALS, section: "Academic" },
  { label: "Curriculum", icon: LibraryBig, to: "/curriculum", roles: CURRICULUM_ROLES, approvals: CURRICULUM, section: "Academic" },
  { label: "Accreditation", icon: BadgeCheck, to: "/accreditation", roles: ACCREDITATION_ROLES, section: "Academic" },
  { label: "Teaching", icon: Presentation, to: "/teaching", roles: ALLOCATION_ROLES, section: "Academic" },
  { label: "Timetable", icon: CalendarDays, to: "/timetable", roles: TIMETABLE_ROLES, section: "Academic" },
  { label: "Academic staff", icon: Contact, to: "/academic-staff", roles: STAFF_ROLES, section: "Academic" },
  { label: "Workload", icon: Gauge, to: "/workload", roles: ["Head of Department", "Dean"], section: "Academic", from: "workload" },
  { label: "Approvals", icon: Stamp, to: "/approvals", roles: APPROVAL_ROLES, approvals: ["assessment_plan", "moderation", "result_amendment", "recognition"], section: "Examinations", from: "approvals" },
  { label: "Examinations", icon: FileCheck, to: "/examinations", roles: EXAMINATION_ROLES, approvals: EXAMS, section: "Examinations" },
  { label: "Examination timetable", icon: CalendarClock, to: "/examination-timetable", roles: EXAMINATION_ROLES, approvals: ["exam_timetable"], section: "Examinations" },
  { label: "External examiners", icon: UserCheck, to: "/external-examiners", roles: APPOINT_ROLES, section: "Examinations" },
  { label: "Moderation", icon: FileCheck, to: "/examiner", roles: EXAMINER_ROLES },
  { label: "Examination rules", icon: SlidersHorizontal, to: "/examination-rules", roles: ["Registrar", "Examinations Officer"], section: "Examinations" },
  { label: "Assessment types", icon: Shapes, to: "/assessment-types", roles: ["Dean", "Head of Department", "Faculty Officer"], section: "Examinations" },
  { label: "Exam registers", icon: ClipboardPen, to: "/exam-registers", roles: REGISTER_ROLES, section: "Examinations" },
  { label: "Academic misconduct", icon: ShieldAlert, to: "/academic-misconduct", roles: ["Lecturer", "Examinations Officer", "Head of Department", "Dean", "Registrar"], approvals: ["academic_misconduct"], section: "Examinations" },
  { label: "Graduation", icon: Award, to: "/graduation", roles: GRADUATION_ROLES, approvals: ["graduation"], section: "Examinations" },
  { label: "Student payments", icon: Landmark, to: "/student-payments", roles: PAYMENT_ROLES, section: "Finance" },
  { label: "Sponsors", icon: HandCoins, to: "/sponsors", roles: SPONSOR_ROLES, section: "Finance" },
  { label: "Clearance", icon: ShieldCheck, to: "/clearance", roles: CLEARANCE_ROLES, section: "Finance" },
  { label: "Cashier", icon: Receipt, to: "/counter", roles: COUNTER_ROLES, approvals: ["cash_up"], section: "Finance" },
  { label: "Fee adjustments", icon: Scale, to: "/fee-corrections", roles: CORRECTION_ROLES, approvals: ["fee_correction"], section: "Finance" },
  { label: "Bursaries", icon: Award, to: "/bursaries", roles: BURSARY_ROLES, approvals: ["bursary_award"], section: "Finance" },
  { label: "Fee waivers", icon: BadgePercent, to: "/waivers", roles: WAIVER_ROLES, approvals: ["fee_waiver"], section: "Finance" },
  { label: "Fee refunds", icon: Undo2, to: "/refunds", roles: REFUND_ROLES, approvals: ["fee_refund"], section: "Finance" },
  { label: "Application fees", icon: Banknote, to: "/application-fees", roles: FINANCE_ROLES, section: "Finance" },
  { label: "Purchase requests", icon: ShoppingCart, to: "/purchase-requests", roles: ["University Staff"], section: "Staff" },
  { label: "Claims", icon: Coins, to: "/claims", roles: CLAIM_ROLES, approvals: ["staff_claim"], section: "Staff" },
  { label: "Check-in", icon: MapPinCheck, to: "/check-in", roles: [], flag: "checks_in", section: "Staff" },
  { label: "Position requests", icon: BriefcaseBusiness, to: "/post-requests", roles: POST_REQUEST_ROLES, approvals: ["post_request", "post_request_hr"], section: "Staff" },
  { label: "Staff leave", icon: CalendarCheck, to: "/staff-leave", roles: HR_ROLES, flag: "manages_staff", section: "Staff" },
  { label: "Staff attendance", icon: Clock, to: "/staff-attendance", roles: HR_ROLES, flag: "manages_staff", section: "Staff" },
  { label: "Payroll", icon: ReceiptText, to: "/payroll", roles: PAYROLL_ROLES, approvals: ["payroll", "salary_change"], section: "Staff" },
  { label: "Staff access", icon: UserCog, to: "/staff-access", roles: ACCESS_ROLES, approvals: ACCESS_APPROVALS, section: "Staff" },
  { label: "Bookings", icon: CalendarPlus, to: "/bookings", roles: ["University Staff"], approvals: ["facility_booking"], section: "Campus" },
  { label: "Maintenance", icon: Wrench, to: "/maintenance", roles: ["University Staff"], section: "Campus" },
  { label: "Residences", icon: BedDouble, to: "/residences", roles: RESIDENCE_ROLES, section: "Campus" },
  { label: "Rooms", icon: DoorOpen, to: "/rooms", roles: ROOM_ROLES, section: "Campus" },
  { label: "Calendar", icon: CalendarRange, to: "/calendar", roles: ["University Staff"], section: "Institution" },
  { label: "Committees", icon: UsersRound, to: "/committees", roles: ["University Staff"], section: "Institution" },
  { label: "Policies", icon: BookMarked, to: "/policies", roles: ["University Staff"], section: "Institution" },
  { label: "Returns", icon: FileSpreadsheet, to: "/returns", roles: RETURN_ROLES, section: "Institution" },
  { label: "Fee settings", icon: SlidersHorizontal, to: "/fee-settings", roles: FEE_SETTINGS_ROLES, section: "Setup" },
  { label: "Admission setup", icon: Settings, to: "/admission-setup", roles: ["Registrar"], section: "Setup" },
  { label: "Registration setup", icon: CalendarCog, to: "/registration-setup", roles: ["Registrar"], section: "Setup" },
  { label: "Enquiry categories", icon: ListTree, to: "/enquiry-categories", roles: CATEGORY_ROLES, section: "Setup" },
  { label: "Rules", icon: SlidersHorizontal, to: "/university-rules", roles: RULE_ROLES, section: "Setup" },
  { label: "Approval matrix", icon: KeyRound, to: "/approval-matrix", roles: ["Registrar", "Bursar"], section: "Setup" },
  { label: "Integrations", icon: Plug, to: "/integrations", roles: ICT_ROLES, section: "Setup" },
  { label: "View as", icon: Eye, to: "/view-as", roles: ICT_ROLES, section: "Setup" },
  { label: "Access audit", icon: ShieldAlert, to: "/access-audit", roles: AUDIT_ROLES, section: "Institution" },
];

const nav = computed(() => {
  const seen = new Set<string>();
  // a staff member who also studies would see Calendar, Policies and Maintenance twice: the first entry stays
  return NAV.filter(
    (item) =>
      (!item.roles || session.hasRole(...item.roles) || session.holds(...(item.approvals ?? [])) || Boolean(item.flag && session.me?.[item.flag])) &&
      !seen.has(item.to) &&
      Boolean(seen.add(item.to)),
  );
});
/** headings only when the menu holds more than one section */
const headed = computed(() => new Set(nav.value.map((i) => i.section).filter(Boolean)).size > 1);
const startsSection = (i: number) => headed.value && nav.value[i]!.section && nav.value[i]!.section !== nav.value[i - 1]?.section;
/** the item for where you are: the list a record was opened from, else the longest address that contains this one */
const active = computed(() => {
  const from = route.query.from;
  const opened = typeof from === "string" ? nav.value.find((i) => i.from === from) : undefined;
  if (opened) return opened.to;
  let best: string | null = null;
  for (const item of nav.value) {
    const here = item.to === "/" ? route.path === "/" : route.path === item.to || route.path.startsWith(`${item.to}/`);
    if (here && (!best || item.to.length > best.length)) best = item.to;
  }
  return best;
});
/** sections folded away; Setup starts folded, as it is opened rarely. Remembered on this browser. */
const FOLDED_KEY = "ec-menu-folded";
function readFolded(): Set<string> {
  try {
    const saved = localStorage.getItem(FOLDED_KEY);
    return new Set(saved === null ? ["Setup"] : (JSON.parse(saved) as string[]));
  } catch {
    return new Set(["Setup"]);
  }
}
const folded = ref(readFolded());
function toggleSection(section: Section) {
  const next = new Set(folded.value);
  if (next.has(section)) next.delete(section);
  else next.add(section);
  folded.value = next;
  try {
    localStorage.setItem(FOLDED_KEY, JSON.stringify([...next]));
  } catch {
    // private browsing: the choice lasts for this visit
  }
}
/** screens the person pinned: shown first, under Home, and not again in their section. Remembered on this browser. */
const PINNED_KEY = "ec-menu-pinned";
function readPinned(): Set<string> {
  try {
    return new Set(JSON.parse(localStorage.getItem(PINNED_KEY) ?? "[]") as string[]);
  } catch {
    return new Set();
  }
}
const pinned = ref(readPinned());
const pinnedNav = computed(() => nav.value.filter((i) => i.to !== "/" && pinned.value.has(i.to)));
function togglePin(item: NavItem) {
  const next = new Set(pinned.value);
  if (next.has(item.to)) next.delete(item.to);
  else next.add(item.to);
  pinned.value = next;
  try {
    localStorage.setItem(PINNED_KEY, JSON.stringify([...next]));
  } catch {
    // private browsing: the choice lasts for this visit
  }
}
const isPinned = (item: NavItem) => item.to !== "/" && pinned.value.has(item.to);

/** an item of a folded section stays hidden, unless it is where you are; the icon-only menu shows everything */
const folds = (item: NavItem) => headed.value && !collapsed.value && Boolean(item.section && folded.value.has(item.section)) && active.value !== item.to;
const hidden = (item: NavItem) => isPinned(item) || folds(item);

/** the search's screens: the person's own menu */
const screens = computed(() => nav.value.map((i) => ({ label: i.label, to: i.to, section: i.section })));
const findsStudents = computed(() => session.hasRole(...RECORD_ROLES));

/** phones: the first items as a bar at the foot, the whole menu in a drawer */
const BAR_ITEMS = 4;
const bar = computed(() => nav.value.slice(0, BAR_ITEMS));
const needsMore = computed(() => nav.value.length > BAR_ITEMS);
const menuOpen = ref(false);
watch(() => route.fullPath, () => (menuOpen.value = false));

const initials = computed(() =>
  (session.me?.full_name ?? "")
    .split(/\s+/)
    // words only: "Registrar (demo)" is "R", not "R("
    .filter((part) => /^\p{L}/u.test(part))
    .slice(0, 2)
    .map((part) => part[0])
    .join("")
    .toUpperCase(),
);

// asked first, so a stray click does not end the session (and lose what is being typed)
const confirmingSignOut = ref(false);
const signingOut = ref(false);
async function signOut() {
  signingOut.value = true;
  try {
    await session.logout();
    confirmingSignOut.value = false;
    await router.replace({ name: "login" });
  } finally {
    signingOut.value = false;
  }
}
</script>

<template>
  <div class="shell">
    <div v-if="session.me?.viewing_by" class="viewing" role="status">
      <span>
        Viewing as <strong>{{ session.me.full_name }}</strong>, by {{ session.me.viewing_by.full_name }} of ICT. Nothing can be changed.
      </span>
      <button type="button" class="end" :disabled="signingOut" @click="signOut">End and sign out</button>
    </div>
    <header class="topbar">
      <button type="button" class="menu-button" :aria-label="menuOpen ? 'Close the menu' : 'Open the menu'" :aria-expanded="menuOpen" @click="menuOpen = !menuOpen">
        <component :is="menuOpen ? X : Menu" :size="20" aria-hidden="true" />
      </button>
      <RouterLink to="/" class="brand">
        <img :src="branding.logo_on_dark || branding.logo" :alt="branding.institution_name" />
      </RouterLink>
      <GlobalSearch :screens="screens" :finds-students="findsStudents" />
      <div class="user">
        <InstallApp />
        <NotificationBell />
        <div class="who">
          <span class="name">{{ session.me?.full_name }}</span>
          <span class="positions">{{ session.me?.positions.join(", ") }}</span>
        </div>
        <ProfileMenu :initials="initials" @sign-out="confirmingSignOut = true" />
        <Button severity="secondary" text size="small" aria-label="Sign out" title="Sign out" @click="confirmingSignOut = true">
          <LogOut :size="18" aria-hidden="true" />
        </Button>
      </div>
    </header>

    <div class="body" :class="{ collapsed }">
      <div v-if="menuOpen" class="scrim" aria-hidden="true" @click="menuOpen = false"></div>
      <nav class="sidebar" :class="{ open: menuOpen }" aria-label="Main">
        <!-- a list stays marked while one of its records is open; Home only on itself -->
        <template v-if="pinnedNav.length">
          <span class="section pinned-head" :class="{ first: true }">Pinned</span>
          <div v-for="item in pinnedNav" :key="`pin-${item.to}`" class="nav-row">
            <RouterLink
              :to="item.to"
              class="nav-item"
              :class="{ active: active === item.to }"
              active-class=""
              exact-active-class=""
              :aria-current="active === item.to ? 'page' : undefined"
              :title="collapsed ? item.label : undefined"
            >
              <component :is="item.icon" :size="18" :stroke-width="1.75" aria-hidden="true" />
              <span class="label">{{ item.label }}</span>
            </RouterLink>
            <button v-if="!collapsed" type="button" class="pin" :aria-label="`Unpin ${item.label}`" :title="`Unpin ${item.label}`" @click="togglePin(item)">
              <PinOff :size="14" aria-hidden="true" />
            </button>
          </div>
        </template>
        <template v-for="(item, i) in nav" :key="item.to">
          <button
            v-if="startsSection(i)"
            type="button"
            class="section"
            :class="{ first: i === 0 }"
            :aria-expanded="!folded.has(item.section!)"
            @click="toggleSection(item.section!)"
          >
            {{ item.section }}
            <span class="caret" aria-hidden="true">{{ folded.has(item.section!) ? "+" : "−" }}</span>
          </button>
          <div v-if="!hidden(item)" class="nav-row">
            <RouterLink
              :to="item.to"
              class="nav-item"
              :class="{ active: active === item.to }"
              active-class=""
              exact-active-class=""
              :aria-current="active === item.to ? 'page' : undefined"
              :title="collapsed ? item.label : undefined"
            >
              <component :is="item.icon" :size="18" :stroke-width="1.75" aria-hidden="true" />
              <span class="label">{{ item.label }}</span>
            </RouterLink>
            <button
              v-if="!collapsed && item.to !== '/'"
              type="button"
              class="pin"
              :aria-label="`Pin ${item.label} to the top`"
              :title="`Pin ${item.label} to the top`"
              @click="togglePin(item)"
            >
              <Pin :size="14" aria-hidden="true" />
            </button>
          </div>
        </template>
        <button
          type="button"
          class="nav-item fold"
          :aria-label="collapsed ? 'Expand the menu' : 'Collapse the menu'"
          :title="collapsed ? 'Expand the menu' : 'Collapse the menu'"
          :aria-expanded="!collapsed"
          @click="collapsed = !collapsed"
        >
          <component :is="collapsed ? PanelLeftOpen : PanelLeftClose" :size="18" :stroke-width="1.75" aria-hidden="true" />
          <span class="label">Collapse</span>
        </button>
      </nav>
      <main class="content" :class="{ fill }">
        <!-- keyed by the page: two menu items showing the same screen (e.g. Examinations and its rules) each start fresh -->
        <RouterView :key="String(route.name)" />
      </main>
      <AssistantChat v-if="session.me?.assistant === 'ask'" />
      <PolicyAcceptPrompt v-if="session.me" />
      <nav class="bar" aria-label="Quick">
        <RouterLink
          v-for="item in bar"
          :key="item.to"
          :to="item.to"
          class="bar-item"
          :class="{ active: active === item.to }"
          active-class=""
          exact-active-class=""
          :aria-current="active === item.to ? 'page' : undefined"
        >
          <component :is="item.icon" :size="20" :stroke-width="1.75" aria-hidden="true" />
          <span>{{ item.label }}</span>
        </RouterLink>
        <button v-if="needsMore" type="button" class="bar-item" :aria-expanded="menuOpen" @click="menuOpen = true">
          <MoreHorizontal :size="20" aria-hidden="true" />
          <span>More</span>
        </button>
      </nav>
    </div>
  </div>

  <EcModal :open="confirmingSignOut" title="Sign out?" description="Anything not saved on this page will be lost." @update:open="(v: boolean) => (confirmingSignOut = v)">
    <template #footer>
      <EcButton label="Cancel" variant="ghost" :disabled="signingOut" @click="confirmingSignOut = false" />
      <EcButton label="Sign out" variant="primary" :loading="signingOut" @click="signOut" />
    </template>
  </EcModal>
</template>

<style scoped>
/* the top bar and the menu stay put; only the content scrolls */
.shell {
  height: 100vh;
  height: 100dvh;
  display: flex;
  flex-direction: column;
  overflow: hidden;
}

.topbar {
  height: var(--ec-topbar-height);
  box-sizing: border-box;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 1rem;
  padding: 0.75rem 1.5rem;
  background: var(--ec-second);
  color: var(--ec-on-second);
  border-bottom: 1px solid var(--ec-second-line);
  box-shadow: 0 1px 0 rgb(0 0 0 / 0.25);
  position: relative;
  z-index: 2;
}

.topbar :deep(.p-button) {
  color: var(--ec-on-second-muted);
}

.topbar :deep(.p-avatar) {
  background: var(--ec-second-raised);
  color: var(--ec-on-second);
}

.brand img {
  height: 34px;
  display: block;
}

.user {
  display: flex;
  align-items: center;
  gap: 0.75rem;
}

.who {
  display: flex;
  flex-direction: column;
  align-items: flex-end;
  line-height: 1.2;
}

.name {
  font-weight: 600;
}

.positions {
  font-size: 0.75rem;
  color: var(--ec-on-second-muted);
}

.body {
  flex: 1;
  min-height: 0;
  display: grid;
  grid-template-columns: 228px minmax(0, 1fr);
  transition: grid-template-columns 0.18s ease;
}

.body.collapsed {
  grid-template-columns: 4.25rem minmax(0, 1fr);
}

.sidebar {
  display: flex;
  flex-direction: column;
  gap: 0.15rem;
  padding: 0.75rem;
  overflow-x: hidden;
  overflow-y: auto;
  background: var(--ec-second);
  border-right: 1px solid var(--ec-second-line);
}

.label {
  min-width: 0;
}

/* a section's heading: quiet, so the items stay the thing to read; it folds its section away */
.section {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 0;
  border: 0;
  background: none;
  font-family: inherit;
  text-align: left;
  cursor: pointer;
  margin: 0.9rem 0.75rem 0.25rem;
  color: var(--ec-on-second-muted);
  font-size: 0.68rem;
  font-weight: 600;
  letter-spacing: 0.06em;
  text-transform: uppercase;
  opacity: 0.75;
}

.section:hover {
  opacity: 1;
}

/* a row of the menu: the link, and a pin button that shows on hover or keyboard focus */
.nav-row {
  position: relative;
  display: grid;
}

.pin {
  position: absolute;
  top: 50%;
  right: 0.35rem;
  transform: translateY(-50%);
  display: grid;
  place-items: center;
  width: 1.75rem;
  height: 1.75rem;
  border: 0;
  border-radius: var(--ec-radius-sm);
  background: var(--ec-second-raised);
  color: var(--ec-on-second-muted);
  cursor: pointer;
  opacity: 0;
}

.nav-row:hover .pin,
.pin:focus-visible {
  opacity: 1;
}

.pin:hover {
  color: var(--ec-on-second);
}

@media (hover: none) {
  .pin {
    display: none;
  }
}

.pinned-head {
  cursor: default;
}

.caret {
  font-size: 0.85rem;
  letter-spacing: 0;
}

.section.first {
  margin-top: 0.25rem;
}

/* folded: a line between sections */
.collapsed .section {
  height: 0;
  margin: 0.4rem 0.5rem;
  overflow: hidden;
  border-top: 1px solid var(--ec-second-line);
  font-size: 0;
}

.collapsed .label {
  display: none;
}

.collapsed .nav-item {
  justify-content: center;
  padding-left: 0;
  padding-right: 0;
}

/* the fold button sits at the foot of the menu, set off by a line */
.fold {
  margin-top: auto;
  padding-top: 0.75rem;
  border: 0;
  border-top: 1px solid var(--ec-second-line);
  border-radius: 0;
  background: none;
  font: inherit;
  font-size: 0.9rem;
  cursor: pointer;
}

.fold:hover {
  background: none;
}

.nav-item {
  position: relative;
  display: flex;
  align-items: center;
  gap: 0.65rem;
  font-size: 0.9rem;
  padding: 0.55rem 0.75rem;
  border-radius: var(--ec-radius-sm);
  color: var(--ec-on-second-muted);
  text-decoration: none;
}

.nav-item:hover {
  background: var(--ec-second-raised);
  color: var(--ec-on-second);
}

/* the loud accent marks where you are */
.nav-item.active {
  background: var(--ec-second-raised);
  color: var(--ec-on-second);
  font-weight: 600;
}

.nav-item.active::before {
  content: "";
  position: absolute;
  left: -0.75rem;
  top: 0.45rem;
  bottom: 0.45rem;
  width: 3px;
  border-radius: 0 3px 3px 0;
  background: var(--ec-loud);
}

.nav-item.active svg {
  color: var(--ec-loud);
}

.content {
  padding: 1.5rem clamp(16px, 3vw, 2rem);
  min-width: 0;
  min-height: 0;
  overflow-y: auto;
}

/* the menu and the page scroll without a visible bar (wheel, touch and keys still scroll) */
.sidebar,
.content {
  scrollbar-width: none;
}
.sidebar::-webkit-scrollbar,
.content::-webkit-scrollbar {
  display: none;
}

.content.fill {
  box-sizing: border-box;
  display: flex;
  flex-direction: column;
  gap: 1rem;
  overflow: hidden;
}

/* shown on phones only */
.menu-button,
.bar,
.scrim {
  display: none;
}

.menu-button {
  flex: none;
  place-items: center;
  width: 2.75rem;
  height: 2.75rem;
  border: 0;
  background: none;
  color: var(--ec-on-second);
  cursor: pointer;
}

/* phones: the menu is a drawer from the left, the first items a bar at the foot */
@media (max-width: 767px) {
  .who,
  .brand {
    display: none;
  }

  .menu-button {
    display: grid;
  }

  .body,
  .body.collapsed {
    grid-template-columns: minmax(0, 1fr);
    grid-template-rows: minmax(0, 1fr) auto;
  }

  .sidebar {
    position: fixed;
    z-index: 30;
    top: var(--ec-topbar-height);
    bottom: 0;
    left: 0;
    width: min(18rem, 85vw);
    transform: translateX(-100%);
    transition: transform 0.18s ease;
  }

  .sidebar.open {
    transform: none;
    box-shadow: var(--ec-shadow);
  }

  .scrim {
    display: block;
    position: fixed;
    z-index: 29;
    inset: var(--ec-topbar-height) 0 0 0;
    background: rgb(0 0 0 / 35%);
  }

  /* the drawer is always the full menu: labelled, headed, no fold button */
  .collapsed .label {
    display: inline;
  }

  .collapsed .section {
    height: auto;
    margin: 0.9rem 0.75rem 0.25rem;
    border: 0;
    font-size: 0.68rem;
  }

  .collapsed .nav-item {
    justify-content: flex-start;
    padding: 0.55rem 0.75rem;
  }

  .fold {
    display: none;
  }

  .content {
    grid-row: 1;
  }

  .bar {
    grid-row: 2;
    display: flex;
    justify-content: space-around;
    padding: 0.25rem 0.25rem calc(0.25rem + env(safe-area-inset-bottom));
    background: var(--ec-second);
    border-top: 1px solid var(--ec-second-line);
  }

  .bar-item {
    flex: 1;
    min-width: 0;
    min-height: 2.9rem;
    display: grid;
    justify-items: center;
    align-content: center;
    gap: 0.15rem;
    padding: 0.2rem;
    border: 0;
    background: none;
    color: var(--ec-on-second-muted);
    font: inherit;
    font-size: 0.68rem;
    text-decoration: none;
    cursor: pointer;
  }

  .bar-item span {
    max-width: 100%;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  .bar-item.active {
    color: var(--ec-on-second);
    font-weight: 600;
  }

  .bar-item.active svg {
    color: var(--ec-loud);
  }
}

.viewing {
  flex: none;
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 0.75rem;
  padding: 0.4rem 1rem;
  background: #f59e0b;
  color: #1f1300;
  font-size: 0.875rem;
}
.viewing .end {
  font: inherit;
  font-weight: 600;
  padding: 0.15rem 0.6rem;
  border: 1px solid rgb(31 19 0 / 35%);
  border-radius: 6px;
  background: rgb(255 255 255 / 25%);
  color: inherit;
  cursor: pointer;
}
</style>
