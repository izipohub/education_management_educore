import { describe, expect, it } from "vitest";
import { type Rules, finalOf, workOut, workOutSitting, workOutSupplementary } from "@/modules/examinations/api";

/** the rules the server works out results with (educore.academics.results); these mirror its tests */
const rules = (over: Partial<Rules> = {}): Rules => ({
  ca_weight: 50,
  exam_admission_ca: 40,
  exam_subminimum: 0,
  rounding: "Half up",
  min_attendance: 0,
  attendance_bars_exam: 0,
  pass_mark: 50,
  supplementary_from: 45,
  supplementary_cap: 50,
  supplementary_after_special: 1,
  remark_days: 10,
  ca_close_days: 3,
  supp_moderation: 1,
  award_measure: "Average mark",
  award_years: "All years",
  award_counts_fails: 0,
  award_bands: [],
  grade_points: [],
  recognition_cap: 50,
  probation_share: 50,
  grading_scale: null,
  students_see_scores: 1,
  bands: [
    { grade: "A", from: 80 },
    { grade: "B", from: 70 },
    { grade: "C", from: 60 },
    { grade: "D", from: 50 },
    { grade: "E", from: 0 },
  ],
  ...over,
});

describe("finalOf", () => {
  it("rounds half up by default, so 44.5 is 45", () => {
    expect(finalOf(45, 44, rules())).toBe(45);
    expect(finalOf(45, 20, rules())).toBe(33);
  });
  it("rounds half to even when the university does", () => {
    expect(finalOf(45, 44, rules({ rounding: "Half to even" }))).toBe(44);
    expect(finalOf(45, 46, rules({ rounding: "Half to even" }))).toBe(46);
  });
  it("keeps one decimal when the university does", () => {
    expect(finalOf(45, 44, rules({ rounding: "One decimal" }))).toBe(44.5);
  });
  it("weights CA and examination by the CA weight", () => {
    expect(finalOf(90, 35, rules({ ca_weight: 30 }))).toBe(52);
  });
});

describe("workOut", () => {
  it("does not admit a student below the admission CA", () => {
    expect(workOut({ ca_mark: 30, exam_mark: 80, absent: 0 }, rules()).result).toBe("Not admitted");
  });
  it("follows the admission decided when the CA closed", () => {
    expect(workOut({ ca_mark: 30, exam_mark: 80, absent: 0, admission: "Admitted" }, rules()).result).toBe("Pass");
    expect(workOut({ ca_mark: 70, exam_mark: 80, absent: 0, admission: "Not admitted" }, rules()).result).toBe("Not admitted");
  });
  it("bands the final mark into pass, supplementary and fail", () => {
    expect(workOut({ ca_mark: 60, exam_mark: 60, absent: 0 }, rules())).toEqual({ final_mark: 60, grade: "C", result: "Pass" });
    expect(workOut({ ca_mark: 50, exam_mark: 42, absent: 0 }, rules()).result).toBe("Supplementary");
    expect(workOut({ ca_mark: 45, exam_mark: 20, absent: 0 }, rules())).toEqual({ final_mark: 33, grade: "E", result: "Fail" });
    expect(workOut({ ca_mark: 60, exam_mark: null, absent: 1 }, rules()).result).toBe("Absent");
  });
  it("holds a final mark below the pass mark when the examination is under the sub-minimum", () => {
    const r = rules({ exam_subminimum: 40 });
    expect(workOut({ ca_mark: 80, exam_mark: 30, absent: 0 }, r)).toEqual({ final_mark: 49, grade: "E", result: "Supplementary" });
    expect(workOut({ ca_mark: 40, exam_mark: 20, absent: 0 }, r).result).toBe("Fail");
    expect(workOut({ ca_mark: 60, exam_mark: 40, absent: 0 }, r).result).toBe("Pass");
  });
  it("works out a CA-only module without an examination", () => {
    const r = rules({ ca_weight: 100 });
    expect(workOut({ ca_mark: 49.5, exam_mark: null, absent: 0 }, r)).toEqual({ final_mark: 50, grade: "D", result: "Pass" });
    expect(workOut({ ca_mark: 30, exam_mark: null, absent: 0 }, r).result).toBe("Fail");
  });
  it("works out an examination-only module without a CA or admission", () => {
    expect(workOut({ ca_mark: null, exam_mark: 60, absent: 0 }, rules({ ca_weight: 0 })).result).toBe("Pass");
  });
});

describe("the second sitting", () => {
  it("caps a supplementary pass", () => {
    expect(workOutSupplementary({ ca_mark: 60, supp_exam_mark: 70 }, rules())).toEqual({ final_mark: 50, grade: "D", result: "Pass" });
  });
  it("fails a supplementary under the sub-minimum", () => {
    expect(workOutSupplementary({ ca_mark: 80, supp_exam_mark: 30 }, rules({ exam_subminimum: 40 })).result).toBe("Fail");
  });
  it("counts a special examination in full", () => {
    expect(workOutSitting({ ca_mark: 60, supp_exam_mark: 70, sitting: "Special" }, rules())).toEqual({ final_mark: 65, grade: "C", result: "Pass" });
  });
});
