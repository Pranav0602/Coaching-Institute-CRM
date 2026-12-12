import React, { useEffect, useMemo, useState } from 'react';
import {
  Box, Typography, Grid, Card, CardContent, Button, Table, TableBody,
  TableCell, TableHead, TableRow, Chip, Dialog, DialogTitle, DialogContent,
  DialogActions, TextField, MenuItem, Stack, Alert,
} from '@mui/material';
import Add from '@mui/icons-material/Add';
import Print from '@mui/icons-material/Print';
import CheckCircle from '@mui/icons-material/CheckCircle';
import api from '../../services/api';
import { apiErrorMessage } from '../../services/apiErrors';

const money = (value) => {
  if (value === null || value === undefined || value === '') return '—';
  const num = Number(value);
  return Number.isFinite(num) ? `₹${num.toLocaleString('en-IN')}` : '—';
};

const numberOrZero = (value) => {
  const num = Number(value || 0);
  return Number.isFinite(num) ? num : 0;
};

const asList = (res) => {
  const payload = res?.data ?? res ?? {};
  if (Array.isArray(payload)) return payload;
  if (Array.isArray(payload.results)) return payload.results;
  if (Array.isArray(payload.data)) return payload.data;
  if (Array.isArray(payload.data?.results)) return payload.data.results;
  return [];
};

const profileName = (profile) => profile?.student_name || profile?.user_detail?.full_name || [profile?.user_detail?.first_name, profile?.user_detail?.last_name].filter(Boolean).join(' ') || profile?.user_detail?.username || 'Unnamed student';
const profileUserId = (profile) => profile?.user || profile?.user_detail?.id || profile?.user_id || '';
const paymentDate = (value) => (value ? new Date(value).toLocaleDateString() : '—');
const receiptNumber = (payment) => payment?.receipt?.receipt_number || payment?.receipt_number || '—';
const receiptUrl = (payment) => payment?.receipt?.pdf_url || payment?.receipt?.url || payment?.pdf_url || '';
const paymentAmount = (payment) => numberOrZero(payment?.amount ?? payment?.payment?.amount);

