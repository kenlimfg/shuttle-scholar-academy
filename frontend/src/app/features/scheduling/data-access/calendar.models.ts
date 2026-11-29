import { DataMode } from '../../accounts/data-access/auth.models';
import { CurrencyFigures, LessonFigures } from '../../reporting/data-access/reporting.models';
import { Lesson } from './lesson-api';

export interface CalendarLesson extends Lesson {
  readonly local_date: string;
  readonly time_zone: string;
  readonly workflow_month: string | null;
  readonly figures: readonly LessonFigures[] | null;
}

export interface CalendarDay {
  readonly date: string;
  readonly lesson_count: number;
  readonly participant_count: number;
  readonly figures: readonly CurrencyFigures[] | null;
}

export interface CalendarResponse {
  readonly month: string;
  readonly data_mode: DataMode;
  readonly business_timezone: string;
  readonly lesson_count: number;
  readonly lessons: readonly CalendarLesson[];
  readonly days: readonly CalendarDay[];
}
