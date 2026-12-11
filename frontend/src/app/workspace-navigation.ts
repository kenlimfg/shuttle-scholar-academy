import { Injectable, Signal, signal, WritableSignal } from '@angular/core';

export enum WorkspaceView {
  Schedule = 'schedule',
  Accounts = 'accounts',
  Students = 'students',
  Resources = 'resources',
  RegularClasses = 'regularClasses',
  MonthlyPlanning = 'monthlyPlanning',
  LessonResources = 'lessonResources',
  Attendance = 'attendance',
  Billing = 'billing',
  Reconciliation = 'reconciliation',
  Reporting = 'reporting',
}

export interface LessonContext {
  readonly month: string;
  readonly lessonId: string;
}

export interface WorkspaceRequest {
  readonly view: WorkspaceView;
  readonly lesson: LessonContext | null;
}

@Injectable({ providedIn: 'root' })
export class WorkspaceNavigation {
  private readonly requestedView: WritableSignal<WorkspaceRequest | null> = signal(null);
  readonly request: Signal<WorkspaceRequest | null> = this.requestedView.asReadonly();
  readonly calendarMonth: WritableSignal<string | null> = signal(null);
  readonly calendarDay: WritableSignal<string | null> = signal(null);
  readonly calendarDayOpen: WritableSignal<boolean> = signal(false);
  readonly planningMonth: WritableSignal<string | null> = signal(null);

  navigate(view: WorkspaceView, lesson?: LessonContext): void {
    this.requestedView.set({ view, lesson: lesson ?? null });
  }

  lessonFor(view: WorkspaceView): LessonContext | null {
    const request: WorkspaceRequest | null = this.request();
    return request?.view === view ? request.lesson : null;
  }

  clearRequest(): void {
    this.requestedView.set(null);
  }

  reset(): void {
    this.clearRequest();
    this.calendarMonth.set(null);
    this.calendarDay.set(null);
    this.calendarDayOpen.set(false);
    this.planningMonth.set(null);
  }
}
