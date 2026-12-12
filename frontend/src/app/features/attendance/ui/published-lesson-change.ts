import {
  ChangeDetectionStrategy,
  Component,
  computed,
  DestroyRef,
  inject,
  input,
  InputSignal,
  output,
  OutputEmitterRef,
  signal,
  Signal,
  WritableSignal,
} from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { finalize } from 'rxjs';
import { HttpErrorResponse } from '@angular/common/http';
import { ResourceLesson } from '../../planning/data-access/lesson-resource.models';
import { authErrorMessage } from '../../accounts/data-access/auth-error';
import { AttendanceApi } from '../data-access/attendance-api';
import {
  AttendanceParticipant,
  AttendanceRoster,
  ChangedLesson,
  LessonChangeInput,
  LessonChangePreview,
} from '../data-access/attendance.models';

@Component({
  selector: 'app-published-lesson-change',
  templateUrl: './published-lesson-change.html',
  styleUrl: './calendar-roster.css',
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class PublishedLessonChange {
  readonly roster: InputSignal<AttendanceRoster> = input.required<AttendanceRoster>();
  readonly cancel: InputSignal<boolean> = input.required<boolean>();
  readonly back: OutputEmitterRef<void> = output<void>();
  readonly saved: OutputEmitterRef<ChangedLesson> = output<ChangedLesson>();
  readonly busyChange: OutputEmitterRef<boolean> = output<boolean>();
  private readonly api: AttendanceApi = inject(AttendanceApi);
  private readonly destroyRef: DestroyRef = inject(DestroyRef);
  protected readonly newDate: WritableSignal<string> = signal('');
  protected readonly lessonTime: Signal<string> = computed((): string => {
    const lesson: ResourceLesson = this.roster().lesson;
    return new Intl.DateTimeFormat('en-SG', {
      weekday: 'short',
      year: 'numeric',
      month: 'short',
      day: 'numeric',
      hour: 'numeric',
      minute: '2-digit',
      timeZone: lesson.business_timezone,
    }).format(new Date(lesson.starts_at));
  });
  protected readonly exceptions: WritableSignal<ReadonlySet<string>> = signal(new Set());
  protected readonly preview: WritableSignal<LessonChangePreview | null> = signal(null);
  protected readonly busy: WritableSignal<boolean> = signal(false);
  protected readonly error: WritableSignal<string> = signal('');
  protected readonly expected: Signal<readonly AttendanceParticipant[]> = computed(() =>
    this.roster().participants.filter(
      (person: AttendanceParticipant): boolean => person.effective_included,
    ),
  );
  protected readonly change: Signal<LessonChangeInput> = computed(() => ({
    new_date: this.cancel() ? null : this.newDate(),
    excluded_participant_ids: this.cancel() ? [] : [...this.exceptions()],
  }));

  protected changeException(id: string, exclude: boolean): void {
    const ids: Set<string> = new Set(this.exceptions());
    if (exclude) ids.add(id);
    else ids.delete(id);
    this.exceptions.set(ids);
  }

  protected review(): void {
    if (this.busy() || (!this.cancel() && !this.newDate())) return;
    this.setBusy(true);
    this.error.set('');
    this.api
      .previewLessonChange(this.roster().lesson.id, this.change())
      .pipe(
        takeUntilDestroyed(this.destroyRef),
        finalize((): void => this.setBusy(false)),
      )
      .subscribe({
        next: (preview: LessonChangePreview): void => this.preview.set(preview),
        error: (error: unknown): void =>
          this.error.set(authErrorMessage(error, 'Unable to review the lesson change.')),
      });
  }

  protected apply(): void {
    const preview: LessonChangePreview | null = this.preview();
    if (this.busy() || !preview || preview.blockers.length) return;
    this.setBusy(true);
    this.error.set('');
    this.api
      .changeLesson(this.roster().lesson.id, this.change(), preview.token)
      .pipe(
        takeUntilDestroyed(this.destroyRef),
        finalize((): void => this.setBusy(false)),
      )
      .subscribe({
        next: (result: ChangedLesson): void => this.saved.emit(result),
        error: (error: unknown): void => {
          this.error.set(
            authErrorMessage(
              error,
              'Could not verify the change. Retry to check the same request.',
            ),
          );
          if (error instanceof HttpErrorResponse && error.status === 409) this.preview.set(null);
        },
      });
  }

  private setBusy(busy: boolean): void {
    this.busy.set(busy);
    if (!this.destroyRef.destroyed) this.busyChange.emit(busy);
  }
}
