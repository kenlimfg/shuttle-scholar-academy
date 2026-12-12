import {
  ChangeDetectionStrategy,
  Component,
  DestroyRef,
  InputSignal,
  OnInit,
  OutputEmitterRef,
  Signal,
  WritableSignal,
  computed,
  inject,
  input,
  output,
  signal,
} from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { HttpErrorResponse } from '@angular/common/http';
import { DatePipe } from '@angular/common';
import { parseCourtNumbers } from '../../academy/ui/field-values';
import { authErrorMessage } from '../../accounts/data-access/auth-error';
import { LessonResourceApi } from '../../planning/data-access/lesson-resource-api';
import {
  AssignmentStatus,
  LessonResources,
  ConfirmedResourcesEditor,
  CourtCopyDate,
  LessonResourceVersion,
  ResourceCandidate,
  ResourceConflict,
  ResourceKind,
  ResourceLesson,
} from '../../planning/data-access/lesson-resource.models';

interface BookingChoice {
  readonly venue_name: string | null;
  readonly kind: ResourceKind;
  readonly resource_id: string;
  readonly name: string;
  readonly conflicts: readonly ResourceConflict[];
  readonly original: AssignmentStatus | null;
  readonly eligible: boolean;
}

@Component({
  selector: 'app-calendar-assignments',
  imports: [DatePipe],
  changeDetection: ChangeDetectionStrategy.OnPush,
  templateUrl: './calendar-assignments.html',
  styles: `
    :host {
      display: block;
    }
    button {
      min-height: 44px;
      border: 1px solid #c3d1c4;
      border-radius: 0.55rem;
      background: white;
      color: var(--green);
      padding: 0.5rem 0.8rem;
      font-weight: 650;
      cursor: pointer;
    }
    .back {
      border: 0;
      padding-inline: 0;
    }
    .primary {
      color: white;
      background: var(--green);
    }
    button:disabled {
      opacity: 0.55;
      cursor: default;
    }
    h2 {
      margin: 0.5rem 0;
    }
    p {
      line-height: 1.45;
    }
    fieldset {
      margin: 1rem 0;
      border: 1px solid var(--border);
      border-radius: 0.65rem;
      padding: 0.5rem 0.8rem;
    }
    legend {
      color: var(--green);
      font-weight: 650;
    }
    label {
      display: flex;
      gap: 0.55rem;
      align-items: center;
      min-height: 44px;
      overflow-wrap: anywhere;
    }
    input[type='checkbox'] {
      width: 1.1rem;
      height: 1.1rem;
      accent-color: var(--green);
      flex-shrink: 0;
    }
    input[type='text'] {
      width: 100%;
      max-width: 18rem;
      min-height: 44px;
      padding-inline: 0.6rem;
      font: inherit;
    }
    small {
      display: block;
      color: #7b462e;
    }
    .actions {
      display: flex;
      flex-wrap: wrap;
      gap: 0.5rem;
    }
    summary {
      min-height: 44px;
      cursor: pointer;
      align-content: center;
    }
  `,
})
export class CalendarAssignments implements OnInit {
  readonly lessonId: InputSignal<string> = input.required<string>();
  readonly back: OutputEmitterRef<void> = output<void>();
  readonly saved: OutputEmitterRef<void> = output<void>();
  readonly busyChange: OutputEmitterRef<boolean> = output<boolean>();
  private readonly api: LessonResourceApi = inject(LessonResourceApi);
  private readonly destroyRef: DestroyRef = inject(DestroyRef);
  readonly kind: InputSignal<ResourceKind> = input.required<ResourceKind>();
  protected readonly court: ResourceKind = ResourceKind.Court;
  protected readonly editor: WritableSignal<ConfirmedResourcesEditor | null> = signal(null);
  protected readonly edits: WritableSignal<ReadonlySet<string>> = signal(new Set());
  protected readonly copyDates: WritableSignal<ReadonlySet<string>> = signal(new Set());
  protected readonly numberEntry: WritableSignal<string> = signal('');
  protected readonly extraNumbers: Signal<readonly number[] | null> = computed(() =>
    parseCourtNumbers(this.numberEntry()),
  );
  protected readonly saving: WritableSignal<boolean> = signal(false);
  protected readonly stale: WritableSignal<boolean> = signal(false);
  protected readonly error: WritableSignal<string> = signal('');
  protected readonly dirty: Signal<boolean> = computed(
    () =>
      this.edits().size > 0 || this.copyDates().size > 0 || this.numberEntry().trim().length > 0,
  );
  protected readonly choices: Signal<readonly BookingChoice[]> = computed(
    (): readonly BookingChoice[] => {
      const editor: ConfirmedResourcesEditor | null = this.editor();
      if (!editor) return [];
      const data: LessonResources = editor.resources;
      const choices: BookingChoice[] = [
        ...data.assignments.map((item) => ({
          ...item,
          original: item.status,
          eligible: item.is_active && item.venue_matches,
        })),
        ...data.candidates.map((item: ResourceCandidate) => ({
          ...item,
          original: null,
          eligible: true,
        })),
      ].filter((choice) => choice.kind === this.kind());
      const preferred: ReadonlyMap<string, number> = new Map(
        editor.preferred_coach_ids.map((id, index) => [id, index]),
      );
      return choices.sort(
        (a, b) =>
          (preferred.get(a.resource_id) ?? preferred.size) -
            (preferred.get(b.resource_id) ?? preferred.size) ||
          a.name.localeCompare(b.name, undefined, { numeric: true }),
      );
    },
  );
  protected readonly selectedIds: Signal<readonly string[]> = computed(() =>
    this.choices()
      .filter((item) => this.selected(item))
      .map((item) => item.resource_id),
  );
  protected readonly canSave: Signal<boolean> = computed(
    () =>
      this.dirty() &&
      !this.saving() &&
      !this.stale() &&
      this.extraNumbers() !== null &&
      (!this.copyDates().size ||
        this.selectedIds().length > 0 ||
        (this.extraNumbers()?.length ?? 0) > 0),
  );
  protected readonly when: Signal<string> = computed((): string => {
    const lesson: ResourceLesson | undefined = this.editor()?.resources.lesson;
    if (!lesson) return '';
    const date: Date = new Date(lesson.starts_at);
    const day: Intl.DateTimeFormat = new Intl.DateTimeFormat('en-SG', {
      weekday: 'short',
      day: 'numeric',
      month: 'short',
      year: 'numeric',
      timeZone: lesson.business_timezone,
    });
    const time: Intl.DateTimeFormat = new Intl.DateTimeFormat('en-SG', {
      hour: 'numeric',
      minute: '2-digit',
      timeZone: lesson.business_timezone,
    });
    return (
      day.format(date) + ' · ' + time.format(date) + '–' + time.format(new Date(lesson.ends_at))
    );
  });

