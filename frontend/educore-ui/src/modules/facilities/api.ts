import { get, post } from "@/core/api/client";
import { formatDate } from "@/core/format";

/** Rooms and bookings (educore.api.v1.facilities; educore.facilities) */
const API = "educore.api.v1.facilities";

export const ROOM_ROLES = ["Facilities Manager", "Timetable Officer", "System Manager"];

export type Facility = "educore_projector" | "educore_computers" | "educore_whiteboard" | "educore_air_conditioning" | "educore_accessible";
export const FACILITY_LABELS: Record<Facility, string> = {
  educore_projector: "Projector",
  educore_computers: "Computers",
  educore_whiteboard: "Whiteboard",
  educore_air_conditioning: "Air conditioning",
  educore_accessible: "Wheelchair access",
};

export interface Closure {
  name: string;
  from_date: string;
  to_date: string;
  reason: string;
}
export interface FacilityRoom {
  name?: string;
  room_name: string;
  room_number: string | null;
  seats: number;
  room_type: string;
  disabled: boolean;
  facilities?: string[];
  educore_projector: boolean;
  educore_computers: number;
  educore_whiteboard: boolean;
  educore_air_conditioning: boolean;
  educore_accessible: boolean;
  responsible: string | null;
  responsible_name?: string | null;
  needs_approval: boolean;
  safety_rules: string | null;
  for_hire: boolean;
  hire_rate: number;
  closures?: Closure[];
}
export interface RoomList {
  campuses: string[];
  campus: string | null;
  rooms: FacilityRoom[];
  room_types: string[];
  can_edit: boolean;
  staff: { name: string; employee_name: string }[];
  /** bookings in a room just closed, for the Facilities Manager to move */
  affected?: string[];
}

export const listRooms = (campus?: string | null) => get<RoomList>(`${API}.room_list`, campus ? { campus } : {});
export const saveRoom = (room: FacilityRoom & { campus: string }) => post<RoomList>(`${API}.save_room`, { room: JSON.stringify(room) });
export const closeRoom = (room: string, from_date: string, to_date: string, reason: string) => post<RoomList>(`${API}.close_room`, { room, from_date, to_date, reason });
export const reopenRoom = (closure: string) => post<RoomList>(`${API}.reopen_room`, { closure });

// --- bookings ---------------------------------------------------------------------------------------------

export type Kind = "Room" | "Vehicle" | "Equipment";
export type BookingStatus = "Waiting" | "Confirmed" | "Not approved" | "Cancelled" | "Out" | "Returned";
export interface Booking {
  name: string;
  kind: Kind;
  room: string | null;
  asset: string | null;
  resource_name: string;
  campus: string;
  title: string;
  starts_on: string;
  ends_on: string;
  attendees: number | null;
  status: BookingStatus;
  booked_by: string;
  booker_name: string;
  decision_note: string | null;
  outside: 0 | 1;
  organisation: string | null;
  contact_name: string | null;
  contact_phone: string | null;
  fee: number;
  sales_invoice: string | null;
  destination: string | null;
  driver_name: string | null;
  odometer_out: number | null;
  odometer_in: number | null;
  distance: number | null;
  returned_condition: string | null;
  return_note: string | null;
  overdue: boolean;
  can_decide: boolean;
  can_cancel: boolean;
  can_hand_out: boolean;
  can_take_back: boolean;
}
export interface Bookings {
  mine: Booking[];
  to_decide: Booking[];
  decides: boolean;
  campus: Booking[];
  manages: string[];
  campuses: string[];
  my_campus: string | null;
  facilities: { value: Facility; label: string }[];
  staff: { name: string; employee_name: string }[];
  hire_rooms: { name: string; room_name: string; campus: string; rate: number }[];
}
export interface FreeRoom {
  name: string;
  room_name: string;
  room_number: string | null;
  seats: number;
  room_type: string;
  facilities: string[];
  needs_approval: boolean;
  safety_rules: string | null;
}
export interface FreeAsset {
  name: string;
  asset_name: string;
  category: string;
}
export interface BookingValues {
  kind: Kind;
  room?: string;
  asset?: string;
  title: string;
  starts_on: string;
  ends_on: string;
  attendees?: number | null;
  safety_confirmed?: 0 | 1;
  destination?: string;
  driver?: string | null;
}
export interface HireValues {
  room: string;
  title: string;
  starts_on: string;
  ends_on: string;
  attendees?: number | null;
  organisation: string;
  contact_name: string;
  contact_email?: string;
  contact_phone?: string;
}
export interface PoolAsset {
  name: string;
  asset_name: string;
  asset_category: string;
  vehicle: 0 | 1;
  lendable: 0 | 1;
}

export const getBookings = () => get<Bookings>(`${API}.booking_overview`);
export const findFree = (kind: Kind, campus: string, starts_on: string, ends_on: string, seats = 0, needs: Facility[] = []) =>
  get<(FreeRoom | FreeAsset)[]>(`${API}.free`, { kind, campus, starts_on, ends_on, seats, needs: JSON.stringify(needs) });
export const book = (values: BookingValues) => post<Bookings>(`${API}.book`, { values: JSON.stringify(values) });
export const decideBooking = (name: string, approve: boolean, note?: string) => post<Bookings>(`${API}.decide_booking`, { name, approve: approve ? 1 : 0, note });
export const cancelBooking = (name: string, note?: string) => post<Bookings>(`${API}.cancel_booking`, { name, note });
export const handOut = (name: string, odometer?: number | null) => post<Bookings>(`${API}.hand_out`, { name, odometer });
export const takeBack = (name: string, condition: string, odometer?: number | null, note?: string) => post<Bookings>(`${API}.take_back`, { name, condition, odometer, note });
export const hireOut = (values: HireValues) => post<Bookings>(`${API}.outside_hire`, { values: JSON.stringify(values) });
export const getPool = (campus: string) => get<{ assets: PoolAsset[] }>(`${API}.pool`, { campus });
export const setBookable = (asset: string, flags: { vehicle?: boolean; lendable?: boolean }) =>
  post<{ assets: PoolAsset[] }>(`${API}.set_bookable`, {
    asset,
    ...(flags.vehicle === undefined ? {} : { vehicle: flags.vehicle ? 1 : 0 }),
    ...(flags.lendable === undefined ? {} : { lendable: flags.lendable ? 1 : 0 }),
  });

/** "08-12-2026 17:30 to 18:30", or across days "08-12-2026 07:00 to 09-12-2026 18:00" */
export function when(start: string, end: string): string {
  const [d1, t1 = ""] = start.split(" ");
  const [d2, t2 = ""] = end.split(" ");
  const time = (t: string) => t.slice(0, 5);
  return d1 === d2 ? `${formatDate(d1)} ${time(t1)} to ${time(t2)}` : `${formatDate(d1)} ${time(t1)} to ${formatDate(d2)} ${time(t2)}`;
}

/** half-hour times through the day, for choosing when a booking starts and ends */
export const TIMES = Array.from({ length: 34 }, (_, i) => {
  const minutes = 6 * 60 + i * 30; // 06:00 to 22:30
  return `${String(Math.floor(minutes / 60)).padStart(2, "0")}:${String(minutes % 60).padStart(2, "0")}`;
});

/** the booking's hours to the half hour, as outside hire is charged */
export function hireHours(start: string, end: string): number {
  const ms = new Date(end.replace(" ", "T")).getTime() - new Date(start.replace(" ", "T")).getTime();
  return ms > 0 ? Math.ceil(ms / 1_800_000) / 2 : 0;
}
