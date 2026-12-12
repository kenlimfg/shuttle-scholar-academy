from datetime import date
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session

from shuttle_scholar.auth.domain import SessionIdentity
from shuttle_scholar.billing.domain import MAX_AMOUNT, ChargePricing
from shuttle_scholar.billing.service import BillingService
from shuttle_scholar.lesson_resources.domain import ResourceCost
from shuttle_scholar.management.access import OwnerCatalogAccess
from shuttle_scholar.management.domain import CatalogConflict, CatalogNotFound, RateUnit
from shuttle_scholar.persistence.models import (
    BillRecord,
    BusinessRecord,
    ChargeRecord,
    LessonEntitlementRecord,
    LessonParticipantRecord,
    LessonRecord,
    LessonResourceRecord,
    MonthlyPlanRecord,
    ReceiptRecord,
)
from shuttle_scholar.persistence.reporting_models import ExpenseRecord
from shuttle_scholar.planning.domain import PlanningMonth
from shuttle_scholar.reporting.schemas import (
    CurrencyFigures,
    DayFigures,
    ExpenseResponse,
    LessonFigures,
    ReportResponse,
)


class ReportingService(OwnerCatalogAccess):
    def __init__(self, session: Session, identity: SessionIdentity) -> None:
        super().__init__(session, identity)
        self.billing = BillingService(session, identity)

    def read(self, month: str) -> ReportResponse:
        PlanningMonth.parse(month)
        business = self.session.get(BusinessRecord, self.business_id)
        if business is None:
            raise CatalogNotFound("Business not found.")
        plans = {
            row.id: row
            for row in self.session.scalars(
                select(MonthlyPlanRecord).where(
                    MonthlyPlanRecord.business_id == self.business_id,
                )
            )
        }
        selected_plan = next((plan for plan in plans.values() if plan.month == month), None)
        timezone = selected_plan.business_timezone if selected_plan else business.timezone
        lessons = {
            row.id: row
            for row in self.session.scalars(
                select(LessonRecord).where(LessonRecord.business_id == self.business_id)
            )
        }
        selected_lessons = {
            row.id: row
            for row in lessons.values()
            if row.monthly_plan_id in plans
            and plans[row.monthly_plan_id].month == month
            and (row.is_one_off or plans[row.monthly_plan_id].status == "confirmed")
            and row.source_active
            and not row.is_closed
        }
        figures: dict[tuple[str, str], LessonFigures] = {}
        for lesson in selected_lessons.values():
            self._lesson_figure(figures, lesson, self._plan(lesson, plans).currency)
        self._income(figures, lessons, plans, selected_lessons)
        self._resource_costs(figures, selected_lessons, plans)
        expenses = list(
            self.session.scalars(
                select(ExpenseRecord)
                .where(ExpenseRecord.business_id == self.business_id, ExpenseRecord.month == month)
                .order_by(ExpenseRecord.created_at, ExpenseRecord.id)
            )
        )
        for expense in expenses:
            if not expense.is_reversed and expense.lesson_id is not None:
                # A real expense remains on its original date even if the class is cancelled.
                lesson = lessons[expense.lesson_id]
                self._lesson_figure(
                    figures, lesson, expense.currency
                ).manual_lesson_cost_minor += expense.amount_minor

        totals: dict[str, CurrencyFigures] = {}
        days: dict[date, dict[str, CurrencyFigures]] = {}
        for figure in figures.values():
            self._finish_profit(figure)
            self._add(self._currency(totals, figure.currency), figure)
            self._add(
                self._currency(days.setdefault(figure.local_date, {}), figure.currency), figure
            )
        for expense in expenses:
            if not expense.is_reversed and expense.lesson_id is None:
                self._currency(
                    totals, expense.currency
                ).general_expense_minor += expense.amount_minor
        self._cash(totals, days, month, plans)
        self._balances(totals, days, month, lessons, plans)
        self._unused_credits(totals)
        if not totals:
            self._currency(totals, selected_plan.currency if selected_plan else business.currency)
        for aggregate in [
            *totals.values(),
            *(row for day in days.values() for row in day.values()),
        ]:
            self._finish_profit(aggregate)
            self._check_amounts(aggregate)
        for figure in figures.values():
            self._check_amounts(figure)
        return ReportResponse(
            month=month,
            currency=business.currency,
            business_timezone=timezone,
            totals=sorted(totals.values(), key=lambda row: row.currency),
            days=[
                DayFigures(date=day, figures=sorted(rows.values(), key=lambda row: row.currency))
                for day, rows in sorted(days.items())
            ],
            lessons=sorted(
                figures.values(), key=lambda row: (row.starts_at, row.lesson_id, row.currency)
            ),
            expenses=[ExpenseResponse.model_validate(row) for row in expenses],
        )

    def _income(
        self,
        figures: dict[tuple[str, str], LessonFigures],
        lessons: dict[str, LessonRecord],
        plans: dict[str, MonthlyPlanRecord],
        selected_lessons: dict[str, LessonRecord],
    ) -> None:
        participants = list(
            self.session.scalars(
                select(LessonParticipantRecord).where(
                    LessonParticipantRecord.business_id == self.business_id
                )
            )
        )
        charges = {
            row.participant_id: row
            for row in self.session.scalars(
                select(ChargeRecord).where(ChargeRecord.business_id == self.business_id)
            )
        }
        entitlements = {
            row.charge_id: row
            for row in self.session.scalars(
                select(LessonEntitlementRecord).where(
                    LessonEntitlementRecord.business_id == self.business_id
                )
            )
        }
        eligible = [
            row
            for row in participants
            if row.source_active
            and not row.cancelled_before_billing
            and (row.included or row.operational_added)
        ]
        roots = [row for row in eligible if row.root_participant_id is None]
        terminals = {
            row.root_participant_id or row.id: row
            for row in eligible
            if row.booking_status == "booked"
        }
        for root in roots:
            charge = charges.get(root.id)
            entitlement = entitlements.get(charge.id) if charge is not None else None
            if entitlement is not None and entitlement.status in {
                "available",
                "credit_applied",
                "cancelled_unpaid",
            }:
                continue
            terminal = terminals.get(root.id)
            if terminal is None or terminal.lesson_id not in selected_lessons:
                continue
            lesson = selected_lessons[terminal.lesson_id]
            origin = lessons.get(root.lesson_id)
            if (
                origin is None
                or origin.monthly_plan_id not in plans
                or (not origin.is_one_off and plans[origin.monthly_plan_id].status != "confirmed")
                or (
                    (not origin.source_active or origin.is_closed)
                    and root.booking_status != "moved"
                )
                or not lesson.source_active
                or lesson.is_closed
            ):
                continue
            figure = self._lesson_figure(figures, lesson, root.fee_currency)
            amount = self._booking_amount(root, roots, charges)
            if amount is None:
                figure.unpriced_booking_count += 1
            else:
                figure.attributable_income_minor += amount

    @staticmethod
    def _booking_amount(
        root: LessonParticipantRecord,
        roots: list[LessonParticipantRecord],
        charges: dict[str, ChargeRecord],
    ) -> int | None:
        charge = charges.get(root.id)
        if charge is not None:
            return charge.amount_minor
        if root.fee_amount_minor is None:
            return None
        amount = ChargePricing.amount(
            root.fee_amount_minor, root.fee_unit, root.fee_duration_minutes
        )
        if root.fee_scope == "student":
            return amount
        group = sorted(
            [row for row in roots if row.lesson_id == root.lesson_id and row.fee_scope == "lesson"],
            key=lambda row: row.id,
        )
        terms = {
            (row.fee_amount_minor, row.fee_unit, row.fee_currency, row.fee_duration_minutes)
            for row in group
        }
        if len(terms) != 1 or any(row.id in charges for row in group):
            return None
        index = next(index for index, row in enumerate(group) if row.id == root.id)
        return ChargePricing.share(amount, len(group), index)

    def _resource_costs(
        self,
        figures: dict[tuple[str, str], LessonFigures],
        lessons: dict[str, LessonRecord],
        plans: dict[str, MonthlyPlanRecord],
    ) -> None:
        resources = self.session.scalars(
            select(LessonResourceRecord).where(
                LessonResourceRecord.business_id == self.business_id,
                LessonResourceRecord.lesson_id.in_(lessons),
            )
        )
        for resource in resources:
            lesson = lessons[resource.lesson_id]
            figure = self._lesson_figure(figures, lesson, self._plan(lesson, plans).currency)
            amount = (
                resource.override_amount_minor
                if resource.override_unit is not None
                else resource.rate_amount_minor
            )
            unit = resource.override_unit or resource.rate_unit
            cost = ResourceCost.estimate(
                amount, RateUnit(unit or resource.rate_unit), lesson.ends_at - lesson.starts_at
            )
            if resource.status == "confirmed":
                if cost is None:
                    figure.unknown_confirmed_cost_count += 1
                else:
                    figure.confirmed_resource_cost_minor += cost
            elif cost is None:
                figure.unknown_proposed_cost_count += 1
            else:
                figure.proposed_resource_cost_minor += cost

    def _cash(
        self,
        totals: dict[str, CurrencyFigures],
        days: dict[date, dict[str, CurrencyFigures]],
        month: str,
        plans: dict[str, MonthlyPlanRecord],
    ) -> None:
        timezones = {plan.month: ZoneInfo(plan.business_timezone) for plan in plans.values()}
        rows = self.session.execute(
            select(ReceiptRecord, BillRecord)
            .join(
                BillRecord,
                (BillRecord.id == ReceiptRecord.bill_id)
                & (BillRecord.business_id == ReceiptRecord.business_id),
            )
            .where(ReceiptRecord.business_id == self.business_id)
        )
        for receipt, bill in rows:
            # Anchor each receipt to its bill's saved timezone so later default changes cannot
            # make the same cash disappear from, or appear twice across, adjacent month reports.
            received_on = receipt.created_at.astimezone(timezones[bill.month]).date()
            if received_on.isoformat()[:7] == month:
                self._currency(totals, bill.currency).cash_received_minor += receipt.amount_minor
                self._currency(
                    days.setdefault(received_on, {}), bill.currency
                ).cash_received_minor += receipt.amount_minor

    def _balances(
        self,
        totals: dict[str, CurrencyFigures],
        days: dict[date, dict[str, CurrencyFigures]],
        month: str,
        lessons: dict[str, LessonRecord],
        plans: dict[str, MonthlyPlanRecord],
    ) -> None:
        for bill in self.billing.read(month).bills:
            self._currency(totals, bill.currency).outstanding_fees_minor += bill.balance_minor
            for charge in bill.charges:
                lesson = lessons[charge.lesson_id]
                local_date = self._local_date(lesson, self._plan(lesson, plans).business_timezone)
                self._currency(
                    days.setdefault(local_date, {}), bill.currency
                ).outstanding_fees_minor += charge.balance_minor

    def _unused_credits(self, totals: dict[str, CurrencyFigures]) -> None:
        credits = self.session.scalars(
            select(LessonEntitlementRecord).where(
                LessonEntitlementRecord.business_id == self.business_id,
                LessonEntitlementRecord.status == "available",
            )
        )
        for credit in credits:
            self._currency(totals, credit.currency).unused_credits_minor += credit.amount_minor

    @staticmethod
    def _plan(lesson: LessonRecord, plans: dict[str, MonthlyPlanRecord]) -> MonthlyPlanRecord:
        if lesson.monthly_plan_id is None or lesson.monthly_plan_id not in plans:
            raise CatalogConflict("This lesson has no monthly planning snapshot.")
        return plans[lesson.monthly_plan_id]

    @staticmethod
    def _local_date(lesson: LessonRecord, timezone: str) -> date:
        return lesson.local_date or lesson.starts_at.astimezone(ZoneInfo(timezone)).date()

    @staticmethod
    def _lesson_figure(
        figures: dict[tuple[str, str], LessonFigures], lesson: LessonRecord, currency: str
    ) -> LessonFigures:
        key = (lesson.id, currency)
        if key not in figures:
            if lesson.local_date is None:
                raise CatalogConflict("This lesson has no local planning date.")
            figures[key] = LessonFigures(
                lesson_id=lesson.id,
                title=lesson.title,
                starts_at=lesson.starts_at,
                local_date=lesson.local_date,
                participant_count=lesson.participant_count,
                currency=currency,
            )
        return figures[key]

    @staticmethod
    def _currency(figures: dict[str, CurrencyFigures], currency: str) -> CurrencyFigures:
        if currency not in figures:
            figures[currency] = CurrencyFigures(currency=currency)
        return figures[currency]

    @staticmethod
    def _add(total: CurrencyFigures, lesson: LessonFigures) -> None:
        total.attributable_income_minor += lesson.attributable_income_minor
        total.confirmed_resource_cost_minor += lesson.confirmed_resource_cost_minor
        total.manual_lesson_cost_minor += lesson.manual_lesson_cost_minor
        total.proposed_resource_cost_minor += lesson.proposed_resource_cost_minor
        total.unknown_confirmed_cost_count += lesson.unknown_confirmed_cost_count
        total.unknown_proposed_cost_count += lesson.unknown_proposed_cost_count
        total.unpriced_booking_count += lesson.unpriced_booking_count

    @staticmethod
    def _finish_profit(figures: CurrencyFigures) -> None:
        figures.estimated_profit_minor = (
            None
            if figures.unpriced_booking_count or figures.unknown_confirmed_cost_count
            else figures.attributable_income_minor
            - figures.confirmed_resource_cost_minor
            - figures.manual_lesson_cost_minor
            - figures.general_expense_minor
        )

    @staticmethod
    def _check_amounts(figures: CurrencyFigures) -> None:
        for name, amount in figures.model_dump().items():
            if name.endswith("_minor") and amount is not None and abs(amount) > MAX_AMOUNT:
                raise CatalogConflict("The report exceeds the supported money range.")
