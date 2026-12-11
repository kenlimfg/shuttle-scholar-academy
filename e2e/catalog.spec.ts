import {
  expect,
  test,
  type Locator,
  type PlaywrightTestArgs,
  type Response,
  type TestInfo,
} from '@playwright/test';

import { signIn } from './helpers/accounts.js';
import {
  CatalogCollection,
  createVenue,
  openCatalog,
  readCatalogRecord,
  saveCatalogForm,
  uniqueCatalogSuffix,
  updateVenue,
  type CatalogRecord,
  type VenueInput,
  type VenueRecord,
} from './helpers/catalog.js';

test.beforeEach(async ({ page }: Pick<PlaywrightTestArgs, 'page'>): Promise<void> => {
  await signIn(page);
});

test('an owner can configure resources and maintain a student with a regular class', async ({
  page,
}: Pick<PlaywrightTestArgs, 'page'>, testInfo: TestInfo): Promise<void> => {
  test.setTimeout(60_000);
  const suffix: string = uniqueCatalogSuffix(testInfo);
  const venueName: string = `Fictional hall ${suffix}`;
  const classTypeName: string = `Fictional group ${suffix}`;
  const courtName: string = `Fictional court ${suffix}`;
  const coachName: string = `Fictional assistant ${suffix}`;
  const slotName: string = `Monday group ${suffix}`;
  const studentName: string = `Fictional student ${suffix}`;

  await openCatalog(page, CatalogCollection.Venues);
  await page.getByRole('button', { name: 'New venue', exact: true }).click();
  const venueForm: Locator = page.getByRole('form', { name: 'Venue details', exact: true });
  await venueForm.getByLabel('Venue name', { exact: true }).fill(venueName);
  await venueForm.getByLabel('Address', { exact: true }).fill('Fictional training location');
  await venueForm.getByLabel('Notes', { exact: true }).fill('Browser demonstration venue');
  const venue: CatalogRecord = await saveCatalogForm(page, venueForm, CatalogCollection.Venues);
  await expect(page.getByRole('article', { name: venueName, exact: true })).toBeVisible();

  await openCatalog(page, CatalogCollection.ClassTypes);
  await page.getByRole('button', { name: 'New class type', exact: true }).click();
  const classTypeForm: Locator = page.getByRole('form', {
    name: 'Class type details',
    exact: true,
  });
  await classTypeForm.getByLabel('Class type name', { exact: true }).fill(classTypeName);
  await classTypeForm.getByLabel('Description', { exact: true }).fill('Fictional weekly group');
  await classTypeForm.getByLabel('Fee (SGD)', { exact: true }).fill('65.00');
  await classTypeForm.getByLabel('Fee unit', { exact: true }).selectOption('lesson');
  await classTypeForm.getByLabel('Fee charged per', { exact: true }).selectOption('student');
  await classTypeForm.getByLabel('Players per court', { exact: true }).fill('6');
  await classTypeForm.getByLabel('Players per coach', { exact: true }).fill('6');
  const classType: CatalogRecord = await saveCatalogForm(
    page,
    classTypeForm,
    CatalogCollection.ClassTypes,
  );
  await expect(page.getByRole('article', { name: classTypeName, exact: true })).toBeVisible();
  expect(
    await readCatalogRecord(page.request, CatalogCollection.ClassTypes, classType.id),
  ).toMatchObject({
    fee_amount_minor: 6500,
    fee_unit: 'lesson',
    fee_scope: 'student',
    players_per_court: 6,
    players_per_coach: 6,
  });

  await openCatalog(page, CatalogCollection.Courts);
  await page.getByRole('button', { name: 'New court', exact: true }).click();
  const courtForm: Locator = page.getByRole('form', { name: 'Court details', exact: true });
  await courtForm.getByLabel('Court name', { exact: true }).fill(courtName);
  await courtForm.getByLabel('Venue', { exact: true }).selectOption({ label: venueName });
  await courtForm.getByLabel('Court type', { exact: true }).fill('Premium');
  await courtForm.getByLabel('Hourly rate (SGD)', { exact: true }).fill('40.00');
  const court: CatalogRecord = await saveCatalogForm(page, courtForm, CatalogCollection.Courts);
  await expect(page.getByRole('article', { name: courtName, exact: true })).toBeVisible();
  expect(await readCatalogRecord(page.request, CatalogCollection.Courts, court.id)).toMatchObject({
    venue_id: venue.id,
    court_type: 'Premium',
    hourly_rate_minor: 4000,
  });

  await openCatalog(page, CatalogCollection.Venues);
  const venueArticle: Locator = page.getByRole('article', { name: venueName, exact: true });
  const archiveResponsePromise: Promise<Response> = page.waitForResponse(
    (response: Response): boolean =>
      new URL(response.url()).pathname === `/api/v1/venues/${venue.id}` &&
      response.request().method() === 'PUT',
  );
  await venueArticle.getByRole('button', { name: 'Archive', exact: true }).click();
  const archiveResponse: Response = await archiveResponsePromise;
  expect(archiveResponse.status()).toBe(409);
  const dependencyError: unknown = await archiveResponse.json();
  expect(dependencyError).toMatchObject({ code: 'conflict' });
  await expect(page.getByRole('alert')).toContainText(/active courts/i);
  await expect(page.getByRole('button', { name: 'Reload latest', exact: true })).toHaveCount(0);
  await expect(venueArticle.getByRole('button', { name: 'Archive', exact: true })).toBeEnabled();
  expect(await readCatalogRecord(page.request, CatalogCollection.Venues, venue.id)).toMatchObject({
    is_active: true,
    version: venue.version,
  });

  await openCatalog(page, CatalogCollection.Coaches);
  await page.getByRole('button', { name: 'New coach', exact: true }).click();
  const coachForm: Locator = page.getByRole('form', { name: 'Coach details', exact: true });
  await coachForm.getByLabel('Coach name', { exact: true }).fill(coachName);
  await coachForm.getByLabel('Email', { exact: true }).fill(`assistant-${suffix}@example.com`);
  await coachForm.getByLabel('Rate (SGD)', { exact: true }).fill('');
  await coachForm.getByLabel('Rate unit', { exact: true }).selectOption('hour');
  await saveCatalogForm(page, coachForm, CatalogCollection.Coaches);
  await expect(page.getByRole('article', { name: coachName, exact: true })).toContainText(
    'Not set',
  );

  await openCatalog(page, CatalogCollection.RecurringSlots);
  await page.getByRole('button', { name: 'New regular class', exact: true }).click();
  const slotForm: Locator = page.getByRole('form', { name: 'Regular class details', exact: true });
  await slotForm.getByLabel('Class name', { exact: true }).fill(slotName);
  await slotForm.getByLabel('Class type', { exact: true }).selectOption({ label: classTypeName });
  await slotForm.getByLabel('Venue', { exact: true }).selectOption({ label: venueName });
  await slotForm.getByLabel('Weekday', { exact: true }).selectOption('1');
  await slotForm.getByLabel('Start time', { exact: true }).fill('19:00');
  await slotForm.getByLabel('Duration (minutes)', { exact: true }).fill('120');
  const slot: CatalogRecord = await saveCatalogForm(
    page,
    slotForm,
    CatalogCollection.RecurringSlots,
  );
  await expect(page.getByRole('article', { name: slotName, exact: true })).toBeVisible();
  expect(
    await readCatalogRecord(page.request, CatalogCollection.RecurringSlots, slot.id),
  ).toMatchObject({
    class_type_id: classType.id,
    venue_id: venue.id,
    weekday: 1,
    start_time: '19:00',
    duration_minutes: 120,
  });

  await openCatalog(page, CatalogCollection.Students);
  await page.getByRole('button', { name: 'New student', exact: true }).click();
  const studentForm: Locator = page.getByRole('form', { name: 'Student details', exact: true });
  await studentForm.getByLabel('Student name', { exact: true }).fill(studentName);
  await studentForm.getByLabel('Guardian name', { exact: true }).fill('Fictional Guardian');
  await studentForm
    .getByLabel('Guardian email', { exact: true })
    .fill(`guardian-${suffix}@example.com`);
  await studentForm.getByLabel('Age group', { exact: true }).fill('Child');
  await studentForm.getByLabel('Level', { exact: true }).fill('Beginner');
  await studentForm.getByLabel('Billing frequency', { exact: true }).selectOption('monthly');
  await studentForm.getByRole('checkbox', { name: slotName, exact: false }).check();
  const student: CatalogRecord = await saveCatalogForm(
    page,
    studentForm,
    CatalogCollection.Students,
  );
  const studentArticle: Locator = page.getByRole('article', { name: studentName, exact: true });
  await expect(studentArticle).toBeVisible();
  expect(
    await readCatalogRecord(page.request, CatalogCollection.Students, student.id),
  ).toMatchObject({
    name: studentName,
    guardian_name: 'Fictional Guardian',
    guardian_email: `guardian-${suffix}@example.com`,
    age_group: 'Child',
    level: 'Beginner',
    billing_frequency: 'monthly',
    recurring_slot_ids: [slot.id],
  });

  await studentArticle.getByRole('button', { name: 'Edit', exact: true }).click();
  await studentForm.getByLabel('Billing frequency', { exact: true }).selectOption('after_lesson');
  await studentForm
    .getByLabel('Notes', { exact: true })
    .fill('Bring the fictional practice racket.');
  const editedStudent: CatalogRecord = await saveCatalogForm(
    page,
    studentForm,
    CatalogCollection.Students,
    student.id,
  );
  expect(editedStudent.version).toBe(student.version + 1);
  await page.reload();
  await openCatalog(page, CatalogCollection.Students);
  await studentArticle.getByRole('button', { name: 'Edit', exact: true }).click();
  await expect(studentForm.getByLabel('Billing frequency', { exact: true })).toHaveValue(
    'after_lesson',
  );
  await expect(studentForm.getByLabel('Notes', { exact: true })).toHaveValue(
    'Bring the fictional practice racket.',
  );
  await expect(studentForm.getByRole('checkbox', { name: slotName, exact: false })).toBeChecked();
  await studentForm.getByRole('button', { name: 'Cancel', exact: true }).click();

  await studentArticle.getByRole('button', { name: 'Archive', exact: true }).click();
  await expect(studentArticle).toHaveCount(0);
  expect(
    await readCatalogRecord(page.request, CatalogCollection.Students, student.id),
  ).toMatchObject({
    is_active: false,
    recurring_slot_ids: [slot.id],
  });
  await page.getByRole('checkbox', { name: 'Show inactive', exact: true }).check();
  await studentArticle.getByRole('button', { name: 'Restore', exact: true }).click();
  await expect(studentArticle.getByRole('button', { name: 'Archive', exact: true })).toBeVisible();
  expect(
    await readCatalogRecord(page.request, CatalogCollection.Students, student.id),
  ).toMatchObject({
    is_active: true,
    billing_frequency: 'after_lesson',
    recurring_slot_ids: [slot.id],
  });
  await openCatalog(page, CatalogCollection.RecurringSlots);
  const regularClass: Locator = page.getByRole('article', { name: slotName, exact: true });
  await regularClass.locator('summary').click();
  await regularClass
    .getByRole('button', { name: `Remove ${studentName} from ${slotName}` })
    .click();
  await expect(regularClass.locator('summary')).toHaveText('Usual students (0)');
  await regularClass.getByLabel('Add an existing student').selectOption(student.id);
  await regularClass.getByRole('button', { name: 'Add to class' }).click();
  await expect(regularClass.locator('summary')).toHaveText('Usual students (1)');
  expect(
    await readCatalogRecord(page.request, CatalogCollection.Students, student.id),
  ).toMatchObject({
    billing_frequency: 'after_lesson',
    notes: 'Bring the fictional practice racket.',
    recurring_slot_ids: [slot.id],
  });
  expect(
    await page.evaluate((): boolean => document.documentElement.scrollWidth <= window.innerWidth),
  ).toBe(true);
});

