import { HttpErrorResponse, HttpEvent, HttpHandlerFn, HttpRequest } from '@angular/common/http';
import { inject } from '@angular/core';
import { catchError, Observable, throwError } from 'rxjs';

import { AuthSession } from './auth.models';
import { AuthService } from './auth.service';

export function authInterceptor(
  request: HttpRequest<unknown>,
  next: HttpHandlerFn,
): Observable<HttpEvent<unknown>> {
  const requestUrl: URL = new URL(request.url, window.location.origin);
  const isLocalApi: boolean =
    requestUrl.origin === window.location.origin && requestUrl.pathname.startsWith('/api/v1/');

  if (!isLocalApi) {
    return next(request);
  }

  const auth: AuthService = inject(AuthService);
  const session: AuthSession | null = auth.session();
  const isSafeMethod: boolean = ['GET', 'HEAD', 'OPTIONS'].includes(request.method);
  const authenticatedRequest: HttpRequest<unknown> =
    session && !isSafeMethod
      ? request.clone({ setHeaders: { 'X-CSRF-Token': session.csrf_token } })
      : request;
  const isSessionEntryRequest: boolean = [
    '/api/v1/auth/status',
    '/api/v1/auth/session',
    '/api/v1/auth/login',
    '/api/v1/auth/bootstrap',
  ].includes(requestUrl.pathname);

  return next(authenticatedRequest).pipe(
    catchError((error: unknown): Observable<never> => {
      if (error instanceof HttpErrorResponse && error.status === 401 && !isSessionEntryRequest) {
        auth.expireSession();
      }
      return throwError((): unknown => error);
    }),
  );
}
