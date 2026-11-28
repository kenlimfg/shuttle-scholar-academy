import {
  HttpClient,
  HttpErrorResponse,
  provideHttpClient,
  withInterceptors,
} from '@angular/common/http';
import {
  HttpTestingController,
  provideHttpClientTesting,
  TestRequest,
} from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';
import { afterEach, beforeEach, describe, expect, it } from 'vitest';

import { authInterceptor } from './auth.interceptor';
import { AuthSession, AuthStatus, DataMode, UserRole } from './auth.models';
import { AuthService } from './auth.service';

const sessionResponse: AuthSession = {
  user: {
    id: 'owner-1',
    email: 'owner@example.test',
    display_name: 'Sample Owner',
    business_id: 'business-1',
    role: UserRole.Owner,
  },
  csrf_token: 'test-csrf-token',
  data_mode: DataMode.Sample,
};

describe('Local account sessions', (): void => {
  let auth: AuthService;
  let http: HttpTestingController;
  let client: HttpClient;

  beforeEach((): void => {
    TestBed.configureTestingModule({
      providers: [
        provideHttpClient(withInterceptors([authInterceptor])),
        provideHttpClientTesting(),
      ],
    });
    auth = TestBed.inject(AuthService);
    http = TestBed.inject(HttpTestingController);
    client = TestBed.inject(HttpClient);
  });

  afterEach((): void => http.verify());

  function signInForTest(): void {
    auth.signIn({ email: 'owner@example.test', password: 'test-only-password' }).subscribe();
    http.expectOne('/api/v1/auth/login').flush(sessionResponse);
  }

  function restoreSignedOutSession(): void {
    auth.restoreSession();
    http
      .expectOne('/api/v1/auth/status')
      .flush({ setup_required: false, data_mode: DataMode.Sample });
    http
      .expectOne('/api/v1/auth/session')
      .flush({ detail: 'Not signed in' }, { status: 401, statusText: 'Unauthorized' });
  }

  it('requires owner setup without requesting protected data when no business exists', (): void => {
    auth.restoreSession();
    expect(auth.state().status).toBe(AuthStatus.Loading);
    http
      .expectOne('/api/v1/auth/status')
      .flush({ setup_required: true, data_mode: DataMode.Sample });
    expect(auth.state()).toEqual({ status: AuthStatus.SetupRequired, dataMode: DataMode.Sample });
    expect(auth.session()).toBeNull();
    http.expectNone('/api/v1/auth/session');
    http.expectNone('/api/v1/lessons');
  });

  it('restores an existing cookie session on reload', (): void => {
    auth.restoreSession();
    http
      .expectOne('/api/v1/auth/status')
      .flush({ setup_required: false, data_mode: DataMode.Sample });
    const request: TestRequest = http.expectOne('/api/v1/auth/session');
    expect(request.request.headers.has('X-CSRF-Token')).toBe(false);
    request.flush(sessionResponse);
    expect(auth.state().status).toBe(AuthStatus.SignedIn);
    expect(auth.session()).toEqual(sessionResponse);
  });

  it('shows signed out for a missing session and preserves live mode metadata', (): void => {
    auth.restoreSession();
    http
      .expectOne('/api/v1/auth/status')
      .flush({ setup_required: false, data_mode: DataMode.Live });
    http.expectOne('/api/v1/auth/session').flush(null, { status: 401, statusText: 'Unauthorized' });
    expect(auth.state()).toEqual({
      status: AuthStatus.SignedOut,
      dataMode: DataMode.Live,
      message: null,
    });
    http.expectNone('/api/v1/auth/status');
  });

  it('distinguishes an unavailable server from signed out and allows a retry', (): void => {
    auth.restoreSession();
    http.expectOne('/api/v1/auth/status').flush(null, { status: 503, statusText: 'Unavailable' });
    expect(auth.state().status).toBe(AuthStatus.Unavailable);
    restoreSignedOutSession();
    expect(auth.state().status).toBe(AuthStatus.SignedOut);
  });

  it('sends explicit setup details and accepts the newly created session', (): void => {
    auth
      .bootstrap({
        business_name: 'Sample Academy',
        display_name: 'Sample Owner',
        email: 'owner@example.test',
        password: 'test-only-password',
      })
      .subscribe();
    const request: TestRequest = http.expectOne('/api/v1/auth/bootstrap');
    expect(request.request.method).toBe('POST');
    expect(request.request.headers.has('X-CSRF-Token')).toBe(false);
    const submittedBody: unknown = request.request.body;
    expect(submittedBody).toEqual({
      business_name: 'Sample Academy',
      display_name: 'Sample Owner',
      email: 'owner@example.test',
      password: 'test-only-password',
    });
    request.flush(sessionResponse, { status: 201, statusText: 'Created' });
    expect(auth.session()).toEqual(sessionResponse);
  });

  it('does not treat a rejected sign-in as an expired authenticated session', (): void => {
    restoreSignedOutSession();
    let receivedError: unknown;
    auth.signIn({ email: 'owner@example.test', password: 'incorrect-password' }).subscribe({
      error: (error: unknown): void => {
        receivedError = error;
      },
    });
    http
      .expectOne('/api/v1/auth/login')
      .flush({ detail: 'Invalid credentials' }, { status: 401, statusText: 'Unauthorized' });
    expect(receivedError).toBeInstanceOf(HttpErrorResponse);
    expect(auth.state()).toEqual({
      status: AuthStatus.SignedOut,
      dataMode: DataMode.Sample,
      message: null,
    });
  });

  it('adds CSRF only to unsafe requests to the same application API', (): void => {
    signInForTest();
    client.post('/api/v1/auth/users', {}).subscribe();
    const unsafeRequest: TestRequest = http.expectOne('/api/v1/auth/users');
    expect(unsafeRequest.request.headers.get('X-CSRF-Token')).toBe(sessionResponse.csrf_token);
    unsafeRequest.flush({});

    client.get('/api/v1/lessons').subscribe();
    const safeRequest: TestRequest = http.expectOne('/api/v1/lessons');
    expect(safeRequest.request.headers.has('X-CSRF-Token')).toBe(false);
    safeRequest.flush({});

    client.post('https://outside.example.test/api/v1/anything', {}).subscribe();
    const outsideRequest: TestRequest = http.expectOne(
      'https://outside.example.test/api/v1/anything',
    );
    expect(outsideRequest.request.headers.has('X-CSRF-Token')).toBe(false);
    outsideRequest.flush({});
  });

  it('clears an expired session when a protected request returns 401', (): void => {
    signInForTest();
    client.get('/api/v1/lessons').subscribe({ error: (): void => undefined });
    http.expectOne('/api/v1/lessons').flush(null, { status: 401, statusText: 'Unauthorized' });
    expect(auth.session()).toBeNull();
    expect(auth.state()).toEqual({
      status: AuthStatus.SignedOut,
      dataMode: DataMode.Sample,
      message: 'Your session expired. Sign in again.',
    });
    http.expectNone('/api/v1/auth/session');
  });

  it('keeps the session after a failed logout, then clears it after a successful retry', (): void => {
    signInForTest();
    auth.signOut().subscribe({ error: (): void => undefined });
    const failedRequest: TestRequest = http.expectOne('/api/v1/auth/logout');
    expect(failedRequest.request.headers.get('X-CSRF-Token')).toBe(sessionResponse.csrf_token);
    failedRequest.flush(null, { status: 503, statusText: 'Unavailable' });
    expect(auth.session()).toEqual(sessionResponse);

    auth.signOut().subscribe();
    http.expectOne('/api/v1/auth/logout').flush(null, { status: 204, statusText: 'No Content' });
    expect(auth.state()).toEqual({
      status: AuthStatus.SignedOut,
      dataMode: DataMode.Sample,
      message: null,
    });
    expect(auth.session()).toBeNull();
  });

  it('finishes signing out when the server reports that the session has already expired', (): void => {
    signInForTest();
    auth.signOut().subscribe();
    http.expectOne('/api/v1/auth/logout').flush(null, { status: 401, statusText: 'Unauthorized' });
    expect(auth.state().status).toBe(AuthStatus.SignedOut);
    expect(auth.session()).toBeNull();
  });
});
