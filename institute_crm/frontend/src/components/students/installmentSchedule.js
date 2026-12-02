// Shared duration-driven installment scheduling + down-payment math.
// Applies ONE deterministic rule identically on frontend and backend
// (mirrors finance.services.finance_service).

export const INSTALLMENT_DURATIONS = [
  { value: 'MONTHLY', label: 'Monthly', intervalMonths: 1 },
  { value: 'ONE_AND_HALF_MONTHS', label: '1.5 Months', intervalMonths: 1.5 },
  { value: 'TWO_MONTHS', label: '2 Months', intervalMonths: 2 },
  { value: 'THREE_MONTHS', label: '3 Months', intervalMonths: 3 },
];

export const DOWN_PAYMENT_MODES = ['CASH', 'UPI', 'CARD', 'BANK_TRANSFER'];

export const ONE_AND_HALF_MONTH_DAYS = 45;

export const durationIntervalMonths = (duration) =>
  (INSTALLMENT_DURATIONS.find((d) => d.value === duration) || INSTALLMENT_DURATIONS[0]).intervalMonths;

// ---- calendar-safe date stepping on 'YYYY-MM-DD' strings --------------------

const pad = (n) => String(n).padStart(2, '0');

export const isLeap = (y) => (y % 4 === 0 && y % 100 !== 0) || y % 400 === 0;

export const daysInMonth = (y, m1) => {
  // m1 is 1-based month
  const m = m1;
  if (m === 2) return isLeap(y) ? 29 : 28;
  return [4, 6, 9, 11].includes(m) ? 30 : 31;
};

const parseDate = (s) => {
  const [y, m, d] = String(s).slice(0, 10).split('-').map(Number);
  return { y, m, d };
};

export const formatDate = ({ y, m, d }) => `${y}-${pad(m)}-${pad(d)}`;

/** Calendar-safe month addition with month-end clamping; anchor day preserved. */
export const addMonthsClamped = (dateStr, months) => {
  if (!dateStr) return '';
  const { y, m, d } = parseDate(dateStr);
  let total = y * 12 + (m - 1) + Math.trunc(months);
  let year = Math.floor(total / 12);
  let month0 = total - year * 12; // 0-based
  if (month0 < 0) { year -= 1; month0 += 12; }
  const month = month0 + 1;
  const day = Math.min(d, daysInMonth(year, month));
  return formatDate({ y: year, m: month, d: day });
};

export const addDays = (dateStr, days) => {
  if (!dateStr) return '';
  const { y, m, d } = parseDate(dateStr);
  // use UTC to avoid timezone drift
  const dt = new Date(Date.UTC(y, m - 1, d));
  dt.setUTCDate(dt.getUTCDate() + Math.trunc(days));
  return `${dt.getUTCFullYear()}-${pad(dt.getUTCMonth() + 1)}-${pad(dt.getUTCDate())}`;
};

/** anchor + k * interval; ONE_AND_HALF_MONTHS = 45 days; months clamped. */
export const addInterval = (anchor, duration, k = 1) => {
  if (!anchor) return '';
  if (duration === 'ONE_AND_HALF_MONTHS') return addDays(anchor, ONE_AND_HALF_MONTH_DAYS * k);
  const months = durationIntervalMonths(duration);
  return addMonthsClamped(anchor, Math.trunc(months) * k);
};

/** Number of remaining installments = duration_months / interval, ceil, >=1. */
export const numInstallmentsForDuration = (durationMonths, duration, fallback = 1) => {
  const interval = durationIntervalMonths(duration);
  const months = Number(durationMonths);
  if (!Number.isFinite(months) || months <= 0 || !interval) return Math.max(1, fallback || 1);
  return Math.max(1, Math.ceil(months / interval));
};

/** Split total into n non-negative parts summing exactly (cents). */
export const splitTotal = (total, n) => {
  const totalCents = Math.round((Number(total) || 0) * 100);
  const count = Math.max(1, Math.trunc(n) || 1);
  const base = Math.floor(totalCents / count);
  const parts = [];
  let remainder = totalCents - base * count;
  for (let i = 0; i < count; i += 1) {
    let cents = base;
    if (remainder > 0) { cents += 1; remainder -= 1; }
    parts.push(cents / 100);
  }
  return parts;
};

export const remainingFee = (agreedFee, downPayment) =>
  Math.max((Number(agreedFee) || 0) - (Number(downPayment) || 0), 0);

/**
 * Live schedule preview: [{ installment_number, due_date, amount }].
 * remaining_fee = max(agreed - down_payment, 0) split across n installments;
 * subsequent due dates = firstPaymentDate + k * interval (k=1,2,...).
 */
export const buildSchedulePreview = ({
  agreedFee,
  downPayment = 0,
  duration = 'MONTHLY',
  firstPaymentDate,
  numInstallments = null,
  durationMonths = null,
}) => {
  const remaining = remainingFee(agreedFee, downPayment);
  if (remaining <= 0) return [];
  const anchor = firstPaymentDate || todayStr();
  const n = numInstallments != null
    ? Math.max(1, Math.trunc(Number(numInstallments)) || 1)
    : numInstallmentsForDuration(durationMonths, duration, 1);
  const amounts = splitTotal(remaining, n);
  return amounts.map((amount, i) => ({
    installment_number: i + 1,
    due_date: addInterval(anchor, duration, i + 1),
    amount,
  }));
};

export const todayStr = () => {
  const d = new Date();
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
};
