import {
  expect,
  test,
  type Locator,
  type Page,
  type PlaywrightTestArgs,
  type Response,
  type TestInfo,
} from '@playwright/test';

import { signIn } from './helpers/accounts.js';
import {
  AssignmentStatus,
  ResourceKind,
  ResourceRateUnit,
  createResourceFixture,
  enrollSeventhStudent,
  openLessonResources,
  readResourceDetails,
  saveResourceChanges,
  updateResourceDetails,
  type ResourceDetail,
  type ResourceFixture,
} from './helpers/lesson-resources.js';
import { ownerNavigationLabels } from './helpers/navigation.js';
import {
  PlanAction,
  PlanningScenario,
  lessonsForSlot,
  openPlanningMonth,
  performPlanAction,
  planningMonth,
  type MonthlyPlan,
  type PlannedLesson,
} from './helpers/planning.js';

test.beforeEach(async ({ page }: Pick<PlaywrightTestArgs, 'page'>): Promise<void> => {
  await signIn(page);
});

function savedResourceState(details: ResourceDetail): Readonly<Record<string, unknown>> {
  // Candidate suggestions reflect catalog edits from other concurrent browser fixtures.
  return {
    lesson: details['lesson'],
    version: details.version,
    players_per_court: details['players_per_court'],
    players_per_coach: details['players_per_coach'],
    players_per_court_override: details['players_per_court_override'],
    players_per_coach_override: details['players_per_coach_override'],
    capacity: details['capacity'],
    assignments: details['assignments'],
    costs: details['costs'],
  };
}

async function expectCapacity(
  page: Page,
  required: number,
  confirmed: number,
  proposed: number,
  shortfall: number,
  plannedShortfall: number,
): Promise<void> {
  const expectedValues: Readonly<Record<string, number>> = {
    Required: required,
    Confirmed: confirmed,
    Proposed: proposed,
    Shortfall: shortfall,
    'Shortfall after proposals': plannedShortfall,
  };
  for (const name of ['Court capacity', 'Coach capacity']) {
    const region: Locator = page.getByRole('region', { name, exact: true });
    for (const [label, value] of Object.entries(expectedValues)) {
      await expect(region.getByText(label, { exact: true }).locator('..').locator('dd')).toHaveText(
        String(value),
      );
    }
  }
}

async function expectResourceNavigation(page: Page, disabled: boolean): Promise<void> {
  const labels: readonly string[] = [
    ...ownerNavigationLabels,
    'Dates & students',
    'Lesson resources',
  ];
  const controls: Locator[] = labels.map((label: string): Locator =>
    page.getByRole('button', { name: label, exact: true }),
  );
  controls.push(
    page.getByLabel('Resource month', { exact: true }),
    page.getByLabel('Lesson', { exact: true }),
  );
  for (const control of controls) {
    if (disabled) await expect(control).toBeDisabled();
    else await expect(control).toBeEnabled();
  }
}

