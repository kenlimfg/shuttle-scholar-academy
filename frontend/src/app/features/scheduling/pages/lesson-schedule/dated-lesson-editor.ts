import { HttpErrorResponse } from '@angular/common/http';
import {
  ChangeDetectionStrategy,
  Component,
  DestroyRef,
  inject,
  input,
  InputSignal,
  output,
  OutputEmitterRef,
  signal,
  WritableSignal,
} from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { finalize, forkJoin } from 'rxjs';

import { CatalogApi } from '../../../academy/data-access/catalog-api';
import {
  ClassTypeRecord,
  CoachRecord,
  RecurringSlotRecord,
  StudentRecord,
  VenueRecord,
} from '../../../academy/data-access/catalog.models';
import { CreatedDatedLesson, DatedLessonRequest } from '../../data-access/calendar.models';
import { LessonApi } from '../../data-access/lesson-api';

interface LessonChoices {
  readonly coaches: readonly CoachRecord[];
  readonly slots: readonly RecurringSlotRecord[];
  readonly types: readonly ClassTypeRecord[];
  readonly venues: readonly VenueRecord[];
  readonly students: readonly StudentRecord[];
}

@Component({
  selector: 'app-dated-lesson-editor',
  templateUrl: './dated-lesson-editor.html',
  styleUrl: './dated-lesson-editor.css',
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class DatedLessonEditor {
  readonly date: InputSignal<string> = input.required<string>();
  readonly created: OutputEmitterRef<string> = output<string>();
  readonly pendingChange: OutputEmitterRef<boolean> = output<boolean>();
  readonly savingChange: OutputEmitterRef<boolean> = output<boolean>();
  private readonly catalog: CatalogApi = inject(CatalogApi);
  private readonly api: LessonApi = inject(LessonApi);
  private readonly destroyRef: DestroyRef = inject(DestroyRef);
  protected readonly choices: WritableSignal<LessonChoices | null> = signal(null);
  protected readonly source: WritableSignal<string> = signal('');
  protected readonly saving: WritableSignal<boolean> = signal(false);
  protected readonly error: WritableSignal<string> = signal('');
  protected readonly chosenStudents: WritableSignal<ReadonlySet<string>> = signal(
    new Set<string>(),
  );
  protected readonly chosenCoaches: WritableSignal<ReadonlySet<string>> = signal(new Set<string>());
  protected readonly retry: WritableSignal<DatedLessonRequest | null> = signal(null);
  protected title: string = '';
  protected start: string = '';
  protected duration: number = 60;
  protected typeId: string = '';
  protected venueId: string = '';

  constructor() {
    this.load();
  }

  protected load(): void {
    this.error.set('');
    forkJoin({
      slots: this.catalog.slots.list(false),
      types: this.catalog.classTypes.list(false),
      venues: this.catalog.venues.list(false),
      students: this.catalog.students.list(false),
      coaches: this.catalog.coaches.list(false),
    })
      .pipe(takeUntilDestroyed(this.destroyRef))
      .subscribe({
        next: ({ slots, types, venues, students, coaches }): void =>
          this.choices.set({
            slots: slots.items,
            types: types.items,
            venues: venues.items,
            students: students.items,
            coaches: coaches.items,
          }),
        error: (): void => this.error.set('Could not load the lesson options. Try again.'),
      });
  }

  protected changeSource(value: string): void {
    const options: LessonChoices | null = this.choices();
    if (!options || this.saving() || this.retry()) return;
    const slot: RecurringSlotRecord | undefined = options.slots.find((item) => item.id === value);
    this.source.set(value);
    this.title = slot?.name ?? '';
    this.start = slot?.start_time ?? '';
    this.duration = slot?.duration_minutes ?? 60;
    this.typeId = slot?.class_type_id ?? (options.types.length === 1 ? options.types[0].id : '');
    this.venueId = slot?.venue_id ?? '';
    this.chosenCoaches.set(new Set(slot?.usual_coach_ids));
    this.chosenStudents.set(
      new Set(
        options.students
          .filter((student) => !!slot && student.recurring_slot_ids.includes(slot.id))
          .map((student) => student.id),
      ),
    );
    this.pendingChange.emit(true);
    this.error.set('');
  }

  protected toggleStudent(id: string, checked: boolean): void {
    const selected: Set<string> = new Set(this.chosenStudents());
    if (checked) selected.add(id);
    else selected.delete(id);
    this.chosenStudents.set(selected);
  }

  protected toggleCoach(id: string, checked: boolean): void {
    const selected: Set<string> = new Set(this.chosenCoaches());
    if (checked) selected.add(id);
    else selected.delete(id);
    this.chosenCoaches.set(selected);
  }

  protected save(event: Event): void {
    event.preventDefault();
    if (this.saving() || !this.source()) return;
    if (!(event.target as HTMLFormElement).reportValidity()) return;
    const request: DatedLessonRequest = this.retry() ?? {
      request_id: this.requestId(),
      local_date: this.date(),
      title: this.title.trim(),
      start_time: this.start,
      duration_minutes: this.duration,
      class_type_id: this.typeId,
      venue_id: this.venueId || null,
      student_ids: Array.from(this.chosenStudents()),
      coach_ids: Array.from(this.chosenCoaches()),
    };
    this.error.set('');
    this.saving.set(true);
    this.savingChange.emit(true);
    this.api
      .addDatedLesson(request)
      .pipe(
        finalize((): void => {
          this.saving.set(false);
          this.savingChange.emit(false);
        }),
        takeUntilDestroyed(this.destroyRef),
      )
      .subscribe({
        next: (lesson: CreatedDatedLesson): void => {
          this.pendingChange.emit(false);
          this.created.emit(lesson.local_date);
        },
        error: (error: unknown): void => {
          if (error instanceof HttpErrorResponse && error.status > 0 && error.status < 500) {
            this.retry.set(null);
            this.error.set(
              typeof error.error?.detail === 'string'
                ? error.error.detail
                : 'Check the lesson details and try again.',
            );
          } else {
            this.retry.set(request);
            this.error.set(
              'Could not confirm the save. Retry to check this same lesson without adding it twice.',
            );
          }
        },
      });
  }

  private requestId(): string {
    // getRandomValues is available even on the coach's local HTTP network.
    const bytes: Uint8Array = crypto.getRandomValues(new Uint8Array(16));
    bytes[6] = (bytes[6] & 15) | 64;
    bytes[8] = (bytes[8] & 63) | 128;
    const hex: string = Array.from(bytes, (byte) => byte.toString(16).padStart(2, '0')).join('');
    return [
      hex.slice(0, 8),
      hex.slice(8, 12),
      hex.slice(12, 16),
      hex.slice(16, 20),
      hex.slice(20),
    ].join('-');
  }
}