test('a conflicting update preserves the draft until the owner reloads the latest record', async ({
  page,
}: Pick<PlaywrightTestArgs, 'page'>, testInfo: TestInfo): Promise<void> => {
  const suffix: string = uniqueCatalogSuffix(testInfo);
  const original: VenueInput = {
    name: `Conflict venue ${suffix}`,
    address: 'Original fictional address',
    notes: 'Original notes',
    is_active: true,
  };
  const venue: VenueRecord = await createVenue(page.request, original);
  await openCatalog(page, CatalogCollection.Venues);
  await page
    .getByRole('article', { name: original.name, exact: true })
    .getByRole('button', { name: 'Edit', exact: true })
    .click();
  const form: Locator = page.getByRole('form', { name: 'Venue details', exact: true });
  await form.getByLabel('Address', { exact: true }).fill('Unsaved local address');
  await form.getByLabel('Notes', { exact: true }).fill('Unsaved local notes');
  const remote: VenueInput = {
    ...original,
    address: 'Address saved by another operator',
    notes: 'Notes saved by another operator',
  };
  const latest: VenueRecord = await updateVenue(page.request, venue, remote);
  const conflictResponsePromise: Promise<Response> = page.waitForResponse(
    (response: Response): boolean =>
      new URL(response.url()).pathname === `/api/v1/venues/${venue.id}` &&
      response.request().method() === 'PUT',
  );
  await form.getByRole('button', { name: 'Save', exact: true }).click();
  expect((await conflictResponsePromise).status()).toBe(409);
  await expect(page.getByRole('alert')).toContainText('Your edits are still here');
  await expect(form.getByLabel('Address', { exact: true })).toHaveValue('Unsaved local address');
  await expect(form.getByLabel('Notes', { exact: true })).toHaveValue('Unsaved local notes');
  await expect(form.getByRole('button', { name: 'Save', exact: true })).toBeDisabled();
  expect(await readCatalogRecord(page.request, CatalogCollection.Venues, venue.id)).toMatchObject({
    version: latest.version,
    address: remote.address,
    notes: remote.notes,
  });

  await page.getByRole('button', { name: 'Reload latest', exact: true }).click();
  await expect(form.getByLabel('Address', { exact: true })).toHaveValue(remote.address);
  await expect(form.getByLabel('Notes', { exact: true })).toHaveValue(remote.notes);
  await expect(form.getByRole('button', { name: 'Save', exact: true })).toBeEnabled();
  await form.getByLabel('Notes', { exact: true }).fill('Reviewed after the conflict');
  const saved: CatalogRecord = await saveCatalogForm(
    page,
    form,
    CatalogCollection.Venues,
    venue.id,
  );
  expect(saved.version).toBe(latest.version + 1);
});