test('the seventh student needs another court and coach, with proposals, costs, and manual confirmation', async ({
  page,
}: Pick<PlaywrightTestArgs, 'page'>, testInfo: TestInfo): Promise<void> => {
  test.setTimeout(90_000);
  const fixture: ResourceFixture = await createResourceFixture(page.request, testInfo);
  const month: string = planningMonth(testInfo, PlanningScenario.ResourcesLifecycle);
  await openPlanningMonth(page, month);
  const initial: MonthlyPlan = await performPlanAction(
    page,
    month,
    PlanAction.Generate,
    (): Promise<void> => page.getByRole('button', { name: 'Prepare draft', exact: true }).click(),
  );
  const lesson: PlannedLesson = lessonsForSlot(initial, fixture.slot.id)[0];
  expect(lesson.participant_count).toBe(6);
  await openLessonResources(page, month, lesson.id);

  for (const resource of [fixture.firstCourt, fixture.firstCoach]) {
    await page.getByRole('button', { name: `Propose ${resource.name}`, exact: true }).click();
    const assignment: Locator = page.getByRole('article', {
      name: `${resource.name} assignment`,
      exact: true,
    });
    await expect(assignment).toContainText('Proposal pending save');
    await expect(
      assignment.getByLabel(`Rate unit for ${resource.name}`, { exact: true }),
    ).toHaveValue(ResourceRateUnit.Hour);
    await assignment.getByRole('button', { name: 'Confirm manually', exact: true }).click();
    await expect(assignment).toContainText('Confirmation pending save');
  }
  const baseline: ResourceDetail = await saveResourceChanges(page, lesson.id);
  expect(baseline).toMatchObject({
    costs: {
      confirmed: { known_amount_minor: 10000, unknown_count: 0, total_amount_minor: 10000 },
      proposed: { known_amount_minor: 0, unknown_count: 0, total_amount_minor: 0 },
    },
  });
  await expectCapacity(page, 1, 1, 0, 0, 0);
  await expect(
    page.getByLabel(`Rate unit for ${fixture.firstCourt.name}`, { exact: true }),
  ).toHaveValue(ResourceRateUnit.Hour);
  await expect(page.getByRole('region', { name: 'Confirmed costs', exact: true })).toContainText(
    'SGD 100.00',
  );

  await enrollSeventhStudent(page.request, fixture);
  await openPlanningMonth(page, month);
  await page.getByText('Lesson details and planning tools', { exact: true }).click();
  const rebuilt: MonthlyPlan = await performPlanAction(
    page,
    month,
    PlanAction.Generate,
    (): Promise<void> =>
      page.getByRole('button', { name: 'Rebuild from current defaults', exact: true }).click(),
  );
  expect(lessonsForSlot(rebuilt, fixture.slot.id)[0]).toMatchObject({
    id: lesson.id,
    participant_count: 7,
  });
  await openLessonResources(page, month, lesson.id);
  await expectCapacity(page, 2, 1, 0, 1, 1);
  await page
    .getByRole('button', { name: `Propose ${fixture.secondCourt.name}`, exact: true })
    .click();
  await page
    .getByRole('button', { name: `Propose ${fixture.secondCoach.name}`, exact: true })
    .click();
  await expectResourceNavigation(page, true);
  await expect(
    page.getByRole('region', { name: 'Estimated resource costs', exact: true }),
  ).toContainText(/Known subtotal change from saved resources:\s*\+SGD 30\.00/);
  const proposed: ResourceDetail = await saveResourceChanges(page, lesson.id);
  expect(proposed).toMatchObject({
    assignments: expect.arrayContaining([
      expect.objectContaining({
        resource_id: fixture.secondCourt.id,
        status: AssignmentStatus.Proposed,
        estimated_cost_minor: 3000,
      }),
      expect.objectContaining({
        resource_id: fixture.secondCoach.id,
        status: AssignmentStatus.Proposed,
        rate_amount_minor: null,
        estimated_cost_minor: null,
      }),
    ]),
    costs: {
      confirmed: { total_amount_minor: 10000 },
      proposed: { known_amount_minor: 3000, unknown_count: 1, total_amount_minor: null },
      total: { known_amount_minor: 13000, unknown_count: 1, total_amount_minor: null },
    },
  });
  await expectCapacity(page, 2, 1, 1, 1, 0);
  const secondCourt: Locator = page.getByRole('article', {
    name: `${fixture.secondCourt.name} assignment`,
    exact: true,
  });
  const secondCoach: Locator = page.getByRole('article', {
    name: `${fixture.secondCoach.name} assignment`,
    exact: true,
  });
  await expect(secondCourt).toContainText('Proposed');
  await expect(
    secondCoach.getByLabel(`Rate for ${fixture.secondCoach.name} (SGD)`, { exact: true }),
  ).toHaveValue('');
  await expect(
    secondCoach.getByLabel(`Rate unit for ${fixture.secondCoach.name}`, { exact: true }),
  ).toHaveValue(ResourceRateUnit.Lesson);
  await expect(page.getByRole('region', { name: 'Proposed costs', exact: true })).toContainText(
    'SGD 30.00',
  );
  await expect(page.getByRole('region', { name: 'Total costs', exact: true })).toContainText(
    'Incomplete',
  );

  const overlap: PlannedLesson = lessonsForSlot(rebuilt, fixture.overlappingSlot.id)[0];
  const overlapResources: ResourceDetail = await readResourceDetails(page.request, overlap.id);
  await updateResourceDetails(page.request, overlap.id, {
    version: overlapResources.version,
    players_per_court_override: null,
    players_per_coach_override: null,
    assignments: [
      {
        kind: ResourceKind.Court,
        resource_id: fixture.secondCourt.id,
        status: AssignmentStatus.Confirmed,
        rate_override: null,
      },
      {
        kind: ResourceKind.Coach,
        resource_id: fixture.secondCoach.id,
        status: AssignmentStatus.Confirmed,
        rate_override: null,
      },
    ],
  });
  await page.reload();
  await openLessonResources(page, month, lesson.id);
  await expect(secondCourt).toContainText(fixture.overlappingSlot.name);
  await expect(secondCoach).toContainText(fixture.overlappingSlot.name);
  await expect(secondCourt).toContainText('Proposed');
  await secondCoach
    .getByLabel(`Rate for ${fixture.secondCoach.name} (SGD)`, { exact: true })
    .fill('0');
  await secondCoach
    .getByLabel(`Rate unit for ${fixture.secondCoach.name}`, { exact: true })
    .selectOption(ResourceRateUnit.Hour);
  await secondCourt.getByRole('button', { name: 'Confirm manually', exact: true }).click();
  await secondCoach.getByRole('button', { name: 'Confirm manually', exact: true }).click();
  expect(
    await page.evaluate((): boolean => document.documentElement.scrollWidth <= window.innerWidth),
  ).toBe(true);
  const confirmed: ResourceDetail = await saveResourceChanges(page, lesson.id);
  expect(confirmed).toMatchObject({
    assignments: expect.arrayContaining([
      expect.objectContaining({
        resource_id: fixture.secondCourt.id,
        status: AssignmentStatus.Confirmed,
        conflicts: expect.arrayContaining([expect.objectContaining({ lesson_id: overlap.id })]),
      }),
      expect.objectContaining({
        resource_id: fixture.secondCoach.id,
        status: AssignmentStatus.Confirmed,
        rate_override: { amount_minor: 0, unit: ResourceRateUnit.Hour },
        estimated_cost_minor: 0,
      }),
    ]),
    costs: {
      confirmed: { known_amount_minor: 13000, unknown_count: 0, total_amount_minor: 13000 },
      proposed: { known_amount_minor: 0, unknown_count: 0, total_amount_minor: 0 },
      total: { total_amount_minor: 13000 },
    },
  });
  await expectCapacity(page, 2, 2, 0, 0, 0);
  await expect(page.getByRole('region', { name: 'Total costs', exact: true })).toContainText(
    'SGD 130.00',
  );
  await expect(page.getByRole('region', { name: 'Total costs', exact: true })).not.toContainText(
    'Incomplete',
  );
  await page.reload();
  await openLessonResources(page, month, lesson.id);
  await expect(secondCourt).toContainText('Manually confirmed');
  await expect(secondCoach).toContainText('Manually confirmed');
  await expect(
    secondCoach.getByLabel(`Rate for ${fixture.secondCoach.name} (SGD)`, { exact: true }),
  ).toHaveValue('0.00');
  await expect(
    secondCoach.getByLabel(`Rate unit for ${fixture.secondCoach.name}`, { exact: true }),
  ).toHaveValue(ResourceRateUnit.Hour);
  expect(savedResourceState(await readResourceDetails(page.request, lesson.id))).toEqual(
    savedResourceState(confirmed),
  );
});

