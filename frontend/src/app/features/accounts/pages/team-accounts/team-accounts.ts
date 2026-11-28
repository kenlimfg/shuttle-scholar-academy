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
import { finalize } from 'rxjs';

import { AccountApi } from '../../data-access/account-api';
import { authErrorMessage } from '../../data-access/auth-error';
import {
  AccountListing,
  AccountUser,
  CreateAccountRequest,
  UserRole,
} from '../../data-access/auth.models';

enum AccountListStatus {
  Loading = 'loading',
  Ready = 'ready',
  Error = 'error',
}

interface AccountControls {
  readonly display_name: FormControl<string>;
  readonly email: FormControl<string>;
  readonly password: FormControl<string>;
  readonly role: FormControl<UserRole>;
}

@Component({
  selector: 'app-team-accounts',
  imports: [ReactiveFormsModule],
  templateUrl: './team-accounts.html',
  styleUrls: ['./team-accounts.css', '../../ui/account-forms.css'],
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class TeamAccounts {
  private readonly api: AccountApi = inject(AccountApi);
  private readonly destroyRef: DestroyRef = inject(DestroyRef);
  protected readonly listStatus: typeof AccountListStatus = AccountListStatus;
  protected readonly userRole: typeof UserRole = UserRole;
  protected readonly status: WritableSignal<AccountListStatus> = signal(AccountListStatus.Loading);
  protected readonly users: WritableSignal<readonly AccountUser[]> = signal([]);
  protected readonly submitting: WritableSignal<boolean> = signal(false);
  protected readonly attempted: WritableSignal<boolean> = signal(false);
  protected readonly errorMessage: WritableSignal<string | null> = signal(null);
  protected readonly successMessage: WritableSignal<string | null> = signal(null);
  protected readonly form: FormGroup<AccountControls> = new FormGroup<AccountControls>({
    display_name: new FormControl('', {
      nonNullable: true,
      validators: [Validators.required, Validators.pattern(/\S/), Validators.maxLength(100)],
    }),
    email: new FormControl('', {
      nonNullable: true,
      validators: [Validators.required, Validators.email, Validators.maxLength(254)],
    }),
    password: new FormControl('', {
      nonNullable: true,
      validators: [Validators.required, Validators.minLength(12), Validators.maxLength(128)],
    }),
    role: new FormControl(UserRole.Coach, { nonNullable: true, validators: [Validators.required] }),
  });

  constructor() {
    this.loadAccounts();
  }

  protected loadAccounts(): void {
    this.status.set(AccountListStatus.Loading);
    this.api
      .listAccounts()
      .pipe(takeUntilDestroyed(this.destroyRef))
      .subscribe({
        next: (listing: AccountListing): void => {
          this.users.set(listing.users);
          this.status.set(AccountListStatus.Ready);
        },
        error: (): void => this.status.set(AccountListStatus.Error),
      });
  }

  protected invalid(control: FormControl<string>): boolean {
    return this.attempted() && control.invalid;
  }

  protected createAccount(): void {
    if (this.submitting()) return;
    this.form.controls.display_name.setValue(this.form.controls.display_name.value.trim());
    this.form.controls.email.setValue(this.form.controls.email.value.trim());
    this.attempted.set(true);
    this.errorMessage.set(null);
    this.successMessage.set(null);
    if (this.form.invalid) {
      this.errorMessage.set(
        'Check the highlighted fields. Passwords must contain 12–128 characters.',
      );
      return;
    }
    const request: CreateAccountRequest = this.form.getRawValue();
    this.submitting.set(true);
    this.api
      .createAccount(request)
      .pipe(
        finalize((): void => this.submitting.set(false)),
        takeUntilDestroyed(this.destroyRef),
      )
      .subscribe({
        next: (user: AccountUser): void => {
          this.users.update((users: readonly AccountUser[]): readonly AccountUser[] => [
            ...users,
            user,
          ]);
          this.successMessage.set(`Account created for ${user.display_name}.`);
          this.form.reset();
          this.attempted.set(false);
        },
        error: (error: unknown): void =>
          this.errorMessage.set(
            authErrorMessage(
              error,
              'Unable to create this account. Check the details and try again.',
            ),
          ),
      });
  }
}
