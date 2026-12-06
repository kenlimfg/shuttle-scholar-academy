import {
  ChangeDetectionStrategy,
  Component,
  DestroyRef,
  inject,
  signal,
  WritableSignal,
} from '@angular/core';
import { FormControl, FormGroup, ReactiveFormsModule, Validators } from '@angular/forms';

import { ParticipationKind } from '../../../attendance/data-access/attendance.models';
import { CatalogApi } from '../../data-access/catalog-api';
import { ParticipationTypeInput, ParticipationTypeRecord } from '../../data-access/catalog.models';
import { CatalogEditor, ListStatus } from '../../ui/catalog-editor';

interface ParticipationTypeControls {
  readonly name: FormControl<string>;
  readonly kind: FormControl<ParticipationKind>;
  readonly acknowledgeRename: FormControl<boolean>;
}

@Component({
  selector: 'app-participation-types',
  imports: [ReactiveFormsModule],
  templateUrl: './participation-types.html',
  styleUrl: '../../ui/catalog.css',
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class ParticipationTypes {
  private readonly api: CatalogApi = inject(CatalogApi);
  private readonly destroyRef: DestroyRef = inject(DestroyRef);
  protected readonly listStatus: typeof ListStatus = ListStatus;
  protected readonly participationKind: typeof ParticipationKind = ParticipationKind;
  protected readonly formError: WritableSignal<string | null> = signal(null);
  protected readonly form: FormGroup<ParticipationTypeControls> = new FormGroup({
    name: new FormControl('', {
      nonNullable: true,
      validators: [Validators.required, Validators.pattern(/\S/), Validators.maxLength(120)],
    }),
    kind: new FormControl<ParticipationKind>(ParticipationKind.AdHoc, { nonNullable: true }),
    acknowledgeRename: new FormControl(false, { nonNullable: true }),
  });
  protected readonly editor: CatalogEditor<ParticipationTypeRecord, ParticipationTypeInput> =
    new CatalogEditor(
      this.api.participationTypes,
      this.destroyRef,
      (record: ParticipationTypeRecord | null): void => this.populateForm(record),
      (record: ParticipationTypeRecord): ParticipationTypeInput => ({
        name: record.name,
        kind: record.kind,
        is_active: record.is_active,
      }),
    );

  constructor() {
    this.editor.load();
  }

  protected isDefault(record: ParticipationTypeRecord): boolean {
    return record.id === record.kind;
  }

  protected feeRule(kind: ParticipationKind): string {
    if (kind === ParticipationKind.Trial) return 'An explicit fee is required, including zero.';
    if (kind === ParticipationKind.AdHoc) return 'Use the lesson fee or enter a one-off fee.';
    return 'Included through weekly enrolment and monthly planning.';
  }

  protected renaming(): boolean {
    const current: ParticipationTypeRecord | null = this.editor.current();
    return current !== null && current.name !== this.form.controls.name.value.trim();
  }

  protected save(): void {
    this.formError.set(null);
    if (this.form.invalid) {
      this.formError.set('Enter a participation type name.');
      return;
    }
    if (this.renaming() && !this.form.controls.acknowledgeRename.value) {
      this.formError.set('Confirm that the new name should appear on existing records.');
      return;
    }
    const current: ParticipationTypeRecord | null = this.editor.current();
    this.editor.save({
      name: this.form.controls.name.value.trim(),
      kind: current?.kind ?? this.form.controls.kind.value,
      is_active: current?.is_active ?? true,
    });
  }

  private populateForm(record: ParticipationTypeRecord | null): void {
    this.formError.set(null);
    this.form.reset({
      name: record?.name ?? '',
      kind: record?.kind ?? ParticipationKind.AdHoc,
      acknowledgeRename: false,
    });
  }
}
