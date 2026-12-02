import { describe, it, expect } from 'vitest';
import {
  addMonthsClamped, addInterval, addDays, numInstallmentsForDuration, splitTotal,
  buildSchedulePreview, remainingFee, INSTALLMENT_DURATIONS,
} from './installmentSchedule';

describe('installmentSchedule', () => {
  it('exposes the four duration options', () => {
    expect(INSTALLMENT_DURATIONS.map((d) => d.value)).toEqual([
      'MONTHLY', 'ONE_AND_HALF_MONTHS', 'TWO_MONTHS', 'THREE_MONTHS',
    ]);
  });

  it('calendar-safe month-end clamping (stdlib parity with backend)', () => {
    expect(addMonthsClamped('2026-01-31', 1)).toBe('2026-02-28');
    expect(addMonthsClamped('2026-01-31', 2)).toBe('2026-03-31');
    expect(addMonthsClamped('2026-03-31', 1)).toBe('2026-04-30');
    expect(addMonthsClamped('2024-02-29', 12)).toBe('2025-02-28');
    expect(addMonthsClamped('2024-02-29', 48)).toBe('2028-02-29');
  });

  it('anchor + k*interval, not iterative stepping', () => {
    expect(addInterval('2026-01-31', 'MONTHLY', 1)).toBe('2026-02-28');
    expect(addInterval('2026-01-31', 'MONTHLY', 2)).toBe('2026-03-31');
    expect(addInterval('2026-01-31', 'MONTHLY', 3)).toBe('2026-04-30');
  });

  it('ONE_AND_HALF_MONTHS = 45 days deterministic', () => {
    expect(addInterval('2026-01-31', 'ONE_AND_HALF_MONTHS', 1)).toBe(addDays('2026-01-31', 45));
    expect(addInterval('2026-01-31', 'ONE_AND_HALF_MONTHS', 2)).toBe(addDays('2026-01-31', 90));
  });

  it('TWO_MONTHS / THREE_MONTHS', () => {
    expect(addInterval('2026-01-15', 'TWO_MONTHS', 2)).toBe('2026-05-15');
    expect(addInterval('2026-01-15', 'THREE_MONTHS', 1)).toBe('2026-04-15');
  });

  it('num installments = duration_months / interval, ceil, >=1, fallback', () => {
    expect(numInstallmentsForDuration(6, 'MONTHLY')).toBe(6);
    expect(numInstallmentsForDuration(6, 'ONE_AND_HALF_MONTHS')).toBe(4);
    expect(numInstallmentsForDuration(6, 'TWO_MONTHS')).toBe(3);
    expect(numInstallmentsForDuration(6, 'THREE_MONTHS')).toBe(2);
    expect(numInstallmentsForDuration(7, 'TWO_MONTHS')).toBe(4);
    expect(numInstallmentsForDuration(null, 'MONTHLY', 3)).toBe(3);
  });

  it('splitTotal sums exactly', () => {
    expect(splitTotal(9000, 4)).toEqual([2250, 2250, 2250, 2250]);
    const parts = splitTotal(100, 3);
    expect(parts.reduce((a, b) => a + b, 0)).toBeCloseTo(100, 2);
  });

  it('remainingFee = max(agreed - down, 0)', () => {
    expect(remainingFee(10000, 2000)).toBe(8000);
    expect(remainingFee(10000, 12000)).toBe(0);
    expect(remainingFee(10000, 0)).toBe(10000);
  });

  it('buildSchedulePreview: remaining split, anchor + k*interval, full upfront empty', () => {
    const rows = buildSchedulePreview({
      agreedFee: 10000, downPayment: 1000, duration: 'MONTHLY', firstPaymentDate: '2026-01-31', numInstallments: 4,
    });
    expect(rows.length).toBe(4);
    expect(rows.reduce((s, r) => s + r.amount, 0)).toBe(9000);
    expect(rows.map((r) => r.due_date)).toEqual(['2026-02-28', '2026-03-31', '2026-04-30', '2026-05-31']);
    expect(rows[0].amount).toBe(2250);
    // full upfront -> empty
    expect(buildSchedulePreview({ agreedFee: 5000, downPayment: 5000, duration: 'MONTHLY', firstPaymentDate: '2026-01-10' })).toEqual([]);
  });
});
