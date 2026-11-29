export interface CurrencyFigures {
  readonly currency: string;
  readonly attributable_income_minor: number;
  readonly cash_received_minor: number;
  readonly outstanding_fees_minor: number;
  readonly unused_credits_minor: number;
  readonly confirmed_resource_cost_minor: number;
  readonly manual_lesson_cost_minor: number;
  readonly general_expense_minor: number;
  readonly estimated_profit_minor: number | null;
  readonly proposed_resource_cost_minor: number;
  readonly unknown_confirmed_cost_count: number;
  readonly unknown_proposed_cost_count: number;
  readonly unpriced_booking_count: number;
}

export interface DayFigures {
  readonly date: string;
  readonly figures: readonly CurrencyFigures[];
}

export interface LessonFigures {
  readonly lesson_id: string;
  readonly title: string;
  readonly starts_at: string;
  readonly local_date: string;
  readonly participant_count: number;
  readonly currency: string;
  readonly attributable_income_minor: number;
  readonly confirmed_resource_cost_minor: number;
  readonly manual_lesson_cost_minor: number;
  readonly estimated_profit_minor: number | null;
  readonly proposed_resource_cost_minor: number;
  readonly unknown_confirmed_cost_count: number;
  readonly unknown_proposed_cost_count: number;
  readonly unpriced_booking_count: number;
}

export interface Expense {
  readonly id: string;
  readonly version: number;
  readonly month: string;
  readonly lesson_id: string | null;
  readonly description: string;
  readonly amount_minor: number;
  readonly currency: string;
  readonly is_reversed: boolean;
  readonly created_at: string;
  readonly updated_at: string;
}

export interface Report {
  readonly month: string;
  readonly currency: string;
  readonly business_timezone: string;
  readonly totals: readonly CurrencyFigures[];
  readonly days: readonly DayFigures[];
  readonly lessons: readonly LessonFigures[];
  readonly expenses: readonly Expense[];
}

export interface NewExpense {
  readonly month: string;
  readonly lesson_id: string | null;
  readonly description: string;
  readonly amount_minor: number;
  readonly request_key: string;
}

export interface ExpenseUpdate {
  readonly version: number;
  readonly description: string;
  readonly amount_minor: number;
}
