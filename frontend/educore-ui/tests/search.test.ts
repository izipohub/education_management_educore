import { describe, expect, it } from "vitest";
import { asksForStudent, matchScreens } from "@/core/search/search";

const screens = [
  { label: "Examinations", to: "/examinations", section: "Examinations" },
  { label: "Examination timetable", to: "/examination-timetable", section: "Examinations" },
  { label: "Timetable", to: "/timetable", section: "Academic" },
  { label: "Student payments", to: "/student-payments", section: "Finance" },
  { label: "Students", to: "/students", section: "Academic" },
  { label: "Students", to: "/students", section: "Academic" },
];

describe("the top bar's search", () => {
  it("finds screens by the start of each word typed", () => {
    expect(matchScreens(screens, "exam tim").map((s) => s.to)).toEqual(["/examination-timetable"]);
    expect(matchScreens(screens, "pay").map((s) => s.label)).toEqual(["Student payments"]);
    expect(matchScreens(screens, "finance").map((s) => s.label)).toEqual(["Student payments"]);
    expect(matchScreens(screens, "   ")).toEqual([]);
  });

  it("puts a name that starts with the query first, and lists a screen once", () => {
    expect(matchScreens(screens, "timetable").map((s) => s.label)).toEqual(["Timetable", "Examination timetable"]);
    expect(matchScreens(screens, "stud").map((s) => s.label)).toEqual(["Students", "Student payments"]);
  });

  it("asks for students only once there is enough to go on", () => {
    expect(asksForStudent("ab")).toBe(false);
    expect(asksForStudent("Joh")).toBe(true);
    expect(asksForStudent("224")).toBe(true);
  });
});
