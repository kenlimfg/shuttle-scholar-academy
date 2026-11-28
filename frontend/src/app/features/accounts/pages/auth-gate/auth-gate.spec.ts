import { provideHttpClient } from '@angular/common/http';
import {
  HttpTestingController,
  provideHttpClientTesting,
  TestRequest,
} from '@angular/common/http/testing';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { afterEach, beforeEach, describe, expect, it } from 'vitest';

import { AuthSession, AuthStatus, DataMode, UserRole } from '../../data-access/auth.models';
import { AuthService } from '../../data-access/auth.service';
import { AuthGate } from './auth-gate';

const ownerSession: AuthSession = {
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

describe('Account setup and sign-in forms', (): void => {
  let fixture: ComponentFixture<AuthGate>;
  let element: HTMLElement;
  let auth: AuthService;
  let http: HttpTestingController;

  beforeEach((): void => {
    TestBed.configureTestingModule({
      imports: [AuthGate],
      providers: [provideHttpClient(), provideHttpClientTesting()],
    });
    auth = TestBed.inject(AuthService);
    http = TestBed.inject(HttpTestingController);
    fixture = TestBed.createComponent(AuthGate);
    element = fixture.nativeElement as HTMLElement;
    fixture.detectChanges();
  });

  afterEach((): void => http.verify());

  async function openSetupForm(): Promise<void> {
    auth.restoreSession();
    http
      .expectOne('/api/v1/auth/status')
      .flush({ setup_required: true, data_mode: DataMode.Sample });
    await fixture.whenStable();
  }

  async function openSignInForm(): Promise<void> {
    auth.restoreSession();
    http
      .expectOne('/api/v1/auth/status')
      .flush({ setup_required: false, data_mode: DataMode.Sample });
    http.expectOne('/api/v1/auth/session').flush(null, { status: 401, statusText: 'Unauthorized' });
    await fixture.whenStable();
  }

  function fillInput(selector: string, value: string): void {
    const input: HTMLInputElement | null = element.querySelector<HTMLInputElement>(selector);
    if (!input) throw new Error(`Missing input: ${selector}`);
    input.value = value;
    input.dispatchEvent(new Event('input', { bubbles: true }));
    fixture.detectChanges();
  }

  function submitForm(): void {
    const form: HTMLFormElement | null = element.querySelector('form');
    if (!form) throw new Error('Missing account form');
    form.dispatchEvent(new Event('submit', { bubbles: true, cancelable: true }));
    fixture.detectChanges();
  }

  it('starts with empty credentials and prevents short setup passwords from being submitted', async (): Promise<void> => {
    await openSetupForm();
    expect(element.querySelector<HTMLInputElement>('#setup-password')?.value).toBe('');
    fillInput('#setup-business', 'Sample Academy');
    fillInput('#setup-name', 'Sample Owner');
    fillInput('#setup-email', 'owner@example.test');
    fillInput('#setup-password', 'too-short');
    submitForm();
    http.expectNone('/api/v1/auth/bootstrap');
    expect(element.querySelector('[role="alert"]')?.textContent).toContain('12–128 characters');
    expect(element.querySelector('#setup-password')?.getAttribute('aria-invalid')).toBe('true');
  });

  it('creates an owner with trimmed profile fields and clears the password after success', async (): Promise<void> => {
    await openSetupForm();
    fillInput('#setup-business', ' Sample Academy ');
    fillInput('#setup-name', ' Sample Owner ');
    fillInput('#setup-email', ' owner@example.test ');
    fillInput('#setup-password', 'test-only-password');
    submitForm();
    const request: TestRequest = http.expectOne('/api/v1/auth/bootstrap');
    const submittedBody: unknown = request.request.body;
    expect(submittedBody).toEqual({
      business_name: 'Sample Academy',
      display_name: 'Sample Owner',
      email: 'owner@example.test',
      password: 'test-only-password',
    });
    expect(element.querySelector('fieldset')?.disabled).toBe(true);
    request.flush(ownerSession, { status: 201, statusText: 'Created' });
    await fixture.whenStable();
    expect(auth.state().status).toBe(AuthStatus.SignedIn);
    expect(element.querySelector('input[type="password"]')).toBeNull();
  });

  it('announces invalid credentials and allows the coach to correct and resubmit them', async (): Promise<void> => {
    await openSignInForm();
    fillInput('#signin-email', 'owner@example.test');
    fillInput('#signin-password', 'incorrect-password');
    submitForm();
    http
      .expectOne('/api/v1/auth/login')
      .flush({ detail: 'Invalid email or password.' }, { status: 401, statusText: 'Unauthorized' });
    await fixture.whenStable();
    expect(element.querySelector('[role="alert"]')?.textContent).toContain(
      'Invalid email or password.',
    );
    expect(element.querySelector('fieldset')?.disabled).toBe(false);
    fillInput('#signin-password', 'test-only-password');
    submitForm();
    http.expectOne('/api/v1/auth/login').flush(ownerSession);
    await fixture.whenStable();
    expect(auth.state().status).toBe(AuthStatus.SignedIn);
  });

  it('retries workspace discovery after a connection failure', async (): Promise<void> => {
    auth.restoreSession();
    http.expectOne('/api/v1/auth/status').error(new ProgressEvent('error'));
    await fixture.whenStable();
    expect(element.querySelector('[role="alert"]')?.textContent).toContain(
      'Unable to open your workspace',
    );
    element.querySelector<HTMLButtonElement>('button')?.click();
    http
      .expectOne('/api/v1/auth/status')
      .flush({ setup_required: false, data_mode: DataMode.Sample });
    http.expectOne('/api/v1/auth/session').flush(null, { status: 401, statusText: 'Unauthorized' });
    await fixture.whenStable();
    expect(element.querySelector('h1')?.textContent).toBe('Sign in');
    expect(element.querySelector('#signin-email')).not.toBeNull();
  });
});
