# Events: connecting KodeBook and other systems

EduCore tells connected systems what happens to students and results, and takes marks back from them. ICT connects a
system on **Integrations → Connected systems**. Code: `educore/learning/events.py`.

## EduCore → your system

Each event is a `POST` of JSON to the address ICT entered (https only):

```json
{"event": "student.created", "version": "1", "event_id": "3f9c0d1e2a7b4c5d6e8f", "occurred_at": "2026-12-22T20:30:00+02:00", "data": {...}}
```

Headers: `X-EduCore-Event`, `X-EduCore-Event-Id`, and `X-EduCore-Signature: t=<unix time>,v1=<hex>` where `<hex>` is the
HMAC-SHA256 of `"<t>.<raw body>"` with the system's signing secret. Check the signature, refuse a `t` more than five
minutes old, and drop an `event_id` you have already handled.

Answer with any 2xx. Anything else (or no answer within 15 seconds) is tried again after 1, 5, 30, 120 and 720 minutes;
then the event is listed as not received for ICT to send again.

| Event | `data` |
| --- | --- |
| `student.created` | `student`, `first_name`, `last_name`, `full_name`, `email`, `user` |
| `student.left` | as above, and `left_on` |
| `enrolment.created`, `enrolment.cancelled` | `enrolment`, `student`, `program`, `academic_year`, `offering`, `enrolled_on` |
| `course_enrolment.created`, `course_enrolment.deleted` | `course_enrolment`, `student`, `course`, `enrolment` |
| `results.published` | `mark_sheet`, `class`, `course`, `academic_year`, `sitting` (`first` or `supplementary`), `results`: `student`, `final_mark`, `grade`, `result` |
| `endpoint.test` | empty; sent by ICT's Test button |

ICT chooses which events each system gets. `GET /api/method/educore.api.v1.events.catalogue` lists them.

## Your system → EduCore: marks

ICT switches on **Sends marks to EduCore** and issues the system an API key. Send:

```
POST /api/method/educore.api.v1.events.receive
Authorization: token <api key>:<api secret>
X-EduCore-Signature: t=<unix time>,v1=<hex>     (signed as above, with the signing secret)
Content-Type: application/json

{"event": "assessment.completed", "version": "1", "event_id": "kb-att-00045",
 "data": {"student_id": "EDU-000123", "course_id": "COMP101", "assessment_id": "LAB-001",
          "assessment_title": "Lab 1: loops", "attempt_id": "ATT-00045",
          "score": 85, "maximum_score": 100, "completed_at": "2026-11-20T12:00:00Z"}}
```

`student_id` is the EduCore student number and `course_id` the EduCore course code. A repeated `event_id` is
acknowledged (`"duplicate": true`) and not taken twice.

A mark is evidence, not a result. The lecturer links the assessment in the gradebook to `assessment_id` and chooses
**Bring in marks**. The latest mark for each student is scaled to what the assessment is marked out of. The lecturer
checks and saves it, and it is then moderated and approved like any other score.
