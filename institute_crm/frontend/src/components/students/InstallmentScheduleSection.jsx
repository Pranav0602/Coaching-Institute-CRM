import React, { useCallback, useEffect, useState } from 'react';
import {
  Alert, Box, Button, Chip, CircularProgress, Grid, Paper, Table, TableBody,
  TableCell, TableContainer, TableHead, TableRow, TextField, Typography,
} from '@mui/material';
import { Edit } from '@mui/icons-material';
import api from '../../services/api';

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
 * Read-only for students/parents; staff with profile-edit rights can edit count
 * + per-row due date/amount. Server re-validates + atomically applies.
 */
export const InstallmentScheduleSection = ({ studentId, agreedFee, canEdit, onChanged }) => {
  const [rows, setRows] = useState([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(null);
  const [editing, setEditing] = useState(false);
  const [saving, setSaving] = useState(false);
  const [saveError, setSaveError] = useState(null);
  const [notice, setNotice] = useState(null);
  const [count, setCount] = useState(1);
  const [draft, setDraft] = useState([]);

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
    return () => { cancelled = true; };
  }, [studentId]);

  useEffect(() => { setNotice(null); setSaveError(null); return load(); }, [load]);

  const scheduledTotal = draft.reduce((s, r) => s + Number(r.amount || 0), 0);
  const targetTotal = Number(agreedFee ?? 0);

  const beginEdit = () => {
    const initial = rows.length
      ? rows.map((r) => ({ id: r.id, due_date: r.due_date || '', amount: String(r.amount ?? ''), paid_amount: r.paid_amount }))
      : [{ id: null, due_date: '', amount: '', paid_amount: '0.00' }];
    setDraft(initial);
    setCount(initial.length);
    setSaveError(null);
    setNotice(null);
    setEditing(true);
  };

  const setRowCount = (n) => {
    const num = Math.max(1, Number(n) || 1);
    setCount(num);
    setDraft((prev) => {
      const next = [...prev];
      while (next.length < num) next.push({ id: null, due_date: '', amount: '', paid_amount: '0.00' });
      return next.slice(0, num);
    });
  };

  const updateRow = (idx, field) => (e) => {
    const value = e.target.value;
    setDraft((prev) => prev.map((r, i) => (i === idx ? { ...r, [field]: value } : r)));
  };

  const handleSave = async () => {
    setSaving(true);
    setSaveError(null);
    setNotice(null);
    try {
      const payload = {
        student_id: studentId,
        num_installments: Number(count),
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
          <Grid container spacing={1.5} sx={{ mb: 1.5, alignItems: 'center' }}>
            <Grid item xs={12} sm={4}>
              <TextField label="Installment count" type="number" fullWidth size="small" value={count}
                onChange={(e) => setRowCount(e.target.value)} inputProps={{ min: 1, step: 1 }} />
            </Grid>
            <Grid item xs={12} sm={8}>
              <Typography variant="caption" color={Math.abs(scheduledTotal - targetTotal) < 0.005 ? 'success.main' : 'error.main'}>
                Scheduled ₹{scheduledTotal.toFixed(2)} / ₹{targetTotal.toFixed(2)} (must match agreed fee)
              </Typography>
            </Grid>
          </Grid>
          {draft.map((row, idx) => (
            <Grid container spacing={1} sx={{ mb: 1 }} key={idx}>
              <Grid item xs={2} sm={1}><TextField label="#" fullWidth size="small" disabled value={idx + 1} /></Grid>
              <Grid item xs={5} sm={4}>
                <TextField label="Due date" type="date" fullWidth size="small" value={row.due_date} onChange={updateRow(idx, 'due_date')} InputLabelProps={{ shrink: true }} />
              </Grid>
              <Grid item xs={5} sm={3}>
                <TextField label="Amount (₹)" type="number" fullWidth size="small" value={row.amount} onChange={updateRow(idx, 'amount')} inputProps={{ min: 0, step: '0.01' }} />
              </Grid>
              <Grid item xs={12} sm={4}>
                <Typography variant="caption" color="text.secondary">Paid: {money(row.paid_amount ?? '0.00')}</Typography>
              </Grid>
            </Grid>
          ))}
          <Box sx={{ display: 'flex', gap: 1, mt: 1 }}>
            <Button size="small" onClick={() => { setEditing(false); setSaveError(null); }} disabled={saving}>Cancel</Button>
            <Button size="small" variant="contained" onClick={handleSave} disabled={saving}>{saving ? 'Saving…' : 'Save schedule'}</Button>
          </Box>
        </Paper>
      ) : rows.length === 0 ? (
        <Alert severity="info">
          No installment schedule yet.{canEdit ? ' Use “Edit schedule” to create one.' : ''}
        </Alert>
      ) : (
        <TableContainer component={Paper} variant="outlined">
          <Table size="small">
            <TableHead>
              <TableRow>
                <TableCell>#</TableCell>
                <TableCell>Due date</TableCell>
                <TableCell align="right">Amount</TableCell>
                <TableCell align="right">Paid</TableCell>
                <TableCell align="right">Remaining</TableCell>
                <TableCell>Status</TableCell>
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
