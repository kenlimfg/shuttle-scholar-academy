import {
  ChangeDetectionStrategy,
  Component,
  DestroyRef,
  effect,
  inject,
  signal,
  untracked,
  WritableSignal,
} from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { RouterOutlet } from '@angular/router';
import { finalize } from 'rxjs';

import { authErrorMessage } from './features/accounts/data-access/auth-error';
import { AuthStatus, DataMode, UserRole } from './features/accounts/data-access/auth.models';
import { AuthService } from './features/accounts/data-access/auth.service';
import { AuthGate } from './features/accounts/pages/auth-gate/auth-gate';
import { TeamAccounts } from './features/accounts/pages/team-accounts/team-accounts';
import { Resources } from './features/academy/pages/resources/resources';
import { RegularClasses } from './features/academy/pages/regular-classes/regular-classes';
import { MonthlyPlanning } from './features/planning/pages/monthly-planning/monthly-planning';
import { LessonResources } from './features/planning/pages/lesson-resources/lesson-resources';
import { LessonAttendance } from './features/attendance/pages/lesson-attendance/lesson-attendance';
import { Billing } from './features/billing/pages/billing/billing';
import { Reconciliation } from './features/reconciliation/pages/reconciliation/reconciliation';
import { Reporting } from './features/reporting/pages/reporting/reporting';
import type { LessonSchedule } from './features/scheduling/pages/lesson-schedule/lesson-schedule';
import { WorkspaceNavigation, WorkspaceRequest, WorkspaceView } from './workspace-navigation';

@Component({
  selector: 'app-root',
  imports: [
    RouterOutlet,
    AuthGate,
    TeamAccounts,
    Resources,
    RegularClasses,
    MonthlyPlanning,
    LessonResources,
    LessonAttendance,
    Billing,
    Reconciliation,
    Reporting,
  ],
  templateUrl: './app.html',
  styleUrl: './app.css',
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class App {
  protected readonly auth: AuthService = inject(AuthService);
  private readonly destroyRef: DestroyRef = inject(DestroyRef);
  private readonly navigation: WorkspaceNavigation = inject(WorkspaceNavigation);
  protected readonly authStatus: typeof AuthStatus = AuthStatus;
  protected readonly dataMode: typeof DataMode = DataMode;
  protected readonly userRole: typeof UserRole = UserRole;
  protected readonly workspaceView: typeof WorkspaceView = WorkspaceView;
  protected readonly activeView: WritableSignal<WorkspaceView> = signal(WorkspaceView.Schedule);
  protected readonly signingOut: WritableSignal<boolean> = signal(false);
  protected readonly signOutError: WritableSignal<string | null> = signal(null);
  protected readonly pendingWorkspaceChanges: WritableSignal<boolean> = signal(false);

  constructor() {
    effect((): void => {
      if (this.auth.state().status !== AuthStatus.SignedIn) {
        this.activeView.set(WorkspaceView.Schedule);
        this.signOutError.set(null);
        this.pendingWorkspaceChanges.set(false);
        this.navigation.reset();
      }
    });
    effect((): void => {
      const request: WorkspaceRequest | null = this.navigation.request();
      if (!request) return;
      untracked((): void => {
        if (this.pendingWorkspaceChanges() || this.auth.session()?.user.role !== UserRole.Owner) {
          this.navigation.clearRequest();
          return;
        }
        this.activeView.set(request.view);
      });
    });
    this.auth.restoreSession();
  }

  protected toggleAccounts(): void {
    this.navigateTo(
      this.activeView() === WorkspaceView.Accounts
        ? WorkspaceView.Schedule
        : WorkspaceView.Accounts,
    );
  }

  protected navigateTo(view: WorkspaceView): void {
    if (this.pendingWorkspaceChanges()) return;
    this.navigation.clearRequest();
    this.activeView.set(view);
  }

  protected onScheduleActivated(schedule: LessonSchedule): void {
    schedule.pendingChangesChange.subscribe((pending: boolean): void => {
      this.pendingWorkspaceChanges.set(pending);
    });
  }

  protected signOut(): void {
    if (this.signingOut() || this.pendingWorkspaceChanges()) return;
    this.signingOut.set(true);
    this.signOutError.set(null);
    this.auth
      .signOut()
      .pipe(
        finalize((): void => this.signingOut.set(false)),
        takeUntilDestroyed(this.destroyRef),
      )
      .subscribe({
        next: (): void => this.activeView.set(WorkspaceView.Schedule),
        error: (error: unknown): void =>
          this.signOutError.set(authErrorMessage(error, 'Unable to sign out. Please try again.')),
      });
  }
}
