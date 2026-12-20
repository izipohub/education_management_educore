import { http, toApiError } from "@/core/api/client";

/** Links to the PDFs the server makes (educore.api.v1.documents); opened in a new tab, the browser shows or saves them */
const METHOD = "/api/method/educore.api.v1.documents";

export const offerLetterUrl = (application: string) => `${METHOD}.offer_letter?name=${encodeURIComponent(application)}`;
export const academicRecordUrl = (student: string) => `${METHOD}.academic_record?student=${encodeURIComponent(student)}`;
export const awardCertificateUrl = (student: string) => `${METHOD}.award_certificate?student=${encodeURIComponent(student)}`;
export const graduationListUrl = (year: number) => `${METHOD}.ceremony_list?year=${year}`;
/** who prints award certificates and graduation lists (educore.api.v1.documents.CERTIFICATE_ROLES) */
export const CERTIFICATE_ROLES = ["Registrar", "Registry Officer"];
export const sponsorStatementUrl = (sponsor: string, year: string) =>
  `${METHOD}.sponsor_statement?sponsor=${encodeURIComponent(sponsor)}&academic_year=${encodeURIComponent(year)}`;
export const feeStatementUrl = (student: string) => `${METHOD}.fee_statement?student=${encodeURIComponent(student)}`;
/** Student cards are issued and printed with POST (opening a link never prints one): the PDF is downloaded for the
 * card printer. A card printed before needs the reason it is printed again. */
export async function printStudentCards(students: string[], reason?: string) {
  const form = new FormData();
  form.append("students", students.join(","));
  if (reason) form.append("reason", reason);
  try {
    const response = await http.post<Blob>(`${METHOD}.student_cards`, form, { responseType: "blob" });
    const disposition = String(response.headers["content-disposition"] ?? "");
    const name = /filename="?([^";]+)"?/.exec(disposition)?.[1] ?? "Student cards.pdf";
    const url = URL.createObjectURL(response.data);
    const a = document.createElement("a");
    a.href = url;
    a.download = decodeURIComponent(name);
    document.body.appendChild(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 10_000);
  } catch (error) {
    // the error body came back as a blob: read it for the message
    const data = (error as { response?: { data?: unknown } }).response?.data;
    if (data instanceof Blob) {
      try {
        (error as { response: { data: unknown } }).response.data = JSON.parse(await data.text());
      } catch {
        // not JSON: the generic message
      }
    }
    throw toApiError(error);
  }
}
/** who prints student cards (educore.api.v1.documents.CARD_ROLES) */
export const CARD_ROLES = ["Registrar", "Registry Officer"];
export const proofOfRegistrationUrl = (enrollment: string) =>
  `${METHOD}.proof_of_registration?enrollment=${encodeURIComponent(enrollment)}`;
/** the signed-in student's examination permit for a session (educore.api.v1.exam_timetable.permit) */
export const examPermitUrl = (session: string) => `/api/method/educore.api.v1.exam_timetable.permit?session=${encodeURIComponent(session)}`;
