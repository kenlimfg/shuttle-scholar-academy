import { HttpErrorResponse } from '@angular/common/http';
import {
  ChangeDetectionStrategy,
  Component,
  computed,
  DestroyRef,
  effect,
  HostListener,
  inject,
  output,
  OutputEmitterRef,
  Signal,
  signal,
  WritableSignal,
} from '@angular/core';
import { WorkspaceNavigation } from '../../../../workspace-navigation';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { finalize, Observable } from 'rxjs';

import { amountInput, parseAmountMinor } from '../../../academy/ui/field-values';
import { authErrorMessage } from '../../../accounts/data-access/auth-error';
import { ReportingApi } from '../../data-access/reporting-api';
import { Expense, LessonFigures, NewExpense, Report } from '../../data-access/reporting.models';

interface ExpenseDraft {
  readonly expense: Expense | null;
  readonly lessonId: string;
  readonly description: string;
  readonly amount: string;
  readonly requestKey: string;
}

@Component({
  selector: 'app-reporting',
  templateUrl: './reporting.html',
  styleUrl: './reporting.css',
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class Reporting {
  readonly pendingChangesChange: OutputEmitterRef<boolean> = output<boolean>();
  private readonly api: ReportingApi = inject(ReportingApi);
  private readonly destroyRef: DestroyRef = inject(DestroyRef);
  protected readonly month: WritableSignal<string> = signal(
    inject(WorkspaceNavigation).calendarMonth() ?? this.currentMonth(),
  );
  protected readonly data: WritableSignal<Report | null> = signal(null);
  protected readonly loading: WritableSignal<boolean> = signal(false);
  protected readonly saving: WritableSignal<boolean> = signal(false);
  protected readonly error: WritableSignal<string | null> = signal(null);
  protected readonly stale: WritableSignal<boolean> = signal(false);
  protected readonly uncertain: WritableSignal<boolean> = signal(false);
  protected readonly draft: WritableSignal<ExpenseDraft | null> = signal(null);
  protected readonly pending: Signal<boolean> = computed(
    (): boolean => this.draft() !== null || this.saving(),
  );
  protected readonly busy: Signal<boolean> = computed(
    (): boolean => this.loading() || this.saving(),
  );
  protected readonly lessons: Signal<readonly LessonFigures[]> = computed(
    (): readonly LessonFigures[] => {
      const seen: Set<string> = new Set();
      return (this.data()?.lessons ?? []).filter((lesson: LessonFigures): boolean => {
        if (seen.has(lesson.lesson_id)) return false;
        seen.add(lesson.lesson_id);
        return true;
      });
    },
  );

  constructor() {
    effect((): void => this.pendingChangesChange.emit(this.pending()));
    this.load();
  }

  @HostListener('window:beforeunload', ['$event'])
  protected protectChanges(event: BeforeUnloadEvent): void {
    if (this.pending()) event.preventDefault();
  }

  protected changeMonth(event: Event): void {
    if (this.pending() || this.busy()) return;
    const value: string = (event.target as HTMLInputElement).value;
    if (!/^\d{4}-(0[1-9]|1[0-2])$/.test(value)) {
      (event.target as HTMLInputElement).value = this.month();
      return;
    }
    this.month.set(value);
    this.load();
  }

  protected load(): void {
    if (this.busy() || this.pending()) return;
    this.loading.set(true);
    this.error.set(null);
    this.data.set(null);
    this.api
      .get(this.month())
      .pipe(
        finalize((): void => this.loading.set(false)),
        takeUntilDestroyed(this.destroyRef),
      )
      .subscribe({
        next: (report: Report): void => {
          this.stale.set(false);
          this.uncertain.set(false);
          this.data.set(report);
        },
        error: (error: unknown): void =>
          this.error.set(authErrorMessage(error, 'Unable to load figures. Try again.')),
      });
  }

  protected addExpense(): void {
    if (this.busy() || this.pending() || this.stale() || this.uncertain() || !this.data()) return;
    const bytes: Uint8Array = crypto.getRandomValues(new Uint8Array(16));
    const key: string = Array.from(bytes, (value: number): string =>
      value.toString(16).padStart(2, '0'),
    ).join('');
    this.error.set(null);
    this.draft.set({ expense: null, lessonId: '', description: '', amount: '', requestKey: key });
  }

  protected editExpense(expense: Expense): void {
    if (this.busy() || this.pending() || this.stale() || this.uncertain() || expense.is_reversed)
      return;
    this.error.set(null);
    this.draft.set({
      expense,
      lessonId: expense.lesson_id ?? '',
      description: expense.description,
      amount: amountInput(expense.amount_minor),
      requestKey: '',
    });
  }

  protected changeDescription(event: Event): void {
    this.changeDraft({ description: (event.target as HTMLInputElement).value });
  }

  protected changeAmount(event: Event): void {
    this.changeDraft({ amount: (event.target as HTMLInputElement).value });
  }

  protected changeLesson(event: Event): void {
    if (this.draft()?.expense) return;
    this.changeDraft({ lessonId: (event.target as HTMLSelectElement).value });
  }

  private changeDraft(change: Partial<ExpenseDraft>): void {
    const draft: ExpenseDraft | null = this.draft();
    if (!draft || this.busy() || this.stale() || this.uncertain()) return;
    this.draft.set({ ...draft, ...change });
  }

  protected discard(): void {
    if (this.saving()) return;
    const reload: boolean = this.stale() || this.uncertain();
    this.draft.set(null);
    this.stale.set(false);
    this.uncertain.set(false);
    this.error.set(null);
    if (reload) this.load();
  }

  protected saveExpense(): void {
    const draft: ExpenseDraft | null = this.draft();
    if (!draft || this.busy() || this.stale()) return;
    let amount: number | null;
    try {
      amount = parseAmountMinor(draft.amount);
      if (amount === null || amount <= 0)
        throw new Error('Enter an expense amount greater than zero.');
      if (!draft.description.trim()) throw new Error('Enter a description for this expense.');
    } catch (error: unknown) {
      this.error.set(error instanceof Error ? error.message : 'Check the expense details.');
      return;
    }
    const request: NewExpense = {
      month: this.month(),
      lesson_id: draft.lessonId || null,
      description: draft.description.trim(),
      amount_minor: amount,
      request_key: draft.requestKey,
    };
    const operation: Observable<Expense> = draft.expense
      ? this.api.update(draft.expense.id, {
          version: draft.expense.version,
          description: request.description,
          amount_minor: amount,
        })
      : this.api.create(request);
    this.save(operation);
  }

  protected reverseExpense(expense: Expense): void {
    if (this.busy() || this.pending() || this.stale() || this.uncertain() || expense.is_reversed)
      return;
    this.save(this.api.reverse(expense.id, expense.version));
  }

  private save(operation: Observable<Expense>): void {
    this.saving.set(true);
    this.error.set(null);
    operation.pipe(takeUntilDestroyed(this.destroyRef)).subscribe({
      next: (): void => {
        this.saving.set(false);
        this.draft.set(null);
        this.uncertain.set(false);
        this.stale.set(false);
        this.load();
      },
      error: (error: unknown): void => {
        this.saving.set(false);
        this.error.set(
          authErrorMessage(
            error,
            'Unable to save the expense. Check the saved expenses before trying again.',
          ),
        );
        if (error instanceof HttpErrorResponse && error.status === 409) this.stale.set(true);
        if (error instanceof HttpErrorResponse && (error.status === 0 || error.status >= 500))
          this.uncertain.set(true);
      },
    });
  }

  protected money(amount: number | null, currency: string): string {
    if (amount === null) return 'Incomplete';
    return `${currency} ${new Intl.NumberFormat('en-SG', { minimumFractionDigits: 2, maximumFractionDigits: 2 }).format(amount / 100)}`;
  }

  protected lessonLabel(id: string | null): string {
    if (id === null) return 'General monthly expense';
    const lesson: LessonFigures | undefined = this.data()?.lessons.find(
      (entry: LessonFigures): boolean => entry.lesson_id === id,
    );
    return lesson ? `${lesson.local_date} · ${lesson.title}` : 'Lesson expense';
  }

  private currentMonth(): string {
    const parts: Intl.DateTimeFormatPart[] = new Intl.DateTimeFormat('en-CA', {
      year: 'numeric',
      month: '2-digit',
      timeZone: 'Asia/Singapore',
    }).formatToParts(new Date());
    const year: string = parts.find(
      (part: Intl.DateTimeFormatPart): boolean => part.type === 'year',
    )!.value;
    const month: string = parts.find(
      (part: Intl.DateTimeFormatPart): boolean => part.type === 'month',
    )!.value;
    return `${year}-${month}`;
  }
}
