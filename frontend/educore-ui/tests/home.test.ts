import { describe, expect, it } from "vitest";
import type { WorkItem } from "@/modules/home/api";
import { OTHER, areaOf, daysUntil, groupNote, groupWork, waitLabel, whenLabel } from "@/modules/home/work";

const item = (label: string, path: string, count = 1, urgent = false): WorkItem => ({ label, count, to: { path }, urgent });

describe("the home's Needs you list", () => {
  it("puts each queue under the part of the job its screen belongs to", () => {
    expect(areaOf("/marks")).toBe("Teaching");
    expect(areaOf("/approvals")).toBe("Department");
    expect(areaOf("/registrations")).toBe("Registry");
    expect(areaOf("/discipline/CASE-1")).toBe("Student affairs");
    expect(areaOf("/somewhere-new")).toBe(OTHER);
    // a prefix of another screen's address is not that screen
    expect(areaOf("/marksheet")).toBe(OTHER);
  });

  it("gives a person with two positions one block for each", () => {
    const groups = groupWork([
      item("Marks pending moderation", "/approvals", 11),
      item("Assessment plans pending approval", "/approvals", 4),
      item("Class registers outstanding", "/attendance", 3),
    ]);
    expect(groups.map((g) => g.area)).toEqual(["Department", "Teaching"]);
    expect(groups[0]!.total).toBe(15);
    expect(groupNote(groups[0]!)).toBe("15 items");
  });

  it("puts what is late first, and leaves out queues with nothing in them", () => {
    const groups = groupWork([
      item("Transcript requests pending issue", "/transcripts", 14),
      item("Student enquiries pending response", "/enquiries", 23),
      item("Student enquiries overdue", "/enquiries", 6, true),
      item("Graduation candidates pending confirmation", "/graduation", 0),
    ]);
    expect(groups.map((g) => g.area)).toEqual(["Student enquiries", "Registry"]);
    expect(groups[0]!.items[0]!.label).toBe("Student enquiries overdue");
    expect(groupNote(groups[0]!)).toBe("29 items, 6 overdue");
    expect(groupNote(groupWork([item("One", "/claims")])[0]!)).toBe("1 item");
  });

  it("says how far off a date is", () => {
    expect(daysUntil("2027-01-23", "2027-01-19")).toBe(4);
    expect(whenLabel("2027-01-19", "2027-01-19")).toBe("Today");
    expect(whenLabel("2027-01-20 09:00:00", "2027-01-19")).toBe("Tomorrow");
    expect(whenLabel("2027-01-23", "2027-01-19")).toBe("In 4 days");
    expect(whenLabel("2027-01-30", "2027-01-19")).toMatch(/30 Jan/);
  });
});

describe("how long a queue has waited", () => {
  const q = (extra: Partial<WorkItem>): WorkItem => ({ ...item("Enquiries", "/enquiries", 3), ...extra });
  it("gives the due date first, else the oldest item's age", () => {
    expect(waitLabel(q({ due: "2027-01-23", since: "2027-01-02" }), "2027-01-19")).toBe("Due in 4 days");
    expect(waitLabel(q({ due: "2027-01-19" }), "2027-01-19")).toBe("Due today");
    expect(waitLabel(q({ due: "2027-01-12" }), "2027-01-19")).toMatch(/^Overdue since .*12 Jan/);
    expect(waitLabel(q({ since: "2027-01-18" }), "2027-01-19")).toBe("Oldest item: 1 day");
    expect(waitLabel(q({ since: "2027-01-19" }), "2027-01-19")).toBe("Received today");
    expect(waitLabel(q({}), "2027-01-19")).toBeNull();
  });
});

describe("the Needs you panel", async () => {
  const { mount } = await import("@vue/test-utils");
  const NeedsYou = (await import("@/modules/home/NeedsYou.vue")).default;
  const stubs = { RouterLink: { props: ["to"], template: "<a><slot /></a>" } };

  it("heads each part of the job when there is more than one, late items first and flagged", () => {
    const w = mount(NeedsYou, {
      props: { today: "2027-01-19", items: [item("Marks pending moderation", "/approvals", 11), item("Class registers outstanding", "/attendance", 3, true)] },
      global: { stubs },
    });
    expect(w.findAll("h3").map((h) => h.text())).toEqual(["Teaching", "Department"]);
    expect(w.text()).toContain("Overdue");
    expect(w.text()).toContain("14 pending");
  });

  it("shows no headings for one part of the job, and says so when nothing waits", () => {
    const one = mount(NeedsYou, { props: { today: "2027-01-19", items: [{ ...item("Transcript requests pending issue", "/transcripts", 2), since: "2027-01-14" }] }, global: { stubs } });
    expect(one.findAll("h3")).toHaveLength(0);
    expect(one.text()).toContain("Oldest item: 5 days");
    const none = mount(NeedsYou, { props: { today: "2027-01-19", items: [] }, global: { stubs } });
    expect(none.text()).toContain("No pending items");
  });
});