  ngOnInit(): void {
    this.load();
  }

  protected load(): void {
    this.editor.set(null);
    this.error.set('');
    this.edits.set(new Set());
    this.copyDates.set(new Set());
    this.numberEntry.set('');
    this.stale.set(false);
    this.busyChange.emit(false);
    this.api
      .confirmedEditor(this.lessonId(), this.kind())
      .pipe(takeUntilDestroyed(this.destroyRef))
      .subscribe({
        next: (data: ConfirmedResourcesEditor): void => this.editor.set(data),
        error: (failure: unknown): void =>
          this.error.set(authErrorMessage(failure, 'Could not load this lesson’s bookings.')),
      });
  }

  protected selected(choice: BookingChoice): boolean {
    return (
      this.edits().has(choice.resource_id) !== (choice.original === AssignmentStatus.Confirmed)
    );
  }

  protected toggle(choice: BookingChoice): void {
    this.toggleId(this.edits, choice.resource_id);
  }

  protected toggleDate(id: string): void {
    this.toggleId(this.copyDates, id);
  }

  protected enterNumbers(value: string): void {
    this.numberEntry.set(value);
    this.busyChange.emit(this.dirty());
  }

  private toggleId(selection: WritableSignal<ReadonlySet<string>>, id: string): void {
    const ids: Set<string> = new Set(selection());
    if (ids.has(id)) ids.delete(id);
    else ids.add(id);
    selection.set(ids);
    this.busyChange.emit(this.dirty());
  }

  protected save(): void {
    const editor: ConfirmedResourcesEditor | null = this.editor();
    const newNumbers: readonly number[] | null = this.extraNumbers();
    if (!editor || !this.canSave() || !newNumbers) return;
    const targets: LessonResourceVersion[] = editor.other_dates
      .filter((target: CourtCopyDate) => this.copyDates().has(target.lesson_id))
      .map(({ lesson_id, version }) => ({ lesson_id, version }));
    this.saving.set(true);
    this.error.set('');
    this.api
      .saveConfirmed(this.lessonId(), {
        version: editor.resources.version,
        kind: this.kind(),
        resource_ids: this.selectedIds(),
        ...(newNumbers.length ? { new_court_numbers: newNumbers } : {}),
        other_dates: targets,
      })
      .pipe(takeUntilDestroyed(this.destroyRef))
      .subscribe({
        next: (): void => {
          this.saving.set(false);
          this.edits.set(new Set());
          this.copyDates.set(new Set());
          this.numberEntry.set('');
          this.busyChange.emit(false);
          this.saved.emit();
        },
        error: (failure: unknown): void => {
          this.saving.set(false);
          this.stale.set(
            failure instanceof HttpErrorResponse &&
              failure.status === 409 &&
              failure.error?.code === 'stale_version',
          );
          this.error.set(
            authErrorMessage(
              failure,
              'Could not save these bookings. Your choices are still here.',
            ),
          );
        },
      });
  }
}