test('a stale resource save preserves local choices until reload, and discarding restores navigation', async ({
  page,
}: Pick<PlaywrightTestArgs, 'page'>, testInfo: TestInfo): Promise<void> => {
  test.setTimeout(90_000);
  const fixture: ResourceFixture = await createResourceFixture(page.request, testInfo);
  const month: string = planningMonth(testInfo, PlanningScenario.ResourcesConflict);
  await openPlanningMonth(page, month);
  const plan: MonthlyPlan = await performPlanAction(
    page,
    month,
    PlanAction.Generate,
    (): Promise<void> => page.getByRole('button', { name: 'Prepare draft', exact: true }).click(),
  );
  const lesson: PlannedLesson = lessonsForSlot(plan, fixture.slot.id)[0];
  await openLessonResources(page, month, lesson.id);
  const original: ResourceDetail = await readResourceDetails(page.request, lesson.id);
  await page
    .getByRole('button', { name: `Propose ${fixture.firstCourt.name}`, exact: true })
    .click();
  await page.getByLabel('Players per court override', { exact: true }).fill('3');
  await expectResourceNavigation(page, true);
  const remote: ResourceDetail = await updateResourceDetails(page.request, lesson.id, {
    version: original.version,
    players_per_court_override: null,
    players_per_coach_override: null,
    assignments: [
      {
        kind: ResourceKind.Coach,
        resource_id: fixture.secondCoach.id,
        status: AssignmentStatus.Proposed,
        rate_override: null,
      },
    ],
  });
  const stalePromise: Promise<Response> = page.waitForResponse(
    (response: Response): boolean =>
      new URL(response.url()).pathname === `/api/v1/lessons/${lesson.id}/resources` &&
      response.request().method() === 'PUT',
  );
  await page.getByRole('button', { name: 'Save resource changes', exact: true }).click();
  const stale: Response = await stalePromise;
  expect(stale.status()).toBe(409);
  const stalePayload: unknown = await stale.json();
  expect(stalePayload).toMatchObject({ code: 'stale_version' });
  await expect(page.getByRole('alert')).toBeVisible();
  await expect(page.getByLabel('Players per court override', { exact: true })).toHaveValue('3');
  await expect(
    page.getByRole('article', { name: `${fixture.firstCourt.name} assignment`, exact: true }),
  ).toBeVisible();
  await expect(
    page.getByRole('button', { name: 'Save resource changes', exact: true }),
  ).toBeDisabled();
  expect(savedResourceState(await readResourceDetails(page.request, lesson.id))).toEqual(
    savedResourceState(remote),
  );
  expect(
    await page.evaluate((): boolean => document.documentElement.scrollWidth <= window.innerWidth),
  ).toBe(true);

  await page
    .getByRole('button', { name: 'Reload latest and discard changes', exact: true })
    .click();
  await expect(page.getByLabel('Players per court override', { exact: true })).toHaveValue('');
  await expect(
    page.getByRole('article', { name: `${fixture.firstCourt.name} assignment`, exact: true }),
  ).toHaveCount(0);
  await expect(
    page.getByRole('article', { name: `${fixture.secondCoach.name} assignment`, exact: true }),
  ).toBeVisible();
  await expect(
    page.getByLabel(`Rate unit for ${fixture.secondCoach.name}`, { exact: true }),
  ).toHaveValue(ResourceRateUnit.Lesson);
  await expectResourceNavigation(page, false);

  await page
    .getByRole('button', { name: `Propose ${fixture.firstCoach.name}`, exact: true })
    .click();
  await expectResourceNavigation(page, true);
  await page.getByRole('button', { name: 'Discard resource changes', exact: true }).click();
  await expect(
    page.getByRole('article', { name: `${fixture.firstCoach.name} assignment`, exact: true }),
  ).toHaveCount(0);
  await expectResourceNavigation(page, false);
  await page
    .getByRole('button', { name: `Propose ${fixture.firstCourt.name}`, exact: true })
    .click();
  const saved: ResourceDetail = await saveResourceChanges(page, lesson.id);
  expect(saved.version).toBe(remote.version + 1);
  expect(saved).toMatchObject({
    assignments: expect.arrayContaining([
      expect.objectContaining({ resource_id: fixture.firstCourt.id }),
      expect.objectContaining({ resource_id: fixture.secondCoach.id }),
    ]),
  });
  await expectResourceNavigation(page, false);
});
