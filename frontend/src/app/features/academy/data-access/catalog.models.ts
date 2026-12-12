import type { ParticipationKind } from '../../attendance/data-access/attendance.models';

export enum BillingFrequency {
  Monthly = 'monthly',
  AfterLesson = 'after_lesson',
}
export enum CatalogErrorCode {
  StaleVersion = 'stale_version',
  Conflict = 'conflict',
}
export enum RateUnit {
  Lesson = 'lesson',
  Hour = 'hour',
}
export enum FeeScope {
  Student = 'student',
  Lesson = 'lesson',
}
export enum Weekday {
  Monday = 1,
  Tuesday,
  Wednesday,
  Thursday,
  Friday,
  Saturday,
  Sunday,
}

export interface ActiveRecord {
  readonly is_active: boolean;
  readonly name: string;
}
export interface CatalogRecord extends ActiveRecord {
  readonly id: string;
  readonly version: number;
  readonly created_at: string;
  readonly updated_at: string;
}
export interface CatalogList<TRecord> {
  readonly items: readonly TRecord[];
}
export interface StudentInput extends ActiveRecord {
  readonly phone: string | null;
  readonly email: string | null;
  readonly guardian_name: string | null;
  readonly guardian_phone: string | null;
  readonly guardian_email: string | null;
  readonly age_group: string | null;
  readonly level: string | null;
  readonly notes: string;
  readonly billing_frequency: BillingFrequency;
  readonly recurring_slot_ids: readonly string[];
}
export interface StudentRecord extends StudentInput, CatalogRecord {}

export function studentInput(record: StudentRecord): StudentInput {
  return {
    name: record.name,
    phone: record.phone,
    email: record.email,
    guardian_name: record.guardian_name,
    guardian_phone: record.guardian_phone,
    guardian_email: record.guardian_email,
    age_group: record.age_group,
    level: record.level,
    notes: record.notes,
    billing_frequency: record.billing_frequency,
    recurring_slot_ids: record.recurring_slot_ids,
    is_active: record.is_active,
  };
}
export interface ParticipationTypeInput extends ActiveRecord {
  readonly kind: ParticipationKind;
}
export interface ParticipationTypeRecord extends ParticipationTypeInput, CatalogRecord {}
export interface ClassTypeInput extends ActiveRecord {
  readonly description: string;
  readonly fee_amount_minor: number | null;
  readonly fee_unit: RateUnit;
  readonly fee_scope: FeeScope;
  readonly players_per_court: number | null;
  readonly players_per_coach: number | null;
}
export interface ClassTypeRecord extends ClassTypeInput, CatalogRecord {
  readonly currency: string;
}
export interface VenueInput extends ActiveRecord {
  readonly address: string;
  readonly notes: string;
}
export interface VenueRecord extends VenueInput, CatalogRecord {}
export interface CourtInput extends ActiveRecord {
  readonly venue_id: string;
  readonly court_type: string;
  readonly hourly_rate_minor: number | null;
  readonly notes: string;
}
export interface CourtRecord extends CourtInput, CatalogRecord {
  readonly currency: string;
}
export interface CoachInput extends ActiveRecord {
  readonly phone: string | null;
  readonly email: string | null;
  readonly rate_amount_minor: number | null;
  readonly rate_unit: RateUnit;
  readonly notes: string;
}
export interface CoachRecord extends CoachInput, CatalogRecord {
  readonly currency: string;
}
export interface RecurringSlotInput extends ActiveRecord {
  readonly usual_coach_ids?: readonly string[];
  readonly class_type_id: string;
  readonly venue_id: string | null;
  readonly weekday: Weekday;
  readonly start_time: string;
  readonly duration_minutes: number;
  readonly notes: string;
}
export interface RecurringSlotRecord extends RecurringSlotInput, CatalogRecord {}
