import { describe, expect, it } from 'vitest';
import {
  amountInput,
  displayAmount,
  optionalPositiveInteger,
  parseAmountMinor,
} from './field-values';

describe('Catalog amounts and capacities', (): void => {
  it('distinguishes unknown amounts from an explicit zero charge', (): void => {
    expect(parseAmountMinor('')).toBeNull();
    expect(parseAmountMinor('  ')).toBeNull();
    expect(parseAmountMinor('0')).toBe(0);
    expect(amountInput(null)).toBe('');
    expect(amountInput(0)).toBe('0.00');
    expect(displayAmount(null)).toBe('Not set');
    expect(displayAmount(0)).toBe('SGD 0.00');
  });

  it.each([
    { input: '65', minor: 6500 },
    { input: '40.10', minor: 4010 },
    { input: '0.29', minor: 29 },
    { input: ' 10.5 ', minor: 1050 },
  ])(
    'converts $input to exact minor units',
    ({ input, minor }: { input: string; minor: number }): void => {
      expect(parseAmountMinor(input)).toBe(minor);
    },
  );

  it('round-trips the largest allowed amount without losing a cent', (): void => {
    const maximum: number = Number.MAX_SAFE_INTEGER;
    expect(amountInput(maximum)).toBe('90071992547409.91');
    expect(parseAmountMinor(amountInput(maximum))).toBe(maximum);
    expect(displayAmount(maximum)).toBe('SGD 90,071,992,547,409.91');
  });

  it.each(['-1', '1.001', '1e2', 'abc', '90071992547409.92'])(
    'rejects unsupported amount %s',
    (value: string): void => {
      expect((): number | null => parseAmountMinor(value)).toThrow();
    },
  );

  it('keeps capacities unset until entered and rejects zero or fractions', (): void => {
    expect(optionalPositiveInteger('')).toBeNull();
    expect(optionalPositiveInteger('6')).toBe(6);
    expect((): number | null => optionalPositiveInteger('0')).toThrow();
    expect((): number | null => optionalPositiveInteger('1.5')).toThrow();
  });
});
