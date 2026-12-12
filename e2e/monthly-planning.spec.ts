import {
  expect,
  test,
  type APIResponse,
  type Locator,
  type PlaywrightTestArgs,
  type Response,
  type TestInfo,
} from '@playwright/test';

import { signIn } from './helpers/accounts.js';
import { openMoreDestination } from './helpers/navigation.js';
import { CatalogCollection, readCatalogRecord, sessionCsrfToken } from './helpers/catalog.js';
import {
  PlanAction,
  PlanStatus,
  PlanningScenario,
  createPlanningFixture,
  lastDateOfMonth,
  lessonById,
  lessonsForSlot,
  mondayDates,
  openPlanningMonth,
  parseMonthlyPlan,
  participantFor,
  performPlanAction,
  planningMonth,
  readMonthlyPlan,
  readPublishedLessons,
  updateFixtureFee,
  type MonthlyPlan,
  type PlannedLesson,
  type PlannedParticipant,
  type PlanningFixture,
  type PlanningStudent,
  type PublishedLesson,
} from './helpers/planning.js';

test.beforeEach(async ({ page }: Pick<PlaywrightTestArgs, 'page'>): Promise<void> => {
  await signIn(page);
});

test('reviews dated enrolments, preserves exclusions through closures and rebuilding, then freezes the month', async ({
  page,
}: Pick<PlaywrightTestArgs, 'page'>, testInfo: TestInfo): Promise<void> => {
  test.setTimeout(90_000);
  const fixture: PlanningFixture = await createPlanningFixture(page.request, testInfo);
  const month: string = planningMonth(testInfo, PlanningScenario.Lifecycle);
  const dates: readonly string[] = mondayDates(month);
  const excludedStudent: PlanningStudent = fixture.students[0];
  const includedStudent: PlanningStudent = fixture.students[1];
  await openPlanningMonth(page, month);
  await expect(
    page.getByRole('heading', { name: 'Month not prepared', exact: true }),
  ).toBeVisible();
  const initial: MonthlyPlan = await performPlanAction(
    page,
    month,
    PlanAction.Generate,
    (): Promise<void> => page.getByRole('button', { name: 'Prepare draft', exact: true }).click(),
  );
  expect(initial.month).toBe(month);
  expect(initial.status).toBe(PlanStatus.Draft);
  expect(initial.business_timezone).toBe('Asia/Singapore');
  expect(initial.currency).toBe('SGD');
  const initialLessons: readonly PlannedLesson[] = lessonsForSlot(initial, fixture.slot.id);
  expect(initialLessons.map((lesson: PlannedLesson): string => lesson.local_date)).toEqual(dates);
  initialLessons.forEach((lesson: PlannedLesson): void => {
    expect(lesson).toMatchObject({
      title: fixture.slotName,
      source_active: true,
      is_closed: false,
      participant_count: 2,
      fee_amount_minor: 6500,
      venue_name: null,
    });
    expect(Date.parse(lesson.starts_at)).toBe(Date.parse(`${lesson.local_date}T11:00:00Z`));
    expect(Date.parse(lesson.ends_at)).toBe(Date.parse(`${lesson.local_date}T12:00:00Z`));
    expect(participantFor(lesson, excludedStudent.id)).toMatchObject({
      included: true,
      effective_included: true,
      billing_frequency: excludedStudent.billing_frequency,
    });
    expect(participantFor(lesson, includedStudent.id)).toMatchObject({
      included: true,
      effective_included: true,
      billing_frequency: includedStudent.billing_frequency,
    });
  });
  const originalLessonIds: string[] = initialLessons
    .map((lesson: PlannedLesson): string => lesson.id)
    .sort();
  const originalParticipantIds: string[] = initialLessons
    .flatMap((lesson: PlannedLesson): string[] =>
      lesson.participants.map((participant: PlannedParticipant): string => participant.id),
    )
    .sort();
  const unpublished: readonly PublishedLesson[] = await readPublishedLessons(page.request);
  expect(
    unpublished.filter((lesson: PublishedLesson): boolean => originalLessonIds.includes(lesson.id)),
  ).toEqual([]);

  await page.getByText('Lesson details and planning tools', { exact: true }).click();
  const finalLesson: PlannedLesson = initialLessons[initialLessons.length - 1];
  const finalArticle: Locator = page.locator(`article[data-lesson-id="${finalLesson.id}"]`);
  const excludedCheckbox: Locator = finalArticle.getByRole('checkbox', {
    name: excludedStudent.name,
    exact: true,
  });
  const includedCheckbox: Locator = finalArticle.getByRole('checkbox', {
    name: includedStudent.name,
    exact: true,
  });
  await expect(excludedCheckbox).toBeChecked();
  await expect(includedCheckbox).toBeChecked();
  const selected: MonthlyPlan = await performPlanAction(
    page,
    month,
    PlanAction.Selections,
    (): Promise<void> => excludedCheckbox.uncheck(),
  );
  const selectedLesson: PlannedLesson = lessonById(selected, finalLesson.id);
  expect(selectedLesson.participant_count).toBe(1);
  expect(participantFor(selectedLesson, excludedStudent.id).included).toBe(false);
  expect(
    await readCatalogRecord(page.request, CatalogCollection.Students, excludedStudent.id),
  ).toMatchObject({
    recurring_slot_ids: [fixture.slot.id],
  });

  const closures: Locator = page.getByRole('form', { name: 'Class closures', exact: true });
  await closures.getByLabel('Start date', { exact: true }).fill(finalLesson.local_date);
  await closures.getByLabel('End date', { exact: true }).fill(lastDateOfMonth(month));
  await closures.getByLabel('Class', { exact: true }).selectOption(fixture.slot.id);
  const closed: MonthlyPlan = await performPlanAction(
    page,
    month,
    PlanAction.Closures,
    (): Promise<void> => closures.getByRole('button', { name: 'Close dates', exact: true }).click(),
  );
  const closedLesson: PlannedLesson = lessonById(closed, finalLesson.id);
  expect(closedLesson.is_closed).toBe(true);
  expect(closedLesson.participant_count).toBe(0);
  expect(participantFor(closedLesson, includedStudent.id)).toMatchObject({
    included: true,
    effective_included: false,
  });
  expect(participantFor(closedLesson, excludedStudent.id)).toMatchObject({
    included: false,
    effective_included: false,
  });

  const rebuilt: MonthlyPlan = await performPlanAction(
    page,
    month,
    PlanAction.Generate,
    (): Promise<void> =>
      page.getByRole('button', { name: 'Rebuild from current defaults', exact: true }).click(),
  );
  const rebuiltLessons: readonly PlannedLesson[] = lessonsForSlot(rebuilt, fixture.slot.id);
  expect(rebuiltLessons.map((lesson: PlannedLesson): string => lesson.id).sort()).toEqual(
    originalLessonIds,
  );
  expect(
    rebuiltLessons
      .flatMap((lesson: PlannedLesson): string[] =>
        lesson.participants.map((participant: PlannedParticipant): string => participant.id),
      )
      .sort(),
  ).toEqual(originalParticipantIds);
  await expect(excludedCheckbox).not.toBeChecked();
  await expect(includedCheckbox).toBeChecked();
  await closures.getByLabel('Start date', { exact: true }).fill(finalLesson.local_date);
  await closures.getByLabel('End date', { exact: true }).fill(lastDateOfMonth(month));
  await closures.getByLabel('Class', { exact: true }).selectOption(fixture.slot.id);
  const reopened: MonthlyPlan = await performPlanAction(
    page,
    month,
    PlanAction.Closures,
    (): Promise<void> =>
      closures.getByRole('button', { name: 'Reopen dates', exact: true }).click(),
  );
  const reopenedLesson: PlannedLesson = lessonById(reopened, finalLesson.id);
  expect(reopenedLesson).toMatchObject({ is_closed: false, participant_count: 1 });
  expect(participantFor(reopenedLesson, excludedStudent.id)).toMatchObject({
    included: false,
    effective_included: false,
  });
  expect(participantFor(reopenedLesson, includedStudent.id)).toMatchObject({
    included: true,
    effective_included: true,
  });

  await expect(closures).toBeVisible();
  expect(
    await page.evaluate((): boolean => document.documentElement.scrollWidth <= window.innerWidth),
  ).toBe(true);

  const confirmed: MonthlyPlan = await performPlanAction(
    page,
    month,
    PlanAction.Confirm,
    async (): Promise<void> => {
      await page.getByRole('button', { name: /^Confirm [A-Za-z]+$/, exact: false }).click();
      await page.getByRole('dialog').getByRole('button', { name: 'Confirm anyway' }).click();
    },
  );
  expect(confirmed.status).toBe(PlanStatus.Confirmed);
  await expect(excludedCheckbox).toBeDisabled();
  await expect(
    page.getByRole('button', { name: 'Rebuild from current defaults', exact: true }),
  ).toBeDisabled();
  await expect(closures).toHaveCount(0);
  await updateFixtureFee(page.request, fixture, 7200);
  const csrfToken: string = await sessionCsrfToken(page.request);
  const blockedRebuild: APIResponse = await page.request.post(
    `/api/v1/monthly-plans/${month}/generate`,
    {
      headers: { 'X-CSRF-Token': csrfToken },
      data: { version: confirmed.version },
    },
  );
  expect(blockedRebuild.status()).toBe(409);
  const rebuildError: unknown = await blockedRebuild.json();
  expect(rebuildError).toMatchObject({ code: 'conflict' });
  const blockedSelection: APIResponse = await page.request.put(
    `/api/v1/monthly-plans/${month}/selections`,
    {
      headers: { 'X-CSRF-Token': csrfToken },
      data: {
        version: confirmed.version,
        selections: [{ lesson_id: finalLesson.id, student_id: excludedStudent.id, included: true }],
      },
    },
  );
  expect(blockedSelection.status()).toBe(409);
  expect(await readMonthlyPlan(page.request, month)).toEqual(confirmed);

  await page.getByRole('button', { name: 'Calendar', exact: true }).click();
  await expect(page.getByRole('heading', { name: 'Calendar', exact: true })).toBeVisible();
  await page.locator('.month-options > summary').click();
  await page.getByLabel('Month', { exact: true }).fill(month);
  await page.getByLabel('Month', { exact: true }).press('Tab');
  const published: readonly PublishedLesson[] = await readPublishedLessons(page.request);
  const ownPublished: readonly PublishedLesson[] = published.filter(
    (lesson: PublishedLesson): boolean => originalLessonIds.includes(lesson.id),
  );
  expect(ownPublished.map((lesson: PublishedLesson): string => lesson.id).sort()).toEqual(
    originalLessonIds,
  );
  expect(
    ownPublished.find((lesson: PublishedLesson): boolean => lesson.id === finalLesson.id)
      ?.participant_count,
  ).toBe(1);
  await page.locator(`button[data-date="${finalLesson.local_date}"]`).click();
  const publishedArticle: Locator = page.locator(`article[data-lesson-id="${finalLesson.id}"]`);
  await expect(publishedArticle).toContainText(fixture.slotName);
  await expect(publishedArticle).toContainText('1 student');
  expect(
    await page.evaluate((): boolean => document.documentElement.scrollWidth <= window.innerWidth),
  ).toBe(true);

  await openMoreDestination(page, 'Monthly planning');
  await performPlanAction(page, month, PlanAction.Reopen, () =>
    page.getByRole('button', { name: 'Re-open plan', exact: true }).click(),
  );
  const group: Locator = page
    .locator('.reply-class')
    .filter({ has: page.getByText(fixture.slotName, { exact: true }) });
  await group.locator(':scope > summary').click();
  await group.getByText('Lesson dates', { exact: true }).click();
  const last: Locator = group.locator('.plan-date').last();
  await last.locator('summary').click();
  await performPlanAction(page, month, PlanAction.Closures, () =>
    last.getByRole('button', { name: 'Skip lesson' }).click(),
  );
  expect(
    (await readPublishedLessons(page.request)).some(
      (item: PublishedLesson): boolean => item.id === finalLesson.id,
    ),
  ).toBe(true);
  await performPlanAction(page, month, PlanAction.Confirm, async (): Promise<void> => {
    await page.getByRole('button', { name: /^Confirm [A-Za-z]+$/ }).click();
    await page.getByRole('dialog').getByRole('button', { name: 'Confirm anyway' }).click();
  });
  const revised: readonly PublishedLesson[] = await readPublishedLessons(page.request);
  expect(revised.some((item: PublishedLesson): boolean => item.id === finalLesson.id)).toBe(false);
  expect(
    revised.filter((item: PublishedLesson): boolean => originalLessonIds.includes(item.id)),
  ).toHaveLength(originalLessonIds.length - 1);
});

