import React, { useCallback, useEffect, useMemo, useState } from 'react';
import {
  Alert, Box, Button, Chip, CircularProgress, Grid, MenuItem, Paper, Stack, Table, TableBody,
  TableCell, TableContainer, TableHead, TableRow, TextField, Typography,
} from '@mui/material';
import Edit from '@mui/icons-material/Edit';
import api from '../../services/api';
import {
  INSTALLMENT_DURATIONS, buildSchedulePreview, remainingFee, numInstallmentsForDuration, todayStr,
} from './installmentSchedule';

const money = (value) => {
  if (value === null || value === undefined || value === '') return '—';
  const num = Number(value);
  if (Number.isNaN(num)) return value;
  return `₹${num.toLocaleString('en-IN')}`;
};

const formatDate = (value) => {
  if (!value) return '—';
  try { return new Date(value).toLocaleDateString(undefined, { dateStyle: 'medium' }); } catch { return value; }
};

const errMsg = (err, fallback) => {
  const data = err?.response?.data ?? err ?? {};
  if (typeof data?.message === 'string' && data.message) return data.message;
  if (typeof data?.detail === 'string' && data.detail) return data.detail;
  const errs = data?.errors;
  if (errs && typeof errs === 'object') {
    const first = Array.isArray(errs) ? errs[0] : Object.values(errs)[0];
    if (typeof first === 'string') return first;
    if (Array.isArray(first) && first.length) return String(first[0]);
  }
  return err?.message || fallback;
};

const statusColor = (s) => ({ PAID: 'success', PARTIALLY_PAID: 'warning', OVERDUE: 'error', PENDING: 'default' }[s] || 'default');

/**
 * Installment schedule for an already-registered student.
 * Read-only for students/parents; staff with profile-edit rights can edit.
 * Duration-driven scheduling + down payment; explicit per-row edits preserved.
 * Server re-validates + atomically applies; paid/partially-paid protection kept.
 */
