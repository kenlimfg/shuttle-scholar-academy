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
import { authErrorMessage } from '../../accounts/data-access/auth-error';
import { LessonResourceApi } from '../../planning/data-access/lesson-resource-api';
import {
  AssignmentStatus,
  LessonResources,
  ResourceAssignmentInput,
  ResourceCandidate,
  ResourceConflict,
  ResourceKind,
  ResourceRate,
} from '../../planning/data-access/lesson-resource.models';

interface BookingChoice {
  readonly key: string;
  readonly kind: ResourceKind;
  readonly resource_id: string;
  readonly name: string;
  readonly conflicts: readonly ResourceConflict[];
  readonly original: AssignmentStatus | null;
  readonly eligible: boolean;
  readonly rate_override: ResourceRate | null;
}

@Component({
  selector: 'app-calendar-assignments',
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
    input {
      width: 1.1rem;
      height: 1.1rem;
      accent-color: var(--green);
      flex-shrink: 0;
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
  `,
})
export class CalendarAssignments implements OnInit {
  readonly lessonId: InputSignal<string> = input.required<string>();
  readonly back: OutputEmitterRef<void> = output<void>();
  readonly saved: OutputEmitterRef<void> = output<void>();
  readonly busyChange: OutputEmitterRef<boolean> = output<boolean>();
  private readonly api: LessonResourceApi = inject(LessonResourceApi);
  private readonly destroyRef: DestroyRef = inject(DestroyRef);
  protected readonly court: ResourceKind = ResourceKind.Court;
  protected readonly data: WritableSignal<LessonResources | null> = signal(null);
  protected readonly edits: WritableSignal<ReadonlyMap<string, boolean>> = signal(new Map());
  protected readonly saving: WritableSignal<boolean> = signal(false);
  protected readonly stale: WritableSignal<boolean> = signal(false);
  protected readonly error: WritableSignal<string> = signal('');
  protected readonly choices: Signal<readonly BookingChoice[]> = computed(
    (): readonly BookingChoice[] => {
      const data: LessonResources | null = this.data();
      if (!data) return [];
      return [
        ...data.assignments.map((item) => ({
          ...item,
          key: item.kind + ':' + item.resource_id,
          original: item.status,
          eligible: item.is_active && item.venue_matches,
        })),
        ...data.candidates.map((item: ResourceCandidate) => ({
          ...item,
          key: item.kind + ':' + item.resource_id,
          original: null,
          eligible: true,
          rate_override: null,
        })),
      ];
    },
  );

  ngOnInit(): void {
    this.load();
  }

  protected choicesFor(kind: ResourceKind): readonly BookingChoice[] {
    return this.choices().filter((choice: BookingChoice): boolean => choice.kind === kind);
  }

  protected load(): void {
    this.data.set(null);
    this.error.set('');
    this.edits.set(new Map());
    this.stale.set(false);
    this.busyChange.emit(false);
    this.api
      .get(this.lessonId())
      .pipe(takeUntilDestroyed(this.destroyRef))
      .subscribe({
        next: (data: LessonResources): void => this.data.set(data),
        error: (failure: unknown): void =>
          this.error.set(authErrorMessage(failure, 'Could not load this lesson’s bookings.')),
      });
  }

  protected selected(choice: BookingChoice): boolean {
    return this.edits().get(choice.key) ?? choice.original === AssignmentStatus.Confirmed;
  }

  protected toggle(choice: BookingChoice): void {
    const selected: boolean = !this.selected(choice);
    const edits: Map<string, boolean> = new Map(this.edits());
    if (selected === (choice.original === AssignmentStatus.Confirmed)) edits.delete(choice.key);
    else edits.set(choice.key, selected);
    this.edits.set(edits);
    this.busyChange.emit(edits.size > 0);
  }

  protected save(): void {
    const data: LessonResources | null = this.data();
    if (!data || !this.edits().size || this.saving() || this.stale()) return;
    const assignments: ResourceAssignmentInput[] = [];
    for (const choice of this.choices()) {
      const status: AssignmentStatus | null = this.selected(choice)
        ? AssignmentStatus.Confirmed
        : choice.original === AssignmentStatus.Proposed
          ? AssignmentStatus.Proposed
          : null;
      if (status)
        assignments.push({
          kind: choice.kind,
          resource_id: choice.resource_id,
          status,
          rate_override: choice.rate_override,
        });
    }
    this.saving.set(true);
    this.error.set('');
    this.api
      .save(this.lessonId(), {
        version: data.version,
        players_per_court_override: data.players_per_court_override,
        players_per_coach_override: data.players_per_coach_override,
        assignments,
      })
      .pipe(takeUntilDestroyed(this.destroyRef))
      .subscribe({
        next: (updated: LessonResources): void => {
          this.data.set(updated);
          this.edits.set(new Map());
          this.saving.set(false);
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