test('a stale selection save preserves local choices until the owner reloads the latest plan', async ({
  page,
}: Pick<PlaywrightTestArgs, 'page'>, testInfo: TestInfo): Promise<void> => {
  const fixture: PlanningFixture = await createPlanningFixture(page.request, testInfo);
  const month: string = planningMonth(testInfo, PlanningScenario.Conflict);
  await openPlanningMonth(page, month);
  const initial: MonthlyPlan = await performPlanAction(
    page,
    month,
    PlanAction.Generate,
    (): Promise<void> => page.getByRole('button', { name: 'Prepare draft', exact: true }).click(),
  );
  const lesson: PlannedLesson = lessonsForSlot(initial, fixture.slot.id)[0];
  const article: Locator = page.locator(`article[data-lesson-id="${lesson.id}"]`);
  const remoteStudent: PlanningStudent = fixture.students[0];
  const localStudent: PlanningStudent = fixture.students[1];
  const localChoice: Locator = article.getByRole('checkbox', {
    name: localStudent.name,
    exact: true,
  });
  const remoteChoice: Locator = article.getByRole('checkbox', {
    name: remoteStudent.name,
    exact: true,
  });
  await page.getByText('Lesson details and planning tools', { exact: true }).click();
  const csrfToken: string = await sessionCsrfToken(page.request);
  const remoteResponse: APIResponse = await page.request.put(
    `/api/v1/monthly-plans/${month}/selections`,
    {
      headers: { 'X-CSRF-Token': csrfToken },
      data: {
        version: initial.version,
        selections: [{ lesson_id: lesson.id, student_id: remoteStudent.id, included: false }],
      },
    },
  );
  expect(remoteResponse.status()).toBe(200);
  const remotePayload: unknown = await remoteResponse.json();
  const remote: MonthlyPlan = parseMonthlyPlan(remotePayload);
  const staleResponsePromise: Promise<Response> = page.waitForResponse(
    (response: Response): boolean =>
      new URL(response.url()).pathname === `/api/v1/monthly-plans/${month}/selections` &&
      response.request().method() === 'PUT',
  );
  await localChoice.uncheck();
  const staleResponse: Response = await staleResponsePromise;
  expect(staleResponse.status()).toBe(409);
  const stalePayload: unknown = await staleResponse.json();
  expect(stalePayload).toMatchObject({ code: 'stale_version' });
  await expect(page.getByRole('alert')).toBeVisible();
  await expect(localChoice).not.toBeChecked();
  await expect(remoteChoice).toBeChecked();
  await expect(page.getByRole('button', { name: 'Save selections', exact: true })).toBeDisabled();
  expect(await readMonthlyPlan(page.request, month)).toEqual(remote);

  await page.getByRole('button', { name: 'Reload latest', exact: true }).click();
  await expect(localChoice).toBeChecked();
  await expect(remoteChoice).not.toBeChecked();
  const saved: MonthlyPlan = await performPlanAction(
    page,
    month,
    PlanAction.Selections,
    (): Promise<void> => localChoice.uncheck(),
  );
  expect(saved.version).toBe(remote.version + 1);
  expect(lessonsForSlot(saved, fixture.slot.id)[0].participant_count).toBe(0);
});
