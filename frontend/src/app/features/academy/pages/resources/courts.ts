import {
  ChangeDetectionStrategy,
  Component,
  DestroyRef,
  inject,
  signal,
  WritableSignal,
} from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { FormControl, FormGroup, ReactiveFormsModule, Validators } from '@angular/forms';
import { CatalogApi } from '../../data-access/catalog-api';
import {
  CatalogList,
  CourtInput,
  CourtRecord,
  VenueRecord,
} from '../../data-access/catalog.models';
import { CatalogEditor, ListStatus } from '../../ui/catalog-editor';
import { amountInput, displayAmount, parseAmountMinor } from '../../ui/field-values';

interface CourtControls {
  readonly name: FormControl<string>;
  readonly venue_id: FormControl<string>;
  readonly court_type: FormControl<string>;
  readonly rate: FormControl<string>;
  readonly notes: FormControl<string>;
}

@Component({
  selector: 'app-courts',
  imports: [ReactiveFormsModule],
  templateUrl: './courts.html',
  styleUrl: '../../ui/catalog.css',
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class Courts {
  private readonly api: CatalogApi = inject(CatalogApi);
  private readonly destroyRef: DestroyRef = inject(DestroyRef);
  protected readonly listStatus: typeof ListStatus = ListStatus;
  protected readonly venues: WritableSignal<readonly VenueRecord[]> = signal([]);
  protected readonly referencesReady: WritableSignal<boolean> = signal(false);
  protected readonly referencesError: WritableSignal<boolean> = signal(false);
  protected readonly formError: WritableSignal<string | null> = signal(null);
  protected readonly form: FormGroup<CourtControls> = new FormGroup<CourtControls>({
    name: new FormControl('', {
      nonNullable: true,
      validators: [Validators.required, Validators.pattern(/\S/), Validators.maxLength(120)],
    }),
    venue_id: new FormControl('', { nonNullable: true, validators: [Validators.required] }),
    court_type: new FormControl('', {
      nonNullable: true,
      validators: [Validators.required, Validators.pattern(/\S/), Validators.maxLength(120)],
    }),
    rate: new FormControl('', { nonNullable: true }),
    notes: new FormControl('', { nonNullable: true, validators: [Validators.maxLength(2000)] }),
  });
  protected readonly editor: CatalogEditor<CourtRecord, CourtInput> = new CatalogEditor(
    this.api.courts,
    this.destroyRef,
    (record: CourtRecord | null): void => this.populateForm(record),
    (record: CourtRecord): CourtInput => this.recordInput(record),
  );

  constructor() {
    this.editor.load();
    this.loadVenues();
  }

  protected loadVenues(): void {
    this.referencesReady.set(false);
    this.referencesError.set(false);
    this.api.venues
      .list(true)
      .pipe(takeUntilDestroyed(this.destroyRef))
      .subscribe({
        next: (listing: CatalogList<VenueRecord>): void => {
          this.venues.set(listing.items);
          this.referencesReady.set(true);
        },
        error: (): void => this.referencesError.set(true),
      });
  }

  protected venueName(id: string): string {
    return (
      this.venues().find((venue: VenueRecord): boolean => venue.id === id)?.name ??
      'Venue unavailable'
    );
  }
  protected rateLabel(amount: number | null): string {
    return displayAmount(amount);
  }

  protected save(): void {
    this.formError.set(null);
    this.form.controls.name.setValue(this.form.controls.name.value.trim());
    this.form.controls.court_type.setValue(this.form.controls.court_type.value.trim());
    if (this.form.invalid) {
      this.formError.set('Enter a court name, venue, and court type.');
      return;
    }
    try {
      const values: ReturnType<FormGroup<CourtControls>['getRawValue']> = this.form.getRawValue();
      this.editor.save({
        name: values.name,
        venue_id: values.venue_id,
        court_type: values.court_type,
        hourly_rate_minor: parseAmountMinor(values.rate),
        notes: values.notes.trim(),
        is_active: this.editor.current()?.is_active ?? true,
      });
    } catch (error: unknown) {
      this.formError.set(error instanceof Error ? error.message : 'Check the hourly rate.');
    }
  }

  private populateForm(record: CourtRecord | null): void {
    this.formError.set(null);
    this.form.reset({
      name: record?.name ?? '',
      venue_id: record?.venue_id ?? '',
      court_type: record?.court_type ?? '',
      rate: amountInput(record?.hourly_rate_minor ?? null),
      notes: record?.notes ?? '',
    });
  }

  private recordInput(record: CourtRecord): CourtInput {
    return {
      name: record.name,
      venue_id: record.venue_id,
      court_type: record.court_type,
      hourly_rate_minor: record.hourly_rate_minor,
      notes: record.notes,
      is_active: record.is_active,
    };
  }
}