export const AccountantDashboard = () => {
  const [openRecord, setOpenRecord] = useState(false);
  const [paymentForm, setPaymentForm] = useState({
    student_id: '',
    amount: '',
    payment_mode: 'UPI',
    reference_number: '',
  });
  const [receiptResult, setReceiptResult] = useState(null);
  const [payments, setPayments] = useState([]);
  const [students, setStudents] = useState([]);
  const [refunds, setRefunds] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [recordError, setRecordError] = useState('');

  const loadDashboard = async () => {
    setLoading(true); setError('');
    try {
      const [paymentRes, studentRes, refundRes] = await Promise.allSettled([
        api.get('/finance/payments/'),
        api.get('/profiles/students/'),
        api.get('/finance/refunds/'),
      ]);
      setPayments(paymentRes.status === 'fulfilled' ? asList(paymentRes.value) : []);
      setStudents(studentRes.status === 'fulfilled' ? asList(studentRes.value) : []);
      setRefunds(refundRes.status === 'fulfilled' ? asList(refundRes.value) : []);
      if (paymentRes.status === 'rejected' && studentRes.status === 'rejected' && refundRes.status === 'rejected') {
        setError(apiErrorMessage(paymentRes.reason, ['detail'], 'Could not load accountant dashboard data.'));
      }
    } catch (err) {
      setError(apiErrorMessage(err, ['detail'], 'Could not load accountant dashboard data.'));
    } finally { setLoading(false); }
  };

  useEffect(() => { loadDashboard(); }, []);

  const paymentTotals = useMemo(() => {
    const total = payments.reduce((sum, payment) => sum + paymentAmount(payment), 0);
    const today = new Date().toISOString().slice(0, 10);
    const todayRows = payments.filter((payment) => String(payment.payment_date || payment.created_at || '').slice(0, 10) === today);
    return {
      total,
      todayCount: todayRows.length,
      todayAmount: todayRows.reduce((sum, payment) => sum + paymentAmount(payment), 0),
    };
  }, [payments]);

  const pendingDues = useMemo(() => students.reduce((sum, student) => sum + numberOrZero(student.fee_summary?.pending_balance ?? student.pending_balance ?? student.outstanding_balance), 0), [students]);
  const pendingRefunds = refunds.filter((refund) => refund.status === 'REQUESTED').length;
  const recentPayments = [...payments].sort((a, b) => String(b.payment_date || b.created_at || '').localeCompare(String(a.payment_date || a.created_at || ''))).slice(0, 8);
  const selectedStudentName = students.find((student) => profileUserId(student) === paymentForm.student_id);

  const handleRecordPayment = async () => {
    setRecordError('');
    if (!paymentForm.student_id || paymentForm.amount === '' || numberOrZero(paymentForm.amount) <= 0) {
      setRecordError('Choose a student and enter an amount greater than zero.');
      return;
    }
    try {
      const res = await api.post('/finance/payments/record-payment/', {
        student_id: paymentForm.student_id,
        amount: Number(paymentForm.amount),
        payment_mode: paymentForm.payment_mode,
        reference_number: paymentForm.reference_number.trim() || undefined,
      });
      setReceiptResult(res?.data ?? res);
      setPaymentForm({ student_id: '', amount: '', payment_mode: 'UPI', reference_number: '' });
      await loadDashboard();
    } catch (err) {
      setReceiptResult(null);
      setRecordError(apiErrorMessage(err, ['amount', 'student_id', 'payment_mode', 'reference_number', 'detail'], 'Could not record payment.'));
    }
  };

  return (
    <Box>
      <Box sx={{ mb: 3, display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
        <Box>
          <Typography variant="h4" sx={{ fontWeight: 800 }}>Accountant Desk &amp; Fee Management</Typography>
          <Typography color="text.secondary">Fee Collection, Receipts, Discounts &amp; Refund Approvals</Typography>
        </Box>
        <Button variant="contained" color="secondary" startIcon={<Add />} onClick={() => { setOpenRecord(true); setReceiptResult(null); setRecordError(''); }}>Record Fee Payment</Button>
      </Box>

      {error && <Alert severity="error" sx={{ mb: 2 }}>{error}</Alert>}

      <Grid container spacing={2.5} sx={{ mb: 4 }}>
        <Grid item xs={12} sm={6} md={3}><Card sx={{ background: 'linear-gradient(135deg, rgba(16,185,129,0.15) 0%, rgba(16,185,129,0.05) 100%)' }}><CardContent>
          <Typography color="text.secondary" variant="body2" sx={{ fontWeight: 600 }}>Total Fee Collection</Typography><Typography variant="h4" sx={{ fontWeight: 800 }}>{money(paymentTotals.total)}</Typography><Typography variant="caption" color="text.secondary">Recorded payments</Typography>
        </CardContent></Card></Grid>
        <Grid item xs={12} sm={6} md={3}><Card sx={{ background: 'linear-gradient(135deg, rgba(245,158,11,0.15) 0%, rgba(245,158,11,0.05) 100%)' }}><CardContent>
          <Typography color="text.secondary" variant="body2" sx={{ fontWeight: 600 }}>Pending Dues</Typography><Typography variant="h4" sx={{ fontWeight: 800 }}>{money(pendingDues)}</Typography><Typography variant="caption" color="warning.main">Outstanding installments</Typography>
        </CardContent></Card></Grid>
        <Grid item xs={12} sm={6} md={3}><Card sx={{ background: 'linear-gradient(135deg, rgba(99,102,241,0.15) 0%, rgba(99,102,241,0.05) 100%)' }}><CardContent>
          <Typography color="text.secondary" variant="body2" sx={{ fontWeight: 600 }}>Today Receipts</Typography><Typography variant="h4" sx={{ fontWeight: 800 }}>{paymentTotals.todayCount}</Typography><Typography variant="caption" color="text.secondary">Total {money(paymentTotals.todayAmount)}</Typography>
        </CardContent></Card></Grid>
        <Grid item xs={12} sm={6} md={3}><Card sx={{ background: 'linear-gradient(135deg, rgba(239,68,68,0.15) 0%, rgba(239,68,68,0.05) 100%)' }}><CardContent>
          <Typography color="text.secondary" variant="body2" sx={{ fontWeight: 600 }}>Refund Requests</Typography><Typography variant="h4" sx={{ fontWeight: 800 }}>{pendingRefunds}</Typography><Typography variant="caption" color="error.main">Pending approval</Typography>
        </CardContent></Card></Grid>
      </Grid>

      <Card sx={{ p: 2.5 }}>
        <Typography variant="h6" sx={{ mb: 2 }}>Recent Fee Collection &amp; Receipts</Typography>
        {loading ? <Typography color="text.secondary">Loading payments…</Typography> : recentPayments.length === 0 ? <Typography color="text.secondary">No fee payments recorded yet.</Typography> : (
          <Table>
            <TableHead><TableRow><TableCell>Receipt No</TableCell><TableCell>Student Name</TableCell><TableCell>Amount</TableCell><TableCell>Mode</TableCell><TableCell>Ref Number</TableCell><TableCell>Date</TableCell><TableCell>Action</TableCell></TableRow></TableHead>
            <TableBody>
              {recentPayments.map((payment, index) => (
                <TableRow key={payment.id || receiptNumber(payment) || index}>
                  <TableCell>{receiptNumber(payment)}</TableCell><TableCell>{payment.student_name || '—'}</TableCell><TableCell>{money(paymentAmount(payment))}</TableCell>
                  <TableCell><Chip label={payment.payment_mode || payment.payment?.payment_mode || '—'} size="small" /></TableCell><TableCell>{payment.reference_number || payment.payment?.reference_number || '—'}</TableCell><TableCell>{paymentDate(payment.payment_date || payment.created_at)}</TableCell>
                  <TableCell>{receiptUrl(payment) ? <Button size="small" startIcon={<Print />} onClick={() => window.open(receiptUrl(payment), '_blank', 'noopener,noreferrer')}>Print PDF</Button> : 'No receipt file'}</TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        )}
      </Card>

      <Dialog open={openRecord} onClose={() => setOpenRecord(false)} maxWidth="sm" fullWidth>
        <DialogTitle sx={{ fontWeight: 700 }}>Record Student Fee Payment</DialogTitle>
        <DialogContent>
          {recordError && <Alert severity="error" sx={{ mt: 1, mb: 1 }}>{recordError}</Alert>}
          {!receiptResult ? (
            <Stack spacing={2} sx={{ mt: 1 }}>
              <TextField select label="Student" fullWidth value={paymentForm.student_id} onChange={(e) => setPaymentForm({ ...paymentForm, student_id: e.target.value })}>
                <MenuItem value="">Select student</MenuItem>
                {students.map((student, index) => <MenuItem key={profileUserId(student) || index} value={profileUserId(student)}>{profileName(student)}{student.reg_no ? ` (${student.reg_no})` : ''}</MenuItem>)}
              </TextField>
              {selectedStudentName && <Typography variant="caption">Selected: {profileName(selectedStudentName)}</Typography>}
              <TextField label="Amount Paid (INR)" fullWidth type="number" value={paymentForm.amount} onChange={(e) => setPaymentForm({ ...paymentForm, amount: e.target.value })} />
              <TextField select label="Payment Mode" fullWidth value={paymentForm.payment_mode} onChange={(e) => setPaymentForm({ ...paymentForm, payment_mode: e.target.value })}>
                <MenuItem value="UPI">UPI</MenuItem><MenuItem value="CARD">Credit/Debit Card</MenuItem><MenuItem value="CASH">Cash</MenuItem><MenuItem value="BANK_TRANSFER">Bank Transfer</MenuItem>
              </TextField>
              <TextField label="Reference / Transaction No" fullWidth value={paymentForm.reference_number} onChange={(e) => setPaymentForm({ ...paymentForm, reference_number: e.target.value })} />
            </Stack>
          ) : (
            <Box sx={{ textAlign: 'center', py: 3 }}>
              <CheckCircle color="success" sx={{ fontSize: 60, mb: 1 }} /><Typography variant="h6" sx={{ fontWeight: 700 }}>Payment Recorded Successfully!</Typography>
              <Typography variant="body2" color="text.secondary" sx={{ mt: 1 }}>Generated Receipt: <strong>{receiptNumber(receiptResult)}</strong></Typography>
              <Typography variant="body2" color="text.secondary">Amount: {money(paymentAmount(receiptResult))} ({receiptResult.payment_mode})</Typography>
            </Box>
          )}
        </DialogContent>
        <DialogActions>
          {!receiptResult ? <><Button onClick={() => setOpenRecord(false)}>Cancel</Button><Button variant="contained" color="secondary" onClick={handleRecordPayment}>Save &amp; Generate Receipt</Button></> : <Button variant="contained" onClick={() => { setOpenRecord(false); setReceiptResult(null); }}>Done</Button>}
        </DialogActions>
      </Dialog>
    </Box>
  );
};
