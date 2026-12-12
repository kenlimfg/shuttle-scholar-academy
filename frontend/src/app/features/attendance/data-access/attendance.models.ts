import { BillingFrequency, FeeScope, RateUnit } from '../../academy/data-access/catalog.models';
import { ResourceLesson } from '../../planning/data-access/lesson-resource.models';

export enum ParticipationKind {
  Regular = 'regular',
  AdHoc = 'ad_hoc',
  Trial = 'trial',
}

export enum AttendanceStatus {
  Unmarked = 'unmarked',
  Present = 'present',
  Absent = 'absent',
}

export enum BookingStatus {
  Booked = 'booked',
  Moved = 'moved',
}

export interface AttendanceParticipant {
  readonly id: string;
  readonly student_id: string;
  readonly student_name: string;
  readonly billing_frequency: BillingFrequency;
  readonly kind: ParticipationKind;
  readonly participation_type_id: string;
  readonly participation_type_name: string;
  readonly attendance_status: AttendanceStatus;
  readonly attendance_note: string;
  readonly booking_status: BookingStatus;
  readonly included: boolean;
  readonly source_active: boolean;
  readonly operational_added: boolean;
  readonly advance_notice?: boolean;
  readonly paid_rollover?: boolean;
  readonly effective_included: boolean;
  readonly fee_amount_minor: number | null;
  readonly fee_unit: RateUnit;
  readonly fee_scope: FeeScope;
  readonly fee_currency: string;
  readonly fee_duration_minutes: number;
  readonly root_participant_id: string;
  readonly previous_participant_id: string | null;
  readonly moved_to_participant_id: string | null;
  readonly moved_to_lesson_id: string | null;
}

export interface AttendanceHistory {
  readonly participant_id: string;
  readonly lesson_id: string;
  readonly lesson_title: string;
  readonly starts_at: string;
  readonly student_name: string;
  readonly kind: ParticipationKind;
  readonly participation_type_id: string;
  readonly participation_type_name: string;
  readonly booking_status: BookingStatus;
  readonly attendance_status: AttendanceStatus;
  readonly root_participant_id: string;
  readonly previous_participant_id: string | null;
}

export interface AttendanceRoster {
  readonly lesson: ResourceLesson;
  readonly version: number;
  readonly participants: readonly AttendanceParticipant[];
  readonly history: readonly AttendanceHistory[];
}

export interface LessonChangeInput {
  readonly new_date: string | null;
  readonly excluded_participant_ids: readonly string[];
}

export interface LessonChangePreview {
  readonly token: string;
  readonly students: readonly {
    readonly participant_id: string;
    readonly student_name: string;
    readonly outcome: string;
  }[];
  readonly blockers: readonly string[];
}

export interface ChangedLesson {
  readonly lesson_id: string | null;
  readonly local_date: string;
}

export interface AdditionInput {
  readonly version: number;
  readonly student_id: string;
  readonly kind: ParticipationKind.AdHoc | ParticipationKind.Trial;
  readonly participation_type_id?: string;
  readonly fee_amount_minor: number | null;
}

export interface AttendanceInput {
  readonly version: number;
  readonly attendance_status: AttendanceStatus;
  readonly attendance_note: string;
}

export interface MoveInput {
  readonly version: number;
  readonly target_lesson_id: string;
  readonly target_version: number;
  readonly same_week?: boolean;
  readonly target_month?: string;
}

export interface MoveResult {
  readonly source: AttendanceRoster;
  readonly target: AttendanceRoster;
}

export interface AttendanceMark {
  readonly participant_id: string;
  readonly status: AttendanceStatus;
}

export interface WeeklyMoveOption {
  readonly lesson: ResourceLesson;
  readonly version: number;
}

export interface AdvanceNoticeOptions {
  readonly version: number;
  readonly bill_version: number | null;
  readonly can_carry_over: boolean;
  readonly payment_note: string;
  readonly reply_month: string | null;
  readonly lessons: readonly WeeklyMoveOption[];
}
