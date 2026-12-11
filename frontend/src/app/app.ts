import {
  ChangeDetectionStrategy,
  Component,
  computed,
  DestroyRef,
  effect,
  HostListener,
  inject,
  signal,
  Signal,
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

interface NavigationItem {
  readonly view: WorkspaceView;
  readonly label: string;
  readonly description?: string;
}

interface NavigationGroup {
  readonly label: string;
  readonly items: readonly NavigationItem[];
}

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
  protected readonly everydayItems: readonly NavigationItem[] = [
    { view: WorkspaceView.Schedule, label: 'Calendar' },
    { view: WorkspaceView.RegularClasses, label: 'Regular classes' },
    { view: WorkspaceView.Resources, label: 'Settings' },
  ];
  protected readonly moreGroups: readonly NavigationGroup[] = [
    {
      label: 'Lessons',
      items: [
        { view: WorkspaceView.MonthlyPlanning, label: 'Monthly planning' },
        { view: WorkspaceView.Attendance, label: 'Attendance' },
        { view: WorkspaceView.Reconciliation, label: 'Missed lessons' },
      ],
    },
    {
      label: 'Academy',
      items: [
        { view: WorkspaceView.Billing, label: 'Billing' },
        {
          view: WorkspaceView.Reporting,
          label: 'Figures',
          description: 'Income, costs and profit',
        },
        { view: WorkspaceView.Accounts, label: 'Manage accounts' },
      ],
    },
  ];
  protected readonly activeView: WritableSignal<WorkspaceView> = signal(WorkspaceView.Schedule);
  protected readonly activeSection: Signal<WorkspaceView> = computed((): WorkspaceView => {
    const view: WorkspaceView = this.activeView();
    if (view === WorkspaceView.Students) return WorkspaceView.Resources;
    if (view === WorkspaceView.LessonResources) return WorkspaceView.MonthlyPlanning;
    return view;
  });
  protected readonly inMoreSection: Signal<boolean> = computed(
    (): boolean =>
      !this.everydayItems.some(
        (item: NavigationItem): boolean => item.view === this.activeSection(),
      ),
  );
  protected readonly activeTab: Signal<WorkspaceView> = computed((): WorkspaceView => {
    const section: WorkspaceView = this.activeSection();
    if (section === WorkspaceView.Accounts) return WorkspaceView.Resources;
    return this.inMoreSection() ? WorkspaceView.Schedule : section;
  });
  protected readonly moreOpen: WritableSignal<boolean> = signal(false);
  protected readonly signingOut: WritableSignal<boolean> = signal(false);
  protected readonly signOutError: WritableSignal<string | null> = signal(null);
  protected readonly pendingWorkspaceChanges: WritableSignal<boolean> = signal(false);

  constructor() {
    effect((): void => {
      if (this.auth.state().status !== AuthStatus.SignedIn) {
        this.activeView.set(WorkspaceView.Schedule);
        this.moreOpen.set(false);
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
        this.moreOpen.set(false);
      });
    });
    this.auth.restoreSession();
  }

  protected toggleMore(): void {
    if (!this.pendingWorkspaceChanges()) this.moreOpen.update((open: boolean): boolean => !open);
  }

  @HostListener('window:beforeunload', ['$event'])
  protected protectPendingChanges(event: BeforeUnloadEvent): void {
    if (this.pendingWorkspaceChanges()) event.preventDefault();
  }

  protected navigateTo(view: WorkspaceView): void {
    if (this.pendingWorkspaceChanges()) return;
    this.navigation.clearRequest();
    this.activeView.set(view);
    this.moreOpen.set(false);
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
