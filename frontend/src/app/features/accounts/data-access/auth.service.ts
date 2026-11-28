import { HttpClient, HttpErrorResponse } from '@angular/common/http';
import {
  computed,
  DestroyRef,
  inject,
  Injectable,
  Signal,
  signal,
  WritableSignal,
} from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { catchError, map, Observable, of, switchMap, tap, throwError } from 'rxjs';

import {
  AuthSession,
  AuthState,
  AuthStatus,
  BootstrapRequest,
  DataMode,
  SetupStatusResponse,
  SignInRequest,
} from './auth.models';

@Injectable({ providedIn: 'root' })
export class AuthService {
  private readonly http: HttpClient = inject(HttpClient);
  private readonly destroyRef: DestroyRef = inject(DestroyRef);
  private readonly authState: WritableSignal<AuthState> = signal<AuthState>({
    status: AuthStatus.Loading,
    dataMode: null,
  });

  readonly state: Signal<AuthState> = this.authState.asReadonly();
  readonly session: Signal<AuthSession | null> = computed((): AuthSession | null => {
    const state: AuthState = this.authState();
    return state.status === AuthStatus.SignedIn ? state.session : null;
  });

  restoreSession(): void {
    const dataMode: DataMode | null = this.authState().dataMode;
    this.authState.set({ status: AuthStatus.Loading, dataMode });

    this.http
      .get<SetupStatusResponse>('/api/v1/auth/status')
      .pipe(
        switchMap((status: SetupStatusResponse): Observable<AuthState> => {
          if (status.setup_required) {
            return of<AuthState>({ status: AuthStatus.SetupRequired, dataMode: status.data_mode });
          }

          return this.http.get<AuthSession>('/api/v1/auth/session').pipe(
            map((session: AuthSession): AuthState => this.signedInState(session)),
            catchError((error: unknown): Observable<AuthState> => {
              if (error instanceof HttpErrorResponse && error.status === 401) {
                return of<AuthState>({
                  status: AuthStatus.SignedOut,
                  dataMode: status.data_mode,
                  message: null,
                });
              }
              return throwError((): unknown => error);
            }),
          );
        }),
        takeUntilDestroyed(this.destroyRef),
      )
      .subscribe({
        next: (state: AuthState): void => this.authState.set(state),
        error: (): void => this.authState.set({ status: AuthStatus.Unavailable, dataMode }),
      });
  }

  bootstrap(request: BootstrapRequest): Observable<AuthSession> {
    return this.http
      .post<AuthSession>('/api/v1/auth/bootstrap', request)
      .pipe(tap((session: AuthSession): void => this.authState.set(this.signedInState(session))));
  }

  signIn(request: SignInRequest): Observable<AuthSession> {
    return this.http
      .post<AuthSession>('/api/v1/auth/login', request)
      .pipe(tap((session: AuthSession): void => this.authState.set(this.signedInState(session))));
  }

  signOut(): Observable<void> {
    const dataMode: DataMode | null = this.authState().dataMode;
    return this.http.post<void>('/api/v1/auth/logout', {}).pipe(
      catchError((error: unknown): Observable<void> => {
        if (error instanceof HttpErrorResponse && error.status === 401) {
          return of(undefined);
        }
        return throwError((): unknown => error);
      }),
      tap((): void => {
        this.authState.set({ status: AuthStatus.SignedOut, dataMode, message: null });
      }),
    );
  }

  expireSession(): void {
    this.authState.set({
      status: AuthStatus.SignedOut,
      dataMode: this.authState().dataMode,
      message: 'Your session expired. Sign in again.',
    });
  }

  private signedInState(session: AuthSession): AuthState {
    return { status: AuthStatus.SignedIn, dataMode: session.data_mode, session };
  }
}
