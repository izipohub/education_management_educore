import { mount } from "@vue/test-utils";
import { describe, expect, it } from "vitest";
import type { Lifecycle } from "@/modules/records/api";
import LifecyclePanel from "@/modules/records/LifecyclePanel.vue";

const life = (over: Partial<Lifecycle> = {}): Lifecycle => ({
  status: "On hold",
  stages: [
    { key: "applied", label: "Applied", state: "done", date: "2024-09-01", detail: null },
    { key: "admitted", label: "Admitted", state: "done", date: "2025-01-10", detail: "BSc Computer Science" },
    { key: "year-1", label: "Year 1", state: "done", date: "2025-01-20", detail: "2025 · 6 of 6 passed" },
    { key: "year-2", label: "Year 2", state: "blocked", date: "2026-01-20", detail: "2026" },
    { key: "year-3", label: "Year 3", state: "upcoming", date: null, detail: null },
    { key: "completion", label: "Completion", state: "upcoming", date: null, detail: "120 of 360 credits" },
  ],
  next_step: { title: "Registry hold to lift", tone: "block", office: "Registry", detail: "Certified results missing" },
  blockers: [],
  ...over,
});

describe("the student lifecycle panel", () => {
  it("shows the next step, the office and every stage in order", () => {
    const w = mount(LifecyclePanel, { props: { lifecycle: life(), alerts: [] } });
    expect(w.find(".step").classes()).toContain("tone-block");
    expect(w.find(".step").text()).toContain("Blocked");
    expect(w.find(".step").text()).toContain("Registry hold to lift");
    expect(w.find(".office").text()).toContain("Registry");
    expect(w.findAll(".track li").map((li) => li.find(".stage-label").text().split(" (")[0])).toEqual([
      "Applied", "Admitted", "Year 1", "Year 2", "Year 3", "Completion",
    ]);
    expect(w.find(".s-blocked").text()).toContain("Year 2");
  });

  it("lists several registration blockers and leaves out alerts the step already says", () => {
    const w = mount(LifecyclePanel, {
      props: {
        lifecycle: life({ next_step: { title: "Not cleared to register for 2027", tone: "block", office: null, detail: "A; B" }, blockers: ["A", "B"] }),
        alerts: ["Registry hold: Certified results missing", "Attendance below the required minimum: CMP1511"],
      },
    });
    expect(w.findAll(".blockers li").map((li) => li.text())).toEqual(["A", "B"]);
    expect(w.find(".office").exists()).toBe(false);
    expect(w.find(".others").text()).toContain("Action required");
    expect(w.findAll(".others li")).toHaveLength(2);

    const same = mount(LifecyclePanel, { props: { lifecycle: life(), alerts: ["Registry hold: Certified results missing"] } });
    expect(same.find(".others").exists()).toBe(false);
  });
});
