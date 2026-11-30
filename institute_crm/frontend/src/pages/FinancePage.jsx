import React, { useState, useEffect, useCallback } from 'react';
import { SimplePage } from './PageLayout';
import api, { unwrapList } from '../services/api';
import { useAuth, ROLES } from '../context/AuthContext';
import { Box, Button, Dialog, DialogActions, DialogContent, DialogTitle, MenuItem, TextField, Typography } from '@mui/material';

const fmtMoney = (value) =>
  value === null || value === undefined || value === ''
    ? '—'
    : `₹${Number(value).toLocaleString()}`;

const FINANCE_WRITERS = [ROLES.RECEPTIONIST, ROLES.BRANCH_ADMIN, ROLES.SUPER_ADMIN, ROLES.ACCOUNTANT];
const PAYMENT_MODES = ['CASH', 'CARD', 'UPI', 'BANK_TRANSFER'];

export const FinancePage = () => {
  const { user } = useAuth();
  const canWrite = FINANCE_WRITERS.includes(user?.role_code);
  const [payments, setPayments] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [errorDetail, setErrorDetail] = useState('');

  // record-payment dialog
  const [recordOpen, setRecordOpen] = useState(false);
  const [recordForm, setRecordForm] = useState({ student_id: '', installment_id: '', amount: '', payment_mode: 'UPI', reference_number: '' });
  const [recordError, setRecordError] = useState(null);
  const [recordSaving, setRecordSaving] = useState(false);

  // edit-amount dialog
  const [editOpen, setEditOpen] = useState(false);
  const [editPayment, setEditPayment] = useState(null);
  const [editAmount, setEditAmount] = useState('');
  const [editError, setEditError] = useState(null);
  const [editSaving, setEditSaving] = useState(false);

  const fetchPayments = useCallback(() => {
    setLoading(true);
    setError(null);
    setErrorDetail('');
    api
      .get('/finance/payments/')
      .then((res) => setPayments(unwrapList(res)))
      .catch((err) => {
        setPayments([]);
        setError(err?.detail || 'Could not load payments.');
        setErrorDetail(err?.message || '');
      })
      .finally(() => setLoading(false));
  }, []);

  useEffect(() => {
    fetchPayments();
  }, [fetchPayments]);

  const handleRecord = async () => {
    setRecordSaving(true);
    setRecordError(null);
    try {
      const payload = {
        student_id: recordForm.student_id.trim(),
        amount: Number(recordForm.amount),
        payment_mode: recordForm.payment_mode,
      };
      if (recordForm.installment_id.trim()) payload.installment_id = recordForm.installment_id.trim();
      if (recordForm.reference_number.trim()) payload.reference_number = recordForm.reference_number.trim();
      await api.post('/finance/payments/record-payment/', payload);
      setRecordOpen(false);
      setRecordForm({ student_id: '', installment_id: '', amount: '', payment_mode: 'UPI', reference_number: '' });
      fetchPayments();
    } catch (err) {
      setRecordError(err?.response?.data?.message || err?.detail || err?.message || 'Could not record payment.');
    } finally {
      setRecordSaving(false);
    }
  };

  const openEdit = (p) => { setEditPayment(p); setEditAmount(p.amount); setEditError(null); setEditOpen(true); };

  const handleEdit = async () => {
    setEditSaving(true);
    setEditError(null);
    try {
      await api.patch(`/finance/payments/${editPayment.id}/edit-amount/`, { amount: Number(editAmount) });
      setEditOpen(false);
      fetchPayments();
    } catch (err) {
      setEditError(err?.response?.data?.message || err?.detail || err?.message || 'Could not edit payment.');
    } finally {
      setEditSaving(false);
    }
  };

  const now = new Date();
  const monthStart = new Date(now.getFullYear(), now.getMonth(), 1);
  const collectedThisMonth = payments
    .filter((p) => p.payment_date && new Date(p.payment_date) >= monthStart)
    .reduce((sum, p) => sum + Number(p.amount || 0), 0);
  const totalCollected = payments.reduce((sum, p) => sum + Number(p.amount || 0), 0);

  const metrics = [
    { label: 'Collected This Month', value: fmtMoney(collectedThisMonth), color: 'success.main' },
    { label: 'Total Collected', value: fmtMoney(totalCollected) },
    { label: 'Payment Records', value: payments.length },
  ];

  return (
    <>
      <SimplePage
        title="Financial Accounts"
        subtitle="Fee collection and recent transactions. Reception staff can record payments and edit a recorded amount."
        metrics={metrics}
        loading={loading}
        error={error}
        errorDetail={errorDetail}
        onRetry={fetchPayments}
        tableTitle="Recent payments"
        columns={[
          { key: 'student_name', label: 'Student' },
          { key: 'amount', label: 'Amount' },
          { key: 'payment_mode', label: 'Mode' },
          { key: 'reference_number', label: 'Reference' },
          { key: 'receipt', label: 'Receipt' },
          { key: 'payment_date', label: 'Date' },
          ...(canWrite ? [{ key: 'actions', label: '' }] : []),
        ]}
        rows={payments.map((p) => ({
          ...p,
          amount: fmtMoney(p.amount),
          reference_number: p.reference_number || '—',
          receipt: p.receipt?.receipt_number || '—',
          payment_date: p.payment_date ? new Date(p.payment_date).toLocaleDateString() : '—',
          actions: canWrite ? <Button size="small" onClick={() => openEdit(p)}>Edit amount</Button> : null,
        }))}
        emptyMessage="No payments recorded yet."
      />
      {canWrite && (
        <Box sx={{ px: 2, pb: 2 }}>
          <Button variant="contained" onClick={() => { setRecordOpen(true); setRecordError(null); }}>Record payment</Button>
        </Box>
      )}

      <Dialog open={recordOpen} onClose={() => !recordSaving && setRecordOpen(false)} maxWidth="xs" fullWidth>
        <DialogTitle>Record payment</DialogTitle>
        <DialogContent>
          {recordError && <Typography color="error" sx={{ mb: 1 }}>{recordError}</Typography>}
          <TextField label="Student ID" fullWidth sx={{ mt: 1, mb: 1 }} value={recordForm.student_id} onChange={(e) => setRecordForm({ ...recordForm, student_id: e.target.value })} />
          <TextField label="Installment ID (optional)" fullWidth sx={{ mb: 1 }} value={recordForm.installment_id} onChange={(e) => setRecordForm({ ...recordForm, installment_id: e.target.value })} />
          <TextField label="Amount (₹)" type="number" fullWidth sx={{ mb: 1 }} value={recordForm.amount} onChange={(e) => setRecordForm({ ...recordForm, amount: e.target.value })} inputProps={{ min: 0.01, step: '0.01' }} />
          <TextField select label="Mode" fullWidth sx={{ mb: 1 }} value={recordForm.payment_mode} onChange={(e) => setRecordForm({ ...recordForm, payment_mode: e.target.value })}>
            {PAYMENT_MODES.map((m) => <MenuItem key={m} value={m}>{m}</MenuItem>)}
          </TextField>
          <TextField label="Reference (optional)" fullWidth value={recordForm.reference_number} onChange={(e) => setRecordForm({ ...recordForm, reference_number: e.target.value })} />
        </DialogContent>
        <DialogActions>
          <Button onClick={() => setRecordOpen(false)} disabled={recordSaving}>Cancel</Button>
          <Button variant="contained" onClick={handleRecord} disabled={recordSaving || !recordForm.student_id || !(Number(recordForm.amount) > 0)}>{recordSaving ? 'Saving…' : 'Record'}</Button>
        </DialogActions>
      </Dialog>

      <Dialog open={editOpen} onClose={() => !editSaving && setEditOpen(false)} maxWidth="xs" fullWidth>
        <DialogTitle>Edit payment amount</DialogTitle>
        <DialogContent>
          {editError && <Typography color="error" sx={{ mb: 1 }}>{editError}</Typography>}
          <Typography variant="caption" color="text.secondary">The linked receipt stays attached and shows the corrected amount.</Typography>
          <TextField label="Amount (₹)" type="number" fullWidth sx={{ mt: 1 }} value={editAmount} onChange={(e) => setEditAmount(e.target.value)} inputProps={{ min: 0.01, step: '0.01' }} />
        </DialogContent>
        <DialogActions>
          <Button onClick={() => setEditOpen(false)} disabled={editSaving}>Cancel</Button>
          <Button variant="contained" onClick={handleEdit} disabled={editSaving || !(Number(editAmount) > 0)}>{editSaving ? 'Saving…' : 'Save'}</Button>
        </DialogActions>
      </Dialog>
    </>
  );
};
