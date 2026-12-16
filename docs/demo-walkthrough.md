# Presenting EduCore: the demo site and a walkthrough

A route through EduCore for a 30 to 40 minute presentation to a prospective institution, following one academic
year from application to graduation, each step shown by the person who does it. Each step has a browser test in
`frontend/educore-ui/e2e` that shows the same screens; rehearse the route once on the loaded site.

## Load a demo site with presentation-scale data

The standard demo (README) keeps a small, exact data set for the tests: six enrolled students. For a presentation,
load the showcase on top of it, which adds about two hundred more 2026 students across the three campuses, their
fees paid in full, in part or not yet through the year, and a fuller 2027 application round:

```
bench --site demo.localhost execute educore.setup.demo.create_demo_university
bench --site demo.localhost execute educore.access.demo_users.create
bench --site demo.localhost execute educore.access.test_users.create
bench --site demo.localhost execute educore.setup.demo_students.create --kwargs "{'showcase': True}"
```

Use a separate site (any `*.localhost` name) rather than the one the tests run on: the tests count the standard
demo's records. The showcase students are captured, approved and enrolled the way the registry does it, so the
course groups, class registers, mark sheets and invoices made after them include them. They have no logins; sign
in as the standard demo's people below. Logins are `<position>@educore.localhost` (campus-scoped ones end in
`.whk`, `.osh` or `.kmp`); the password is in the local `CREDS.md`.

Load the demo within a day or two of presenting: the staff check-in demo fills the working days from last Monday
to the day it is loaded, so days after that show as absent until people check in.

## The walkthrough

1. **The public intake** (signed out, `/apply`): the open intake, programmes with entry requirements, an
   applicant's draft application.
2. **Admissions** (`admissions-officer.osh`, then `registrar`): a campus officer sees their own campus's
   applications and decisions; the registrar sees every campus, and an offering that is full refuses another
   offer. Type in a paper application to show the registry route.
3. **Offers and enrolment** (`offer.applicant`, `registry-officer.whk`): the applicant's offer letter with its
   conditions and deadline; the registry enrols only once the offer is accepted.
4. **Registration** (`student1.whk`, `student1.kmp`, `faculty-officer.fst.osh`): a paid-up student registers for
   the year's courses; one who owes fees sees what blocks them; the faculty officer decides course changes.
5. **Fees and sponsors** (`student-fees-officer`, `financial-aid-officer`, `bursar`): student payments and a
   deposit waiting to be assigned; what each sponsor was invoiced and owes; online payment, off until DPO is set up.
6. **Teaching** (`lecturer.accf.kmp`): a module's students, the class register and who is below the attendance
   minimum, the gradebook with the continuous assessment worked out.
7. **Examinations** (`lecturer.comp.osh`, `dean.fst`, `registrar`): marks entered and results worked out;
   moderation, where nobody moderates their own work; the registrar publishes.
8. **The student's view** (`student1.whk`): their programme, courses, timetable, fees, results, transcript
   request and statement.
9. **Management** (`vice-chancellor`, then `campus-director.osh`): every campus side by side for enrolment,
   results, fees and staff; a campus director sees their campus only. With the showcase loaded these figures are
   at a realistic scale.
10. **Staff** (`hr-manager`, `head-of-department.comp`, `cashier.kmp`, `campus-director.whk`): leave applied for and
    approved, staff check-in on campus or away with a reason, and the line manager deciding a flagged day.
11. **Graduation and returns** (`registrar`, `quality-assurance-officer`): progress towards completing each
    programme, and the NQA return made from the records.

## Not in the demo yet

- Sign-in with Microsoft 365 or Google Workspace (committed, not built).
- Online payments, SMS and the assistant are built but switched off until the institution's own DPO, Twilio and
  assistant accounts are connected.
- The NSFAF, NTA and NQA returns' columns are still to be checked against those bodies' current templates.
- There is no 2025 data, so the fees, results and staff dashboards show a dash for last year. The admissions
  dashboard does compare the 2027 round with 2026 at the same date.