test('an unknown coaching rate remains distinct from an explicit zero rate', async ({
  page,
}: Pick<PlaywrightTestArgs, 'page'>, testInfo: TestInfo): Promise<void> => {
  const name: string = `Rate example ${uniqueCatalogSuffix(testInfo)}`;
  await openCatalog(page, CatalogCollection.Coaches);
  await page.getByRole('button', { name: 'New coach', exact: true }).click();
  const form: Locator = page.getByRole('form', { name: 'Coach details', exact: true });
  await form.getByLabel('Coach name', { exact: true }).fill(name);
  await form.getByLabel('Rate unit', { exact: true }).selectOption('lesson');
  await form.getByLabel('Rate (SGD)', { exact: true }).fill('');
  const coach: CatalogRecord = await saveCatalogForm(page, form, CatalogCollection.Coaches);
  const article: Locator = page.getByRole('article', { name, exact: true });
  await expect(article).toContainText('Not set');
  expect(await readCatalogRecord(page.request, CatalogCollection.Coaches, coach.id)).toMatchObject({
    rate_amount_minor: null,
    rate_unit: 'lesson',
  });

  await article.getByRole('button', { name: 'Edit', exact: true }).click();
  await expect(form.getByLabel('Rate (SGD)', { exact: true })).toHaveValue('');
  await form.getByLabel('Rate (SGD)', { exact: true }).fill('0');
  await saveCatalogForm(page, form, CatalogCollection.Coaches, coach.id);
  await expect(article).toContainText('SGD 0.00');
  await expect(article).not.toContainText('Not set');
  await page.reload();
  await openCatalog(page, CatalogCollection.Coaches);
  await article.getByRole('button', { name: 'Edit', exact: true }).click();
  await expect(form.getByLabel('Rate (SGD)', { exact: true })).toHaveValue('0.00');
  expect(await readCatalogRecord(page.request, CatalogCollection.Coaches, coach.id)).toMatchObject({
    rate_amount_minor: 0,
  });
  await form.getByLabel('Rate (SGD)', { exact: true }).fill('');
  await saveCatalogForm(page, form, CatalogCollection.Coaches, coach.id);
  await expect(article).toContainText('Not set');
  expect(await readCatalogRecord(page.request, CatalogCollection.Coaches, coach.id)).toMatchObject({
    rate_amount_minor: null,
  });
});