export const InstallmentScheduleSection = ({ studentId, agreedFee, canEdit, onChanged, courseDurationMonths }) => {
  const [rows, setRows] = useState([]);
  const [feePlan, setFeePlan] = useState(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(null);
  const [editing, setEditing] = useState(false);
  const [saving, setSaving] = useState(false);
  const [saveError, setSaveError] = useState(null);
  const [notice, setNotice] = useState(null);

  // duration-driven draft controls
  const [duration, setDuration] = useState('MONTHLY');
  const [firstPaymentDate, setFirstPaymentDate] = useState(todayStr());
  const [numInstallments, setNumInstallments] = useState('');
  const [downPayment, setDownPayment] = useState('0');
  const [draft, setDraft] = useState([]); // explicit rows (preserved + editable)

  const load = useCallback(() => {
    if (!studentId) return undefined;
    let cancelled = false;
    setLoading(true);
    setError(null);
    api.get('/finance/installments/', { params: { student_id: studentId } })
      .then((res) => {
        if (cancelled) return;
        const list = res?.data ?? res;
        const arr = Array.isArray(list) ? list : (list?.results || list?.data || []);
        setRows(Array.isArray(arr) ? arr : []);
      })
      .catch((err) => { if (!cancelled) { setRows([]); setError(errMsg(err, 'Could not load installment schedule.')); } })
      .finally(() => { if (!cancelled) setLoading(false); });
    // fetch current plan for duration/down-payment defaults
    api.get('/finance/fee-plans/', { params: { student_id: studentId } })
      .then((res) => {
        if (cancelled) return;
        const list = res?.data ?? res;
        const arr = Array.isArray(list) ? list : (list?.results || list?.data || []);
        const plan = (Array.isArray(arr) ? arr : [])[0] || null;
        setFeePlan(plan);
        if (plan?.installment_duration) setDuration(plan.installment_duration);
        if (plan?.down_payment !== undefined && plan?.down_payment !== null) setDownPayment(String(plan.down_payment));
      })
      .catch(() => { /* plan optional */ });
    return () => { cancelled = true; };
  }, [studentId]);

  useEffect(() => { setNotice(null); setSaveError(null); return load(); }, [load]);

  const targetTotal = Number(agreedFee ?? 0);
  const downPaymentNum = Number(downPayment || 0);
  const remainingFeeNum = remainingFee(targetTotal, downPaymentNum);

  const autoCount = numInstallmentsForDuration(courseDurationMonths, duration, 1);
  const effectiveCount = numInstallments !== '' ? Math.max(1, Number(numInstallments) || 1) : (draft.length || autoCount);

  // live preview from duration controls
  const preview = useMemo(
    () => buildSchedulePreview({
      agreedFee: targetTotal, downPayment: downPaymentNum, duration,
      firstPaymentDate, numInstallments: effectiveCount, durationMonths: courseDurationMonths,
    }),
    [targetTotal, downPaymentNum, duration, firstPaymentDate, effectiveCount, courseDurationMonths],
  );

  const scheduledTotal = draft.reduce((s, r) => s + Number(r.amount || 0), 0);

  const beginEdit = () => {
    const initial = rows.length
      ? rows.map((r) => ({ id: r.id, due_date: r.due_date || '', amount: String(r.amount ?? ''), paid_amount: r.paid_amount }))
      : preview.map((p) => ({ id: null, due_date: p.due_date, amount: String(p.amount), paid_amount: '0.00' }));
    setDraft(initial.length ? initial : [{ id: null, due_date: '', amount: '', paid_amount: '0.00' }]);
    setSaveError(null);
    setNotice(null);
    setEditing(true);
  };

  const updateRow = (idx, field) => (e) => {
    const value = e.target.value;
    setDraft((prev) => prev.map((r, i) => (i === idx ? { ...r, [field]: value } : r)));
  };

  // regenerate draft from duration controls (drops paid protection check server-side)
  const applyDurationSchedule = () => {
    const generated = preview.map((p) => ({ id: null, due_date: p.due_date, amount: String(p.amount), paid_amount: '0.00' }));
    setDraft(generated.length ? generated : [{ id: null, due_date: '', amount: '', paid_amount: '0.00' }]);
  };

  const addRow = () => setDraft((prev) => [...prev, { id: null, due_date: '', amount: '', paid_amount: '0.00' }]);
  const removeRow = (idx) => setDraft((prev) => prev.filter((_, i) => i !== idx));

  const handleSave = async () => {
    setSaving(true);
    setSaveError(null);
    setNotice(null);
    try {
      const payload = {
        student_id: studentId,
        num_installments: draft.length,
        installment_duration: duration,
        down_payment: downPaymentNum,
        first_payment_date: firstPaymentDate,
        installments: draft.map((r) => ({
          ...(r.id ? { id: r.id } : {}),
          due_date: r.due_date,
          amount: Number(r.amount || 0),
        })),
      };
      await api.post('/finance/fee-plans/update-plan/', payload);
      setNotice('Installment schedule saved.');
      setEditing(false);
      load();
      onChanged?.();
    } catch (err) {
      setSaveError(errMsg(err, 'Could not save installment schedule.'));
    } finally {
      setSaving(false);
    }
  };

  return (
    <Box sx={{ mt: 1 }}>
      <Box sx={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
        <Typography variant="subtitle2" sx={{ fontWeight: 800, mt: 1, mb: 1 }}>Installments</Typography>
        {canEdit && !editing && (
          <Button size="small" startIcon={<Edit />} onClick={beginEdit} disabled={loading}>Edit schedule</Button>
        )}
      </Box>

      {notice && <Alert severity="success" sx={{ mb: 1 }}>{notice}</Alert>}
      {saveError && <Alert severity="error" sx={{ mb: 1 }}>{saveError}</Alert>}

      {loading ? (
        <Box sx={{ display: 'flex', justifyContent: 'center', py: 3 }}><CircularProgress size={22} /><Typography variant="caption" sx={{ ml: 1 }}>Loading schedule…</Typography></Box>
      ) : error ? (
        <Alert severity="error" action={<Button color="inherit" size="small" onClick={load}>Retry</Button>}>{error}</Alert>
      ) : editing ? (
        <Paper variant="outlined" sx={{ p: 2 }}>
          <Grid container spacing={1.5} sx={{ mb: 1.5 }}>
            <Grid item xs={12} sm={3}>
              <TextField select label="Payment Duration / Interval" fullWidth size="small" value={duration} onChange={(e) => setDuration(e.target.value)}>
                {INSTALLMENT_DURATIONS.map((d) => <MenuItem key={d.value} value={d.value}>{d.label}</MenuItem>)}
              </TextField>
            </Grid>
            <Grid item xs={12} sm={3}>
              <TextField label="First Payment Date" type="date" fullWidth size="small" InputLabelProps={{ shrink: true }} value={firstPaymentDate} onChange={(e) => setFirstPaymentDate(e.target.value)} />
            </Grid>
            <Grid item xs={12} sm={3}>
              <TextField label="Down Payment (₹)" type="number" fullWidth size="small" value={downPayment} onChange={(e) => setDownPayment(e.target.value)} inputProps={{ min: 0, step: '0.01' }} />
            </Grid>
            <Grid item xs={12} sm={3}>
              <TextField label="Number of installments" type="number" fullWidth size="small" value={numInstallments} placeholder={String(autoCount)} onChange={(e) => setNumInstallments(e.target.value)} inputProps={{ min: 1, step: 1 }} />
            </Grid>
          </Grid>
          <Stack direction="row" spacing={1} sx={{ mb: 1 }}>
            <Button size="small" variant="outlined" onClick={applyDurationSchedule}>Regenerate from duration</Button>
            <Button size="small" variant="outlined" onClick={addRow}>Add row</Button>
          </Stack>
          <Typography variant="caption" sx={{ display: 'block', mb: 1 }}>
            Remaining / Pending Fee to Schedule: {money(remainingFeeNum)}
          </Typography>
          <Typography variant="caption" color={Math.abs(scheduledTotal - remainingFeeNum) < 0.005 ? 'success.main' : 'error.main'} sx={{ display: 'block', mb: 1 }}>
            Scheduled {money(scheduledTotal)} / {money(remainingFeeNum)} (scheduled + down payment must match agreed fee)
          </Typography>
          {draft.map((row, idx) => (
            <Grid container spacing={1} sx={{ mb: 1 }} key={idx}>
              <Grid item xs={2} sm={1}><TextField label="#" fullWidth size="small" disabled value={idx + 1} /></Grid>
              <Grid item xs={5} sm={4}>
                <TextField label="Due date" type="date" fullWidth size="small" value={row.due_date} onChange={updateRow(idx, 'due_date')} InputLabelProps={{ shrink: true }} />
              </Grid>
              <Grid item xs={5} sm={3}>
                <TextField label="Amount (₹)" type="number" fullWidth size="small" value={row.amount} onChange={updateRow(idx, 'amount')} inputProps={{ min: 0, step: '0.01' }} />
              </Grid>
              <Grid item xs={12} sm={3}>
                <Typography variant="caption" color="text.secondary">Paid: {money(row.paid_amount ?? '0.00')}</Typography>
              </Grid>
              <Grid item xs={12} sm={1}><Button size="small" color="error" onClick={() => removeRow(idx)} disabled={draft.length <= 1}>✕</Button></Grid>
            </Grid>
          ))}
          <Box sx={{ display: 'flex', gap: 1, mt: 1 }}>
            <Button size="small" onClick={() => { setEditing(false); setSaveError(null); }} disabled={saving}>Cancel</Button>
            <Button size="small" variant="contained" onClick={handleSave} disabled={saving}>{saving ? 'Saving…' : 'Save schedule'}</Button>
          </Box>
        </Paper>
      ) : rows.length === 0 ? (
        <Alert severity="info">No installment schedule yet.{canEdit ? ' Use “Edit schedule” to create one.' : ''}</Alert>
      ) : (
        <TableContainer component={Paper} variant="outlined">
          <Table size="small">
            <TableHead>
              <TableRow>
                <TableCell>#</TableCell><TableCell>Due date</TableCell><TableCell align="right">Amount</TableCell>
                <TableCell align="right">Paid</TableCell><TableCell align="right">Remaining</TableCell><TableCell>Status</TableCell>
              </TableRow>
            </TableHead>
            <TableBody>
              {rows.map((r) => (
                <TableRow key={r.id}>
                  <TableCell>{r.installment_number}</TableCell>
                  <TableCell>{formatDate(r.due_date)}</TableCell>
                  <TableCell align="right">{money(r.amount)}</TableCell>
                  <TableCell align="right">{money(r.paid_amount)}</TableCell>
                  <TableCell align="right">{money(r.remaining_amount)}</TableCell>
                  <TableCell><Chip size="small" color={statusColor(r.status)} label={r.status} /></TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </TableContainer>
      )}
    </Box>
  );
};
