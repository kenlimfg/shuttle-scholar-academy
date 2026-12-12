import { DataMode } from '../../accounts/data-access/auth.models';
import { CurrencyFigures, LessonFigures } from '../../reporting/data-access/reporting.models';
import { Lesson } from './lesson-api';
import { MonthlyPlanStatus } from '../../planning/data-access/monthly-plan.models';

export interface CalendarLesson extends Lesson {
  readonly local_date: string;
  readonly time_zone: string;
  readonly workflow_month: string | null;
  readonly figures: readonly LessonFigures[] | null;
  readonly coach_names: readonly string[];
  readonly court_names: readonly string[];
  readonly courts_short: number | null;
  readonly coaches_short: number | null;
}

export interface CalendarDay {
  readonly date: string;
  readonly lesson_count: number;
  readonly participant_count: number;
  readonly figures: readonly CurrencyFigures[] | null;
}

export interface CalendarResponse {
  readonly month: string;
  readonly today: string;
  readonly plan_status: MonthlyPlanStatus | null;
  readonly data_mode: DataMode;
  readonly business_timezone: string;
  readonly lesson_count: number;
  readonly lessons: readonly CalendarLesson[];
  readonly days: readonly CalendarDay[];
}

export interface DatedLessonRequest {
  readonly coach_ids?: readonly string[];
  readonly request_id: string;
  readonly local_date: string;
  readonly title: string;
  readonly start_time: string;
  readonly duration_minutes: number;
  readonly class_type_id: string;
  readonly venue_id: string | null;
  readonly student_ids: readonly string[];
}

export interface CreatedDatedLesson {
  readonly id: string;
  readonly local_date: string;
}
