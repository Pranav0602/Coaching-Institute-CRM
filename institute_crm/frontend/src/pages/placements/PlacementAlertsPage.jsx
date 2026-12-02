import React, { useCallback, useEffect, useState } from 'react';
import {
  Alert, Box, Button, Card, CardContent, Chip, CircularProgress, FormControl, Grid,
  InputLabel, MenuItem, Select, Stack, Table, TableBody, TableCell, TableHead, TableRow,
  TextField, Typography,
} from '@mui/material';
import { Campaign, Refresh } from '@mui/icons-material';
import { PageHeader } from '../PageLayout';
import placementsApi from '../../services/placements';

const CHANNELS = ['IN_APP', 'EMAIL', 'WHATSAPP', 'ALL'];
const AUDIENCES = ['STUDENTS', 'PARENTS', 'ALL'];

const fmt = (v) => (v ? new Date(v).toLocaleString() : '—');

export const PlacementAlertsPage = () => {
  const [batches, setBatches] = useState([]);
  const [offers, setOffers] = useState([]);
  const [alerts, setAlerts] = useState([]);
  const [loading, setLoading] = useState(true);
  const [sending, setSending] = useState(false);
  const [notice, setNotice] = useState(null);
  const [error, setError] = useState(null);

  const [form, setForm] = useState({
    batch_ids: [], title: '', message: '', channel: 'IN_APP', target_audience: 'STUDENTS', job_offer_id: '',
  });

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const [b, o, a] = await Promise.all([
        placementsApi.batches().catch(() => []),
        placementsApi.listOffers().catch(() => []),
        placementsApi.listAlerts().catch(() => []),
      ]);
      setBatches(b || []); setOffers(o || []); setAlerts(a || []);
    } finally { setLoading(false); }
  }, []);

  useEffect(() => { load(); }, [load]);

  const send = async () => {
    setError(null); setNotice(null);
    if (!form.batch_ids.length) { setError('Select at least one batch.'); return; }
    if (!form.title.trim() || !form.message.trim()) { setError('Title and message are required.'); return; }
    setSending(true);
    try {
      const payload = { ...form, job_offer_id: form.job_offer_id || null };
      await placementsApi.sendBatchAlert(payload);
      setNotice('Placement alert sent.');
      setForm({ ...form, title: '', message: '', batch_ids: [] });
      await load();
    } catch (e) {
      setError(e?.message || 'Could not send alert.');
    } finally { setSending(false); }
  };

  return (
    <Box>
      <PageHeader title="Placement Alerts" subtitle="Send placement alerts to specific batches and view history." />
      {notice && <Alert severity="success" sx={{ mb: 2 }}>{notice}</Alert>}
      {error && <Alert severity="error" sx={{ mb: 2 }}>{error}</Alert>}

      <Card sx={{ p: 2, mb: 3 }}>
        <Typography variant="h6" sx={{ mb: 2 }}>Compose alert</Typography>
        <Grid container spacing={2}>
          <Grid item xs={12} md={6}>
            <FormControl fullWidth><InputLabel>Batches</InputLabel>
              <Select multiple label="Batches" value={form.batch_ids} onChange={(e) => setForm({ ...form, batch_ids: e.target.value })}
                renderValue={(sel) => sel.map((id) => batches.find((b) => b.id === id)?.name || id).join(', ')}>
                {batches.map((b) => <MenuItem key={b.id} value={b.id}>{b.name}</MenuItem>)}
              </Select></FormControl>
          </Grid>
          <Grid item xs={12} sm={6} md={3}>
            <FormControl fullWidth><InputLabel>Channel</InputLabel>
              <Select label="Channel" value={form.channel} onChange={(e) => setForm({ ...form, channel: e.target.value })}>
                {CHANNELS.map((c) => <MenuItem key={c} value={c}>{c}</MenuItem>)}
              </Select></FormControl>
          </Grid>
          <Grid item xs={12} sm={6} md={3}>
            <FormControl fullWidth><InputLabel>Audience</InputLabel>
              <Select label="Audience" value={form.target_audience} onChange={(e) => setForm({ ...form, target_audience: e.target.value })}>
                {AUDIENCES.map((c) => <MenuItem key={c} value={c}>{c}</MenuItem>)}
              </Select></FormControl>
          </Grid>
          <Grid item xs={12} md={6}>
            <FormControl fullWidth><InputLabel>Link job offer (optional)</InputLabel>
              <Select label="Link job offer" value={form.job_offer_id} onChange={(e) => setForm({ ...form, job_offer_id: e.target.value })}>
                <MenuItem value="">None</MenuItem>
                {offers.map((o) => <MenuItem key={o.id} value={o.id}>{o.company_name} — {o.job_title}</MenuItem>)}
              </Select></FormControl>
          </Grid>
          <Grid item xs={12}><TextField fullWidth label="Title" value={form.title} onChange={(e) => setForm({ ...form, title: e.target.value })} /></Grid>
          <Grid item xs={12}><TextField fullWidth multiline minRows={3} label="Message" value={form.message} onChange={(e) => setForm({ ...form, message: e.target.value })} /></Grid>
        </Grid>
        <Stack direction="row" spacing={1} sx={{ mt: 2 }}>
          <Button variant="contained" startIcon={<Campaign />} onClick={send} disabled={sending}>{sending ? 'Sending…' : 'Send Alert'}</Button>
        </Stack>
      </Card>

      <Card>
        <CardContent><Typography variant="h6" sx={{ mb: 1 }}>Sent alert history</Typography>
          {loading ? <CircularProgress /> : (
            <Table size="small">
              <TableHead><TableRow>
                <TableCell>Title</TableCell><TableCell>Batches</TableCell><TableCell>Channel</TableCell>
                <TableCell>Recipients</TableCell><TableCell>Linked offer</TableCell><TableCell>Sent</TableCell>
              </TableRow></TableHead>
              <TableBody>
                {alerts.length === 0 ? <TableRow><TableCell colSpan={6} align="center"><Typography color="text.secondary" sx={{ py: 3 }}>No alerts sent yet.</Typography></TableCell></TableRow>
                  : alerts.map((a) => (
                    <TableRow key={a.id} hover>
                      <TableCell>{a.title}</TableCell>
                      <TableCell>{(a.batch_names || []).join(', ') || '—'}</TableCell>
                      <TableCell><Chip size="small" label={a.channel} /></TableCell>
                      <TableCell>{a.recipient_count}</TableCell>
                      <TableCell>{a.job_offer_title || '—'}</TableCell>
                      <TableCell>{fmt(a.sent_at)}</TableCell>
                    </TableRow>
                  ))}
              </TableBody>
            </Table>
          )}
          <Stack direction="row" sx={{ mt: 1 }}><Button size="small" startIcon={<Refresh />} onClick={load}>Refresh</Button></Stack>
        </CardContent>
      </Card>
    </Box>
  );
};

export default PlacementAlertsPage;
