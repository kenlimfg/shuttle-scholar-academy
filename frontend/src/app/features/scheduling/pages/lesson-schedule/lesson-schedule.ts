import {
  ChangeDetectionStrategy,
  Component,
  computed,
  DestroyRef,
  inject,
  Signal,
  signal,
  WritableSignal,
} from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';

import { Lesson, LessonApi, LessonListResponse } from '../../data-access/lesson-api';

enum ScheduleStatus {
  Loading = 'loading',
  Ready = 'ready',
  Error = 'error',
}

interface LoadingScheduleState {
  readonly status: ScheduleStatus.Loading;
}

interface ReadyScheduleState {
  readonly status: ScheduleStatus.Ready;
  readonly response: LessonListResponse;
}

interface ErrorScheduleState {
  readonly status: ScheduleStatus.Error;
}

type ScheduleState = LoadingScheduleState | ReadyScheduleState | ErrorScheduleState;

interface LessonViewModel extends Lesson {
  readonly dateLabel: string;
  readonly startTimeLabel: string;
  readonly endTimeLabel: string;
  readonly participantLabel: string;
}

interface ScheduleViewModel {
  readonly timeZoneLabel: string;
  readonly lessons: readonly LessonViewModel[];
}

@Component({
  selector: 'app-lesson-schedule',
  templateUrl: './lesson-schedule.html',
  styleUrl: './lesson-schedule.css',
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class LessonSchedule {
  private readonly lessonApi: LessonApi = inject(LessonApi);
  private readonly destroyRef: DestroyRef = inject(DestroyRef);

  protected readonly scheduleStatus: typeof ScheduleStatus = ScheduleStatus;
  protected readonly state: WritableSignal<ScheduleState> = signal<ScheduleState>({
    status: ScheduleStatus.Loading,
  });
  protected readonly schedule: Signal<ScheduleViewModel | null> = computed(
    (): ScheduleViewModel | null => this.buildScheduleViewModel(),
  );

  constructor() {
    this.loadLessons();
  }

  protected loadLessons(): void {
    this.state.set({ status: ScheduleStatus.Loading });

    this.lessonApi
      .getLessons()
      .pipe(takeUntilDestroyed(this.destroyRef))
      .subscribe({
        next: (response: LessonListResponse): void =>
          this.state.set({ status: ScheduleStatus.Ready, response }),
        error: (): void => this.state.set({ status: ScheduleStatus.Error }),
      });
  }

  private buildScheduleViewModel(): ScheduleViewModel | null {
    const state: ScheduleState = this.state();

    if (state.status !== ScheduleStatus.Ready) {
      return null;
    }

    const timeZone: string = state.response.business_timezone;
    const lessons: readonly Lesson[] = state.response.lessons;
    const dateFormatter: Intl.DateTimeFormat = new Intl.DateTimeFormat('en-SG', {
      weekday: 'long',
      day: 'numeric',
      month: 'long',
      year: 'numeric',
      timeZone,
    });
    const timeFormatter: Intl.DateTimeFormat = new Intl.DateTimeFormat('en-SG', {
      hour: 'numeric',
      minute: '2-digit',
      hour12: true,
      timeZone,
    });
    const timeZoneFormatter: Intl.DateTimeFormat = new Intl.DateTimeFormat('en-SG', {
      timeZone,
      timeZoneName: 'long',
    });
    const referenceDate: Date = lessons[0] ? new Date(lessons[0].starts_at) : new Date();
    const timeZoneLabel: string | undefined = timeZoneFormatter
      .formatToParts(referenceDate)
      .find((part: Intl.DateTimeFormatPart): boolean => part.type === 'timeZoneName')?.value;

    return {
      timeZoneLabel: timeZoneLabel ?? timeZone,
      lessons: lessons.map((lesson: Lesson): LessonViewModel => ({
        ...lesson,
        dateLabel: dateFormatter.format(new Date(lesson.starts_at)),
        startTimeLabel: timeFormatter.format(new Date(lesson.starts_at)),
        endTimeLabel: timeFormatter.format(new Date(lesson.ends_at)),
        participantLabel: `${lesson.participant_count} ${lesson.participant_count === 1 ? 'player' : 'players'}`,
      })),
    };
  }
}
