from datetime import UTC, datetime
from uuid import uuid4

from sqlalchemy import func, select

from shuttle_scholar.lesson_resources.domain import (
    AssignmentStatus,
    ResourceCost,
    ResourceKind,
    required_resources,
)
from shuttle_scholar.lesson_resources.lifecycle import ResourceAllocationLifecycle
from shuttle_scholar.lesson_resources.schemas import (
    AssignmentRequest,
    AssignmentResponse,
    CapacityResponse,
    ConfirmedResourcesEditor,
    ConfirmedResourcesRequest,
    CostResponse,
    CourtCopyDate,
    LessonSummary,
    RateOverride,
    ResourceCandidate,
    ResourceConflict,
    ResourceCosts,
    ResourcesRequest,
    ResourcesResponse,
)
from shuttle_scholar.management.access import STALE_RECORD, OwnerCatalogAccess
from shuttle_scholar.management.domain import (
    CatalogConflict,
    CatalogNotFound,
    RateUnit,
    StaleCatalogVersion,
)
from shuttle_scholar.persistence.models import (
    BusinessRecord,
    CoachRecord,
    CourtRecord,
    LessonRecord,
    LessonResourceRecord,
    MonthlyPlanRecord,
    VenueRecord,
)
from shuttle_scholar.planning.domain import LessonClock, PlanningMonth, PlanStatus

AVAILABILITY_NOTE = (
    "Suggestions use this academy's recorded lessons only. "
    "External bookings and coach availability are unknown; verify them before confirming. "
    "Costs are estimates, not bills or payments."
)


