/**
 * Status tags: one short label and one colour per stored value, the same on every screen. The server keeps its
 * full values (workflow states and stored values); a tag shows one word where it can, and the sentence beside it
 * says the rest.
 */

export type Severity = "success" | "info" | "warn" | "danger" | "secondary" | "contrast";
export type StatusKind = "application" | "offer" | "eligibility" | "registration" | "document" | "fee" | "standing" | "period" | "class" | "marks" | "result" | "completion" | "change" | "request" | "lecturer" | "sponsorship" | "waiver" | "refund" | "transcript" | "exam" | "workload" | "plan" | "service" | "discipline" | "research" | "curriculum" | "accreditation" | "calendar" | "meeting" | "policy" | "leave" | "detail" | "payroll" | "adjustment" | "salaryChange" | "attendance" | "purchase" | "booking" | "fault" | "payment" | "amendment" | "recognition" | "delivery";

type Entry = [label: string, severity: Severity];

const TAGS: Record<StatusKind, Record<string, Entry>> = {
  application: {
    Draft: ["Draft", "secondary"],
    Applied: ["Submitted", "info"],
    Approved: ["Offered", "success"],
    Rejected: ["Unsuccessful", "danger"],
    Declined: ["Declined", "secondary"],
    Lapsed: ["Lapsed", "secondary"],
    Admitted: ["Admitted", "success"],
  },
  offer: {
    "Awaiting response": ["Pending", "warn"],
    Accepted: ["Accepted", "success"],
    Declined: ["Declined", "danger"],
    Lapsed: ["Lapsed", "secondary"],
  },
  eligibility: {
    "Meets requirements": ["Eligible", "success"],
    "Does not meet requirements": ["Not eligible", "danger"],
    "Needs review": ["Review", "warn"],
  },
  registration: {
    Draft: ["Draft", "secondary"],
    Submitted: ["Submitted", "info"],
    Returned: ["Returned", "warn"],
    Approved: ["Approved", "success"],
  },
  document: {
    Pending: ["Pending", "secondary"],
    Verified: ["Verified", "success"],
    Rejected: ["Rejected", "danger"],
  },
  fee: {
    Unpaid: ["Unpaid", "warn"],
    Paid: ["Paid", "success"],
    Waived: ["Waived", "success"],
    "Not required": ["Not required", "secondary"],
  },
  standing: {
    "Good standing": ["Good standing", "success"],
    Probation: ["Probation", "warn"],
    "On hold": ["On hold", "danger"],
    Excluded: ["Excluded", "danger"],
  },
  marks: {
    "Not started": ["Not started", "secondary"],
    Draft: ["With lecturer", "secondary"],
    Submitted: ["To moderate", "info"],
    Moderated: ["To approve", "info"],
    Approved: ["Approved", "success"],
    Published: ["Published", "success"],
  },
  result: {
    Pass: ["Pass", "success"],
    Supplementary: ["Supplementary", "warn"],
    Fail: ["Fail", "danger"],
    "Not admitted": ["Not admitted", "danger"],
    Absent: ["Absent", "warn"],
  },
  request: {
    Submitted: ["With the Registry", "info"],
    Approved: ["Approved", "success"],
    Declined: ["Declined", "danger"],
  },
  change: {
    Submitted: ["With faculty", "info"],
    Approved: ["Approved", "success"],
    Declined: ["Declined", "danger"],
  },
  completion: {
    Eligible: ["Eligible", "info"],
    "Not yet": ["Not yet", "secondary"],
    Completed: ["Completed", "success"],
  },
  class: {
    ready: ["Ready", "success"],
    "no-lecturer": ["No lecturer", "warn"],
    "to-update": ["List out of date", "warn"],
    "no-class": ["No class yet", "secondary"],
  },
  exam: {
    Draft: ["Draft", "secondary"],
    Published: ["Published", "success"],
  },
  transcript: {
    Requested: ["Requested", "info"],
    Issued: ["Issued", "success"],
    Declined: ["Declined", "danger"],
  },
  waiver: {
    Requested: ["Waiting for the Bursar", "warn"],
    Approved: ["Approved", "success"],
    Rejected: ["Rejected", "danger"],
    Withdrawn: ["Withdrawn", "secondary"],
  },
  refund: {
    Requested: ["Waiting for the Bursar", "warn"],
    Approved: ["To pay", "info"],
    Paid: ["Paid", "success"],
    Rejected: ["Rejected", "danger"],
  },
  sponsorship: {
    "Waiting for approval": ["Waiting for approval", "warn"],
    Recorded: ["Recorded", "info"],
    Invoiced: ["Invoiced", "success"],
    "Nothing to invoice": ["Nothing to invoice", "secondary"],
    Withdrawn: ["Withdrawn", "secondary"],
  },
  discipline: {
    Reported: ["Reported", "info"],
    Investigating: ["Investigating", "warn"],
    Notified: ["Waiting for the student", "warn"],
    Hearing: ["Hearing", "warn"],
    Decided: ["Decided", "success"],
    Appealed: ["Appealed", "warn"],
    Closed: ["Closed", "secondary"],
    Dismissed: ["Dismissed", "secondary"],
  },
  research: {
    Proposal: ["Proposal", "info"],
    "In progress": ["In progress", "info"],
    Submitted: ["Submitted", "warn"],
    "Under examination": ["Examination", "warn"],
    Corrections: ["Corrections", "warn"],
    "Final copy due": ["Final copy due", "warn"],
    Completed: ["Completed", "success"],
    Withdrawn: ["Withdrawn", "secondary"],
    "Not passed": ["Not passed", "danger"],
  },
  service: {
    Submitted: ["Submitted", "info"],
    "In progress": ["In progress", "warn"],
    Resolved: ["Resolved", "success"],
    Declined: ["Declined", "danger"],
    Withdrawn: ["Withdrawn", "secondary"],
  },
  accreditation: {
    "In force": ["In force", "success"],
    Ending: ["Ending", "warn"],
    Lapsed: ["Lapsed", "danger"],
    None: ["Not recorded", "secondary"],
  },
  curriculum: {
    Draft: ["Draft", "secondary"],
    Submitted: ["To approve", "warn"],
    Returned: ["Returned", "warn"],
    Recommended: ["Recommended", "info"],
    Approved: ["Approved", "success"],
    Superseded: ["Superseded", "secondary"],
  },
  recognition: {
    Requested: ["To approve", "warn"],
    Approved: ["Approved", "success"],
    Rejected: ["Rejected", "danger"],
  },
  amendment: {
    Requested: ["With department", "warn"],
    Recommended: ["With board", "info"],
    Approved: ["Approved", "success"],
    Rejected: ["Rejected", "danger"],
  },
  plan: {
    Proposed: ["To approve", "warn"],
    Approved: ["Approved", "success"],
  },
  workload: {
    Over: ["Over", "warn"],
    Within: ["Within", "success"],
    Light: ["Light", "info"],
    None: ["Not allocated", "secondary"],
  },
  lecturer: {
    Ready: ["Ready", "success"],
    Incomplete: ["Incomplete", "warn"],
    Left: ["Left", "secondary"],
  },
  calendar: {
    Holiday: ["Holiday", "warn"],
    Teaching: ["Teaching", "info"],
    Registration: ["Registration", "success"],
    Examinations: ["Examinations", "contrast"],
    Graduation: ["Graduation", "success"],
    Meeting: ["Meeting", "secondary"],
    Other: ["University", "secondary"],
  },
  meeting: {
    Scheduled: ["Scheduled", "info"],
    Held: ["Held", "success"],
    Cancelled: ["Cancelled", "secondary"],
  },
  leave: {
    Open: ["Waiting", "warn"],
    Approved: ["Approved", "success"],
    Rejected: ["Not approved", "danger"],
    Cancelled: ["Withdrawn", "secondary"],
  },
  purchase: {
    "With budget holder": ["With budget holder", "warn"],
    "With Bursar": ["With Bursar", "warn"],
    Approved: ["Approved", "info"],
    Ordered: ["Ordered", "info"],
    Received: ["Received", "success"],
    Returned: ["Returned to change", "warn"],
    "Not approved": ["Not approved", "danger"],
    Withdrawn: ["Withdrawn", "secondary"],
    Closed: ["Closed", "secondary"],
    "Over budget": ["Over budget", "danger"],
  },
  booking: {
    Waiting: ["Waiting for approval", "warn"],
    Confirmed: ["Confirmed", "success"],
    "Not approved": ["Not approved", "danger"],
    Cancelled: ["Cancelled", "secondary"],
    Out: ["Handed out", "info"],
    Returned: ["Returned", "secondary"],
    Overdue: ["Not returned", "danger"],
  },
  payment: {
    Started: ["Waiting for DPO", "info"],
    Paid: ["Paid", "success"],
    "Not paid": ["Declined", "danger"],
    Cancelled: ["Cancelled", "secondary"],
    Expired: ["Expired", "secondary"],
    Test: ["Test, not booked", "warn"],
    "Needs attention": ["Needs attention", "warn"],
    Closed: ["Closed", "secondary"],
  },
  fault: {
    Reported: ["Reported", "warn"],
    Assigned: ["Being fixed", "info"],
    "On hold": ["On hold", "warn"],
    Done: ["Fixed", "success"],
    Withdrawn: ["Withdrawn", "secondary"],
    Overdue: ["Overdue", "danger"],
    Urgent: ["Urgent", "danger"],
    High: ["High", "warn"],
    Normal: ["Normal", "secondary"],
    Low: ["Low", "secondary"],
  },
  attendance: {
    Late: ["Late", "warn"],
    "Left early": ["Left early", "warn"],
    "No check-out": ["No check-out", "warn"],
    Absent: ["Absent", "danger"],
    Excused: ["Excused", "success"],
    "Not excused": ["Not excused", "danger"],
    "Unpaid leave": ["Unpaid leave", "danger"],
  },
  delivery: {
    Pending: ["Trying again", "warn"],
    Sent: ["Received", "success"],
    Failed: ["Not received", "danger"],
  },
  payroll: {
    Draft: ["Draft", "secondary"],
    Submitted: ["Awaiting approval", "warn"],
    Approved: ["Approved", "success"],
    Returned: ["Returned", "danger"],
  },
  salaryChange: {
    Pending: ["Waiting for approval", "warn"],
    Approved: ["Approved", "success"],
    Declined: ["Declined", "danger"],
    Withdrawn: ["Withdrawn", "secondary"],
  },
  adjustment: {
    Pending: ["Waiting for next payroll", "warn"],
    "In payroll": ["In a payroll", "info"],
    Paid: ["Paid", "success"],
    Cancelled: ["Cancelled", "secondary"],
  },
  detail: {
    Requested: ["With HR", "warn"],
    Approved: ["Made", "success"],
    Rejected: ["Not made", "danger"],
    Withdrawn: ["Withdrawn", "secondary"],
  },
  policy: {
    Active: ["In force", "success"],
    Withdrawn: ["Withdrawn", "secondary"],
    Due: ["Review due", "warn"],
    Overdue: ["Review overdue", "danger"],
  },
  period: {
    upcoming: ["Opens soon", "secondary"],
    open: ["Open", "success"],
    late: ["Late", "warn"],
    closed: ["Closed", "secondary"],
  },
};

const EMPTY: Partial<Record<StatusKind, Entry>> = { eligibility: ["Not assessed", "secondary"], plan: ["Draft", "secondary"] };

export function statusTag(kind: StatusKind, value: string | null | undefined): { label: string; severity: Severity } {
  const entry = (value && TAGS[kind][value]) || (!value && EMPTY[kind]) || [value ?? "", "secondary"];
  return { label: entry[0], severity: entry[1] };
}

export const applicationLabel = (status: string | null | undefined) => statusTag("application", status).label;
export const offerLabel = (status: string | null | undefined) => statusTag("offer", status).label;
export const eligibilityLabel = (value: string | null | undefined) => statusTag("eligibility", value).label;
