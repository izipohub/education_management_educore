# OneRoster

EduCore exchanges rosters and marks with learning platforms (Canvas, Brightspace, Moodle, Blackboard and others)
in **OneRoster 1.1 CSV**. ICT uses **Integrations → OneRoster**. Code: `educore/learning/oneroster.py`.

## Export (EduCore → platform)

A bulk zip for one academic year with:
- `manifest.csv`
- `orgs.csv`: the university (`university`) and each campus
- `academicSessions.csv`: the year and its terms
- `courses.csv`, `classes.csv` (EduCore classes) and `users.csv` (students and their lecturers)
- `enrollments.csv`
- `categories.csv`, `lineItems.csv` and `results.csv`: each class's final mark, from **published** results only

Identifiers are EduCore's own: the student number, the staff number (or the Instructor), the class name and the
course code. They match what Moodle receives from EduCore's own sync. Text that a spreadsheet would run as a
formula is written with a leading apostrophe.

## Results in (platform → EduCore)

Connect the platform first under **Connected systems**, with "Sends marks to EduCore" switched on. Then choose its
OneRoster export (a zip with `results.csv`, and `lineItems.csv` for titles and maximum scores). Each result becomes
a mark from that system. A later file updates a mark instead of adding it twice. Results for students or classes
that are not in EduCore are skipped and counted.

The lecturer links a gradebook assessment to the platform's line item (its `sourcedId`) and chooses **Bring in
marks** to check and save, as for KodeBook. Platform marks are evidence and become results only through the
gradebook's moderation and approval.
