import { BillingFrequency } from '../../../academy/data-access/catalog.models';
import { amountInput } from '../../../academy/ui/field-values';
import { AvailableCarryover } from '../../../reconciliation/data-access/reconciliation.models';
import { Bill, Charge } from '../../data-access/billing.models';

export interface BillDescription {
  readonly summary: string;
  readonly message: string;
}

function monthName(month: string): string {
  return new Intl.DateTimeFormat('en-SG', { month: 'long', timeZone: 'UTC' }).format(
    new Date(`${month}-01T00:00:00Z`),
  );
}

export function paymentAmount(value: number, currency: string): string {
  const amount: string = amountInput(value).replace(/\.00$/, '');
  return currency === 'SGD' ? `S$${amount}` : `${currency} ${amount}`;
}

function billedLessons(charges: readonly Charge[], timeZone: string): string {
  const count: number = charges.length;
  const weekday: Intl.DateTimeFormat = new Intl.DateTimeFormat('en-SG', {
    weekday: 'long',
    timeZone,
  });
  const day: Intl.DateTimeFormat = new Intl.DateTimeFormat('en-SG', {
    dateStyle: 'short',
    timeZone,
  });
  const weekdays: Set<string> = new Set();
  const dates: Set<string> = new Set();
  for (const charge of charges) {
    const date: Date = new Date(charge.starts_at);
    weekdays.add(weekday.format(date));
    dates.add(day.format(date));
  }
  if (count > 1 && weekdays.size === 1 && dates.size === count) {
    return `${count} ${Array.from(weekdays)[0]}s`;
  }
  return `${count} ${count === 1 ? 'lesson' : 'lessons'}`;
}

export function describeBill(bill: Bill, timeZone: string): BillDescription {
  const lessons: string = billedLessons(bill.charges, timeZone);
  const parts: string[] = [`${lessons} billed`];
  let scope: string = `your ${monthName(bill.month)} bill covers ${lessons}.`;
  if (bill.billing_frequency === BillingFrequency.AfterLesson) {
    const charge: Charge = bill.charges[0];
    const date: string = new Intl.DateTimeFormat('en-SG', {
      day: 'numeric',
      month: 'short',
      timeZone,
    }).format(new Date(charge.starts_at));
    scope = `this bill is for ${charge.lesson_title} on ${date}.`;
  }
  const sentences: string[] = [`Hi ${bill.student_name}, ${scope}`];
  const due: string = paymentAmount(bill.balance_minor, bill.currency);
  let request: string = `The amount to transfer is ${due}.`;
  const carried: readonly AvailableCarryover[] = bill.applied_carryovers ?? [];
  const originalMonth: string | undefined = carried[0]?.original_bill_month;
  const unitFee: number = bill.charges[0]?.amount_minor ?? 0;
  const equalLessons: boolean =
    carried.length > 0 &&
    unitFee > 0 &&
    bill.charges.every((charge: Charge): boolean => charge.amount_minor === unitFee) &&
    carried.every(
      (credit: AvailableCarryover): boolean =>
        credit.amount_minor === unitFee && credit.original_bill_month === originalMonth,
    ) &&
    bill.credited_minor === carried.length * unitFee;
  if (equalLessons && originalMonth) {
    const month: string = monthName(originalMonth);
    parts.push(`${carried.length} covered by ${month}’s payment`);
    const explanation: string =
      carried.length === 1
        ? `One is covered by your ${month} payment`
        : `${carried.length} are covered by your ${month} payment`;
    if (bill.received_minor === 0 && bill.waived_minor === 0) {
      parts.push(`${bill.charges.length - carried.length} to pay`);
      request = `${explanation}, so the amount to transfer is ${due}.`;
    } else {
      sentences.push(`${explanation}.`);
    }
  } else if (bill.credited_minor > 0) {
    const credit: string = paymentAmount(bill.credited_minor, bill.currency);
    parts.push(`${credit} credit applied`);
    sentences.push(`Your bill includes a ${credit} credit.`);
  }
  if (bill.waived_minor > 0) {
    const waived: string = paymentAmount(bill.waived_minor, bill.currency);
    parts.push(`${waived} waived`);
    sentences.push(`${waived} has been waived.`);
  }
  if (bill.received_minor > 0) {
    const received: string = paymentAmount(bill.received_minor, bill.currency);
    if (bill.balance_minor > 0) parts.push(`${received} received`);
    request = `After your payment of ${received}, the remaining amount to transfer is ${due}.`;
  }
  return {
    summary: parts.join(' · '),
    message: [...sentences, request, 'Thanks!'].join(' '),
  };
}
