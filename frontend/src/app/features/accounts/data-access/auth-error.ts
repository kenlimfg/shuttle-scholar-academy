import { HttpErrorResponse } from '@angular/common/http';

export function authErrorMessage(error: unknown, fallback: string): string {
  if (!(error instanceof HttpErrorResponse)) {
    return fallback;
  }
  if (error.status === 0) {
    return 'Unable to reach the application. Check your connection and try again.';
  }
  const body: unknown = error.error;
  if (typeof body === 'object' && body !== null && 'detail' in body) {
    const detail: unknown = body.detail;
    if (typeof detail === 'string') {
      return detail;
    }
  }
  return fallback;
}
