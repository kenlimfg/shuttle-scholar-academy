import {
  ChangeDetectionStrategy,
  Component,
  DestroyRef,
  inject,
  signal,
  WritableSignal,
} from '@angular/core';
import { FormControl, FormGroup, ReactiveFormsModule, Validators } from '@angular/forms';
import { CatalogApi } from '../../data-access/catalog-api';
import { VenueInput, VenueRecord } from '../../data-access/catalog.models';
import { CatalogEditor, ListStatus } from '../../ui/catalog-editor';

interface VenueControls {
  readonly name: FormControl<string>;
  readonly address: FormControl<string>;
  readonly notes: FormControl<string>;
}

@Component({
  selector: 'app-venues',
  imports: [ReactiveFormsModule],
  templateUrl: './venues.html',
  styleUrl: '../../ui/catalog.css',
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class Venues {
  private readonly api: CatalogApi = inject(CatalogApi);
  private readonly destroyRef: DestroyRef = inject(DestroyRef);
  protected readonly listStatus: typeof ListStatus = ListStatus;
  protected readonly formError: WritableSignal<string | null> = signal(null);
  protected readonly form: FormGroup<VenueControls> = new FormGroup<VenueControls>({
    name: new FormControl('', {
      nonNullable: true,
      validators: [Validators.required, Validators.pattern(/\S/), Validators.maxLength(120)],
    }),
    address: new FormControl('', { nonNullable: true, validators: [Validators.maxLength(300)] }),
    notes: new FormControl('', { nonNullable: true, validators: [Validators.maxLength(2000)] }),
  });
  protected readonly editor: CatalogEditor<VenueRecord, VenueInput> = new CatalogEditor(
    this.api.venues,
    this.destroyRef,
    (record: VenueRecord | null): void => this.populateForm(record),
    (record: VenueRecord): VenueInput => this.recordInput(record),
  );

  constructor() {
    this.editor.load();
  }

  protected save(): void {
    this.formError.set(null);
    this.form.controls.name.setValue(this.form.controls.name.value.trim());
    if (this.form.invalid) {
      this.formError.set('Enter a venue name and check the details.');
      return;
    }
    const values: ReturnType<FormGroup<VenueControls>['getRawValue']> = this.form.getRawValue();
    this.editor.save({
      name: values.name,
      address: values.address.trim(),
      notes: values.notes.trim(),
      is_active: this.editor.current()?.is_active ?? true,
    });
  }

  private populateForm(record: VenueRecord | null): void {
    this.formError.set(null);
    this.form.reset({
      name: record?.name ?? '',
      address: record?.address ?? '',
      notes: record?.notes ?? '',
    });
  }

  private recordInput(record: VenueRecord): VenueInput {
    return {
      name: record.name,
      address: record.address,
      notes: record.notes,
      is_active: record.is_active,
    };
  }
}
