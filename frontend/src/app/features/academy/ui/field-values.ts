export function optionalText(value: string): string | null {
  return value.trim() || null;
}

export function parseCourtNumbers(value: string): readonly number[] | null {
  const entry: string = value.trim();
  if (!entry) return [];
  if (!/^[1-9]\d*(?:\s*,\s*[1-9]\d*)*$/.test(entry)) return null;
  const numbers: number[] = entry.split(',').map(Number);
  return numbers.every(Number.isSafeInteger) ? [...new Set(numbers)] : null;
}

export function parseAmountMinor(value: string): number | null {
  const amount: string = value.trim();
  if (amount === '') return null;
  if (!/^\d+(?:\.\d{1,2})?$/.test(amount))
    throw new Error('Enter a non-negative amount with up to two decimal places.');
  const parts: string[] = amount.split('.');
  const whole: number = Number(parts[0]);
  const fraction: number = Number((parts[1] ?? '').padEnd(2, '0'));
  const minor: number = whole * 100 + fraction;
  if (!Number.isSafeInteger(minor)) throw new Error('This amount is too large.');
  return minor;
}

export function amountInput(minor: number | null): string {
  if (minor === null) return '';
  return `${Math.floor(minor / 100)}.${String(minor % 100).padStart(2, '0')}`;
}

export function displayAmount(minor: number | null): string {
  if (minor === null) return 'Not set';
  const whole: string = new Intl.NumberFormat('en-SG', { maximumFractionDigits: 0 }).format(
    Math.floor(minor / 100),
  );
  return `SGD ${whole}.${String(minor % 100).padStart(2, '0')}`;
}

export function optionalPositiveInteger(value: string): number | null {
  if (value.trim() === '') return null;
  const count: number = Number(value);
  if (!Number.isSafeInteger(count) || count < 1)
    throw new Error('Capacity must be a positive whole number.');
  return count;
}
