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
import { FormControl, FormGroup, ReactiveFormsModule, Validators } from '@angular/forms';
import { finalize } from 'rxjs';

import { authErrorMessage } from '../../data-access/auth-error';
import {
  AuthState,
  AuthStatus,
  BootstrapRequest,
  SignInRequest,
} from '../../data-access/auth.models';
import { AuthService } from '../../data-access/auth.service';

interface SetupControls {
  readonly business_name: FormControl<string>;
  readonly display_name: FormControl<string>;
  readonly email: FormControl<string>;
  readonly password: FormControl<string>;
}

interface SignInControls {
  readonly email: FormControl<string>;
  readonly password: FormControl<string>;
}

@Component({
  selector: 'app-auth-gate',
  imports: [ReactiveFormsModule],
  templateUrl: './auth-gate.html',
  styleUrls: ['./auth-gate.css', '../../ui/account-forms.css'],
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class AuthGate {
  protected readonly auth: AuthService = inject(AuthService);
  private readonly destroyRef: DestroyRef = inject(DestroyRef);
  protected readonly authStatus: typeof AuthStatus = AuthStatus;
  protected readonly submitting: WritableSignal<boolean> = signal(false);
  protected readonly attempted: WritableSignal<boolean> = signal(false);
  protected readonly errorMessage: WritableSignal<string | null> = signal(null);
  protected readonly sessionMessage: Signal<string | null> = computed((): string | null => {
    const state: AuthState = this.auth.state();
    return state.status === AuthStatus.SignedOut ? state.message : null;
  });

  protected readonly setupForm: FormGroup<SetupControls> = new FormGroup<SetupControls>({
    business_name: new FormControl('', {
      nonNullable: true,
      validators: [Validators.required, Validators.pattern(/\S/), Validators.maxLength(120)],
    }),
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
  });
  protected readonly signInForm: FormGroup<SignInControls> = new FormGroup<SignInControls>({
    email: new FormControl('', {
      nonNullable: true,
      validators: [Validators.required, Validators.email, Validators.maxLength(254)],
    }),
    password: new FormControl('', {
      nonNullable: true,
      validators: [Validators.required, Validators.maxLength(128)],
    }),
  });

  protected invalid(control: FormControl<string>): boolean {
    return this.attempted() && control.invalid;
  }

  protected submitSetup(): void {
    if (this.submitting()) return;
    this.setupForm.controls.business_name.setValue(
      this.setupForm.controls.business_name.value.trim(),
    );
    this.setupForm.controls.display_name.setValue(
      this.setupForm.controls.display_name.value.trim(),
    );
    this.setupForm.controls.email.setValue(this.setupForm.controls.email.value.trim());
    this.attempted.set(true);
    this.errorMessage.set(null);
    if (this.setupForm.invalid) {
      this.errorMessage.set(
        'Check the highlighted fields. Passwords must contain 12–128 characters.',
      );
      return;
    }
    const request: BootstrapRequest = this.setupForm.getRawValue();
    this.submitting.set(true);
    this.auth
      .bootstrap(request)
      .pipe(
        finalize((): void => this.submitting.set(false)),
        takeUntilDestroyed(this.destroyRef),
      )
      .subscribe({
        next: (): void => this.setupForm.reset(),
        error: (error: unknown): void =>
          this.errorMessage.set(
            authErrorMessage(
              error,
              'Unable to create your account. Check the details and try again.',
            ),
          ),
      });
  }

  protected submitSignIn(): void {
    if (this.submitting()) return;
    this.signInForm.controls.email.setValue(this.signInForm.controls.email.value.trim());
    this.attempted.set(true);
    this.errorMessage.set(null);
    if (this.signInForm.invalid) {
      this.errorMessage.set('Enter a valid email address and your password.');
      return;
    }
    const request: SignInRequest = this.signInForm.getRawValue();
    this.submitting.set(true);
    this.auth
      .signIn(request)
      .pipe(
        finalize((): void => this.submitting.set(false)),
        takeUntilDestroyed(this.destroyRef),
      )
      .subscribe({
        next: (): void => this.signInForm.controls.password.reset(),
        error: (error: unknown): void =>
          this.errorMessage.set(
            authErrorMessage(error, 'Unable to sign in. Check your email and password.'),
          ),
      });
  }
}
