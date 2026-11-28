import { Routes } from '@angular/router';

export const routes: Routes = [
  {
    path: '',
    loadComponent: () =>
      import('./features/scheduling/pages/lesson-schedule/lesson-schedule').then(
        (module) => module.LessonSchedule,
      ),
  },
  { path: '**', redirectTo: '' },
];