class LessonResourcesService(OwnerCatalogAccess):
    def list_lessons(self, month: str) -> list[LessonSummary]:
        planning_month = PlanningMonth.parse(month)
        lessons = self.session.scalars(
            select(LessonRecord)
            .where(
                LessonRecord.business_id == self.business_id,
                LessonRecord.source_active.is_(True),
                LessonRecord.is_closed.is_(False),
            )
            .order_by(LessonRecord.starts_at, LessonRecord.id)
        )
        summaries: list[LessonSummary] = []
        for lesson in lessons:
            summary = self._summary(lesson)
            local_date = lesson.starts_at.astimezone(
                LessonClock(summary.business_timezone).timezone
            ).date()
            if planning_month.contains(local_date):
                summaries.append(summary)
        return summaries

    def read(self, lesson_id: str) -> ResourcesResponse:
        return self._response(self._lesson(lesson_id))

    def confirmed_editor(self, lesson_id: str, kind: ResourceKind) -> ConfirmedResourcesEditor:
        lesson = self._lesson(lesson_id)
        other_dates: list[CourtCopyDate] = []
        preferred: list[str] = []
        if kind == ResourceKind.COURT:
            matching = self._matching_court_dates(lesson)
            names: dict[str, list[str]] = {}
            if matching:
                for target_id, name in self.session.execute(
                    select(LessonResourceRecord.lesson_id, LessonResourceRecord.name)
                    .where(
                        LessonResourceRecord.business_id == self.business_id,
                        LessonResourceRecord.lesson_id.in_([target.id for target in matching]),
                        LessonResourceRecord.court_id.is_not(None),
                        LessonResourceRecord.status == AssignmentStatus.CONFIRMED.value,
                    )
                    .order_by(LessonResourceRecord.name, LessonResourceRecord.id)
                ):
                    names.setdefault(target_id, []).append(name)
            for target in matching:
                assert target.local_date is not None
                other_dates.append(
                    CourtCopyDate(
                        lesson_id=target.id,
                        version=target.resource_version,
                        local_date=target.local_date,
                        court_names=names.get(target.id, []),
                    )
                )
        elif lesson.recurring_slot_id is not None:
            coach_ids = self.session.scalars(
                select(LessonResourceRecord.coach_id)
                .join(
                    LessonRecord,
                    (LessonRecord.id == LessonResourceRecord.lesson_id)
                    & (LessonRecord.business_id == LessonResourceRecord.business_id),
                )
                .where(
                    LessonRecord.business_id == self.business_id,
                    LessonRecord.recurring_slot_id == lesson.recurring_slot_id,
                    LessonRecord.starts_at < lesson.starts_at,
                    LessonRecord.source_active.is_(True),
                    LessonRecord.is_closed.is_(False),
                    LessonResourceRecord.status == AssignmentStatus.CONFIRMED.value,
                    LessonResourceRecord.coach_id.is_not(None),
                )
                .group_by(LessonResourceRecord.coach_id)
                .order_by(
                    func.count().desc(),
                    func.max(LessonRecord.starts_at).desc(),
                    LessonResourceRecord.coach_id,
                )
            )
            preferred = [coach_id for coach_id in coach_ids if coach_id is not None]
        return ConfirmedResourcesEditor(
            resources=self._response(lesson), other_dates=other_dates, preferred_coach_ids=preferred
        )

    def _matching_court_dates(self, lesson: LessonRecord) -> list[LessonRecord]:
        if not lesson.recurring_slot_id or not lesson.monthly_plan_id or not lesson.venue_id:
            return []
        plan = self.session.get(MonthlyPlanRecord, (lesson.monthly_plan_id, self.business_id))
        assert plan is not None
        query = (
            select(LessonRecord)
            .join(
                MonthlyPlanRecord,
                (MonthlyPlanRecord.id == LessonRecord.monthly_plan_id)
                & (MonthlyPlanRecord.business_id == LessonRecord.business_id),
            )
            .where(
                LessonRecord.business_id == self.business_id,
                LessonRecord.recurring_slot_id == lesson.recurring_slot_id,
                LessonRecord.venue_id == lesson.venue_id,
                LessonRecord.id != lesson.id,
                LessonRecord.is_closed.is_(False),
                LessonRecord.source_active.is_(True),
                MonthlyPlanRecord.business_timezone == plan.business_timezone,
                MonthlyPlanRecord.status == plan.status,
            )
        )
        if plan.status == PlanStatus.DRAFT.value:
            query = query.where(LessonRecord.monthly_plan_id == plan.id)
        zone = LessonClock(plan.business_timezone).timezone
        local_start = lesson.starts_at.astimezone(zone).time()
        duration = lesson.ends_at - lesson.starts_at
        return [
            other
            for other in self.session.scalars(query.order_by(LessonRecord.starts_at))
            if other.starts_at.astimezone(zone).time() == local_start
            and other.ends_at - other.starts_at == duration
        ]

    def save_confirmed(self, lesson_id: str, request: ConfirmedResourcesRequest) -> None:
        source = self._lesson(lesson_id)
        if source.resource_version != request.version:
            raise StaleCatalogVersion(STALE_RECORD)
        lessons = [source]
        if request.other_dates:
            matching = {item.id: item for item in self._matching_court_dates(source)}
            for selection in request.other_dates:
                target = matching.get(selection.lesson_id)
                if target is None:
                    raise CatalogConflict("Only matching dates for this class can share courts.")
                if target.resource_version != selection.version:
                    raise StaleCatalogVersion(STALE_RECORD)
                lessons.append(target)
        resource_ids = list(request.resource_ids)
        if request.new_court_numbers:
            resource_ids = self.include_numbered_courts(
                source, resource_ids, request.new_court_numbers
            )
        for lesson in lessons:
            self.set_confirmed(lesson, request.kind, resource_ids)
        ResourceAllocationLifecycle.validate_estimates(self.session, self.business_id, lessons)
        self.commit()

    def include_numbered_courts(
        self, lesson: LessonRecord, selected: list[str], numbers: list[int]
    ) -> list[str]:
        """Resolve numbers at the recorded venue; new courts join the current transaction."""
        if not lesson.venue_id:
            raise CatalogConflict("Set a venue before adding a new court number.")
        self.reference(VenueRecord, lesson.venue_id)
        booked = set(selected)
        existing = list(
            self.session.scalars(
                select(CourtRecord).where(
                    CourtRecord.business_id == self.business_id,
                    CourtRecord.venue_id == lesson.venue_id,
                )
            )
        )
        for number in set(numbers):
            name = f"Court {number}"
            matches = [
                row
                for row in existing
                if row.name.strip().casefold() in {str(number), name.casefold()}
            ]
            if any(row.id in booked for row in matches):
                continue
            active = [row for row in matches if row.is_active]
            if len(active) > 1:
                raise CatalogConflict(f"Select the intended {name} from this venue’s court list.")
            if active:
                booked.add(active[0].id)
            elif matches:
                raise CatalogConflict(
                    f"{name} is inactive at this venue. Restore it in Settings first."
                )
            else:
                court = CourtRecord(
                    id=str(uuid4()),
                    business_id=self.business_id,
                    venue_id=lesson.venue_id,
                    name=name,
                    court_type="Unspecified",
                    hourly_rate_minor=None,
                )
                self.session.add(court)
                booked.add(court.id)
        return sorted(booked)

    def set_confirmed(
        self, lesson: LessonRecord, kind: ResourceKind, resource_ids: list[str]
    ) -> None:
        """Change just the booked resources of one kind inside the caller's transaction."""
        selected = set(resource_ids)
        existing: dict[str, LessonResourceRecord] = {}
        for row in self._assignments(lesson):
            row_kind, resource_id = self._key(row)
            if row_kind == kind:
                existing[resource_id] = row
        changed = False
        for resource_id in selected:
            booked = existing.get(resource_id)
            if booked is not None and booked.status == AssignmentStatus.CONFIRMED.value:
                continue
            resource = self._resource(kind, resource_id)
            active, matches = self._eligibility(lesson, resource)
            if not active or not matches:
                raise CatalogConflict("Choose active resources at the lesson venue.")
            if booked is None:
                booked = self._new_assignment(lesson, resource)
            booked.status = AssignmentStatus.CONFIRMED.value
            changed = True
        for resource_id, row in existing.items():
            if resource_id not in selected and row.status == AssignmentStatus.CONFIRMED.value:
                self.session.delete(row)
                changed = True
        if changed:
            self._bump_resource_version(lesson)

    def _new_assignment(
        self, lesson: LessonRecord, resource: CourtRecord | CoachRecord
    ) -> LessonResourceRecord:
        amount, unit = self._rate(resource)
        venue = self._court_venue(resource)
        row = LessonResourceRecord(
            id=str(uuid4()),
            business_id=self.business_id,
            lesson_id=lesson.id,
            court_id=resource.id if isinstance(resource, CourtRecord) else None,
            coach_id=resource.id if isinstance(resource, CoachRecord) else None,
            name=resource.name,
            venue_name=venue.name if venue is not None else None,
            rate_amount_minor=amount,
            rate_unit=unit.value,
        )
        self.session.add(row)
        return row

    def replace(self, lesson_id: str, request: ResourcesRequest) -> ResourcesResponse:
        lesson = self._lesson(lesson_id)
        if lesson.resource_version != request.version:
            raise StaleCatalogVersion(STALE_RECORD)
        existing = {self._key(row): row for row in self._assignments(lesson)}
        retained: set[tuple[ResourceKind, str]] = set()
        for item in request.assignments:
            key = (item.kind, item.resource_id)
            retained.add(key)
            row = existing.get(key)
            resource = self._resource(item.kind, item.resource_id)
            active, venue_matches = self._eligibility(lesson, resource)
            if (row is None or item.status == AssignmentStatus.CONFIRMED) and (
                not active or not venue_matches
            ):
                raise CatalogConflict(
                    "Choose active resources at the lesson venue before assigning or confirming. "
                    "Existing unavailable resources can be retained as proposed or removed."
                )
            if row is None:
                row = self._new_assignment(lesson, resource)
            self._apply_assignment(row, item)
        for key, row in existing.items():
            if key not in retained:
                self.session.delete(row)
        lesson.players_per_court_override = request.players_per_court_override
        lesson.players_per_coach_override = request.players_per_coach_override
        self._bump_resource_version(lesson)
        self.session.flush()
        response = self._response(lesson)
        self.commit()
        return response

    def _bump_resource_version(self, lesson: LessonRecord) -> None:
        lesson.resource_version += 1
        if lesson.monthly_plan_id is not None:
            plan = self.session.get(MonthlyPlanRecord, (lesson.monthly_plan_id, self.business_id))
            if plan is not None:
                # The shared token prevents an old draft from overwriting resource decisions.
                plan.version += 1
                plan.updated_at = datetime.now(UTC)

    def _lesson(self, lesson_id: str) -> LessonRecord:
        lesson = self.session.get(LessonRecord, (lesson_id, self.business_id))
        if lesson is None:
            raise CatalogNotFound("Lesson not found.")
        if not lesson.source_active or lesson.is_closed:
            raise CatalogConflict(
                "This lesson is closed or no longer active. Reopen it before editing resources."
            )
        return lesson

    def _summary(self, lesson: LessonRecord) -> LessonSummary:
        business = self.session.get(BusinessRecord, self.business_id)
        if business is None:
            raise CatalogNotFound("Business not found.")
        plan = (
            self.session.get(MonthlyPlanRecord, (lesson.monthly_plan_id, self.business_id))
            if lesson.monthly_plan_id is not None
            else None
        )
        return LessonSummary(
            id=lesson.id,
            title=lesson.title,
            starts_at=lesson.starts_at,
            ends_at=lesson.ends_at,
            venue_id=lesson.venue_id,
            venue_name=lesson.venue_name,
            participant_count=lesson.participant_count,
            plan_status=PlanStatus(plan.status)
            if plan is not None and not lesson.is_one_off
            else PlanStatus.CONFIRMED,
            currency=plan.currency if plan is not None else business.currency,
            business_timezone=plan.business_timezone if plan is not None else business.timezone,
        )

    def _assignments(self, lesson: LessonRecord) -> list[LessonResourceRecord]:
        return list(
            self.session.scalars(
                select(LessonResourceRecord)
                .where(
                    LessonResourceRecord.business_id == self.business_id,
                    LessonResourceRecord.lesson_id == lesson.id,
                )
                .order_by(LessonResourceRecord.name, LessonResourceRecord.id)
            )
        )

    @staticmethod
    def _key(row: LessonResourceRecord) -> tuple[ResourceKind, str]:
        if row.court_id is not None:
            return ResourceKind.COURT, row.court_id
        assert row.coach_id is not None
        return ResourceKind.COACH, row.coach_id

    def _resource(self, kind: ResourceKind, resource_id: str) -> CourtRecord | CoachRecord:
        if kind == ResourceKind.COURT:
            return self.record(CourtRecord, resource_id)
        return self.record(CoachRecord, resource_id)

    def _court_venue(self, resource: CourtRecord | CoachRecord) -> VenueRecord | None:
        return (
            self.record(VenueRecord, resource.venue_id)
            if isinstance(resource, CourtRecord)
            else None
        )

    def _eligibility(
        self, lesson: LessonRecord, resource: CourtRecord | CoachRecord
    ) -> tuple[bool, bool]:
        venue = self._court_venue(resource)
        active = resource.is_active and (venue is None or venue.is_active)
        matches = venue is None or lesson.venue_id is None or venue.id == lesson.venue_id
        return active, matches

    @staticmethod
    def _rate(resource: CourtRecord | CoachRecord) -> tuple[int | None, RateUnit]:
        if isinstance(resource, CourtRecord):
            return resource.hourly_rate_minor, RateUnit.HOUR
        return resource.rate_amount_minor, RateUnit(resource.rate_unit)

    @staticmethod
    def _apply_assignment(row: LessonResourceRecord, request: AssignmentRequest) -> None:
        row.status = request.status.value
        override = request.rate_override
        row.override_amount_minor = override.amount_minor if override is not None else None
        row.override_unit = override.unit.value if override is not None else None

    def _conflicts(
        self, lesson: LessonRecord
    ) -> dict[tuple[ResourceKind, str], list[ResourceConflict]]:
        rows = self.session.execute(
            select(LessonResourceRecord, LessonRecord)
            .join(
                LessonRecord,
                (LessonRecord.id == LessonResourceRecord.lesson_id)
                & (LessonRecord.business_id == LessonResourceRecord.business_id),
            )
            .where(
                LessonResourceRecord.business_id == self.business_id,
                LessonRecord.id != lesson.id,
                LessonRecord.source_active.is_(True),
                LessonRecord.is_closed.is_(False),
                LessonRecord.starts_at < lesson.ends_at,
                LessonRecord.ends_at > lesson.starts_at,
            )
            .order_by(LessonRecord.starts_at, LessonRecord.id)
        )
        conflicts: dict[tuple[ResourceKind, str], list[ResourceConflict]] = {}
        for assignment, other in rows:
            conflicts.setdefault(self._key(assignment), []).append(
                ResourceConflict(
                    lesson_id=other.id,
                    title=other.title,
                    starts_at=other.starts_at,
                    ends_at=other.ends_at,
                    status=AssignmentStatus(assignment.status),
                )
            )
        return conflicts

    def _response(self, lesson: LessonRecord) -> ResourcesResponse:
        conflicts = self._conflicts(lesson)
        assignments: list[AssignmentResponse] = []
        for row in self._assignments(lesson):
            kind, resource_id = self._key(row)
            active, matches = self._eligibility(lesson, self._resource(kind, resource_id))
            override = (
                RateOverride(
                    amount_minor=row.override_amount_minor, unit=RateUnit(row.override_unit)
                )
                if row.override_unit is not None
                else None
            )
            amount = override.amount_minor if override is not None else row.rate_amount_minor
            unit = override.unit if override is not None else RateUnit(row.rate_unit)
            assignments.append(
                AssignmentResponse(
                    kind=kind,
                    resource_id=resource_id,
                    name=row.name,
                    venue_name=row.venue_name,
                    status=AssignmentStatus(row.status),
                    rate_amount_minor=row.rate_amount_minor,
                    rate_unit=RateUnit(row.rate_unit),
                    rate_override=override,
                    estimated_cost_minor=ResourceCost.estimate(
                        amount, unit, lesson.ends_at - lesson.starts_at
                    ),
                    conflicts=conflicts.get((kind, resource_id), []),
                    is_active=active,
                    venue_matches=matches,
                )
            )
        assigned = {(item.kind, item.resource_id) for item in assignments}
        candidates: list[ResourceCandidate] = []
        resources: list[CourtRecord | CoachRecord] = [
            *self.records(CourtRecord, False),
            *self.records(CoachRecord, False),
        ]
        for resource in resources:
            kind = ResourceKind.COURT if isinstance(resource, CourtRecord) else ResourceKind.COACH
            active, matches = self._eligibility(lesson, resource)
            if (kind, resource.id) in assigned or not active or not matches:
                continue
            amount, unit = self._rate(resource)
            venue = self._court_venue(resource)
            recorded_conflicts = conflicts.get((kind, resource.id), [])
            candidates.append(
                ResourceCandidate(
                    kind=kind,
                    resource_id=resource.id,
                    name=resource.name,
                    venue_id=venue.id if venue is not None else None,
                    venue_name=venue.name if venue is not None else None,
                    rate_amount_minor=amount,
                    rate_unit=unit,
                    conflicts=recorded_conflicts,
                    suggested=not recorded_conflicts,
                )
            )
        capacity = [
            self._capacity(
                ResourceKind.COURT,
                lesson.participant_count,
                lesson.players_per_court_override or lesson.players_per_court,
                assignments,
            ),
            self._capacity(
                ResourceKind.COACH,
                lesson.participant_count,
                lesson.players_per_coach_override or lesson.players_per_coach,
                assignments,
            ),
        ]
        return ResourcesResponse(
            lesson=self._summary(lesson),
            version=lesson.resource_version,
            players_per_court=lesson.players_per_court,
            players_per_coach=lesson.players_per_coach,
            players_per_court_override=lesson.players_per_court_override,
            players_per_coach_override=lesson.players_per_coach_override,
            capacity=capacity,
            assignments=assignments,
            candidates=candidates,
            costs=ResourceCosts(
                confirmed=self._costs(
                    [item for item in assignments if item.status == AssignmentStatus.CONFIRMED]
                ),
                proposed=self._costs(
                    [item for item in assignments if item.status == AssignmentStatus.PROPOSED]
                ),
                total=self._costs(assignments),
            ),
            availability_note=AVAILABILITY_NOTE,
        )

    @staticmethod
    def _capacity(
        kind: ResourceKind,
        participants: int,
        threshold: int | None,
        assignments: list[AssignmentResponse],
    ) -> CapacityResponse:
        matching = [row for row in assignments if row.kind == kind]
        confirmed = sum(row.status == AssignmentStatus.CONFIRMED for row in matching)
        proposed = len(matching) - confirmed
        required = required_resources(participants, threshold)
        return CapacityResponse(
            kind=kind,
            players_per_resource=threshold,
            required=required,
            confirmed=confirmed,
            proposed=proposed,
            shortfall=max(required - confirmed, 0) if required is not None else None,
            planned_shortfall=max(required - len(matching), 0) if required is not None else None,
        )

    @staticmethod
    def _costs(assignments: list[AssignmentResponse]) -> CostResponse:
        known = ResourceCost.checked(sum(row.estimated_cost_minor or 0 for row in assignments))
        unknown = sum(row.estimated_cost_minor is None for row in assignments)
        return CostResponse(
            known_amount_minor=known,
            unknown_count=unknown,
            total_amount_minor=None if unknown else known,
        )
