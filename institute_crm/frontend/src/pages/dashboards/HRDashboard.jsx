import React, { useCallback, useEffect, useState } from 'react';
import {
  Box, Button, Card, Chip, Grid, Stack, Typography,
} from '@mui/material';
import { AddCircleOutline, Campaign, WorkOutline } from '@mui/icons-material';
import { useNavigate } from 'react-router-dom';
import { PageHeader, MetricCards } from '../PageLayout';
import placementsApi from '../../services/placements';

const fmtDate = (v) => (v ? new Date(v).toLocaleDateString() : '—');

const PIPELINE = ['INTERESTED', 'APPLIED', 'SHORTLISTED', 'INTERVIEW_SCHEDULED', 'SELECTED', 'OFFER_ACCEPTED', 'REJECTED', 'WITHDRAWN'];

export const HRDashboard = () => {
  const navigate = useNavigate();
  const [metrics, setMetrics] = useState(null);
  const [offers, setOffers] = useState([]);
  const [loading, setLoading] = useState(true);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const [m, o] = await Promise.all([
        placementsApi.analytics().catch(() => null),
        placementsApi.listOffers().catch(() => []),
      ]);
      setMetrics(m);
      setOffers(Array.isArray(o) ? o : []);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => { load(); }, [load]);

  const openOffers = offers.filter((o) => o.status === 'OPEN');
  const upcoming = openOffers
    .filter((o) => o.drive_date)
    .sort((a, b) => new Date(a.drive_date) - new Date(b.drive_date))
    .slice(0, 5);

  const cards = [
    { label: 'Open Job Offers', value: metrics?.open_offers ?? openOffers.length },
    { label: 'Active Applicants', value: metrics?.active_applicants ?? 0 },
    { label: 'Upcoming Drives / Interviews', value: metrics?.upcoming_drives ?? metrics?.interviews_scheduled ?? 0 },
    { label: 'Placed Students', value: metrics?.placed_students ?? 0 },
  ];

  return (
    <Box>
      <PageHeader title="Human Resources" subtitle="Placements & hiring pipeline overview." />
      <Stack direction="row" spacing={1} sx={{ mb: 3 }}>
        <Button variant="contained" startIcon={<AddCircleOutline />} onClick={() => navigate('/placements')}>Post Job Offer</Button>
        <Button variant="outlined" startIcon={<Campaign />} onClick={() => navigate('/placement-alerts')}>Send Batch Alert</Button>
        <Button variant="outlined" startIcon={<WorkOutline />} onClick={() => navigate('/placements')}>Review Applicants</Button>
      </Stack>

      <MetricCards items={cards} />

      <Grid container spacing={3}>
        <Grid item xs={12} md={6}>
          <Card sx={{ p: 2 }}>
            <Typography variant="h6" sx={{ mb: 1 }}>Recent drives</Typography>
            {upcoming.length === 0 ? (
              <Typography color="text.secondary">No upcoming drives.</Typography>
            ) : upcoming.map((o) => (
              <Box key={o.id} sx={{ py: 1, borderBottom: '1px solid rgba(255,255,255,0.08)' }}>
                <Typography sx={{ fontWeight: 600 }}>{o.company_name} — {o.job_title}</Typography>
                <Typography variant="caption" color="text.secondary">
                  {o.drive_date ? `Drive ${fmtDate(o.drive_date)}` : 'No drive date'}{o.location ? ` · ${o.location}` : ''}
                </Typography>
              </Box>
            ))}
            {openOffers.length === 0 && !loading && <Typography color="text.secondary">No open offers yet.</Typography>}
          </Card>
        </Grid>
        <Grid item xs={12} md={6}>
          <Card sx={{ p: 2 }}>
            <Typography variant="h6" sx={{ mb: 1 }}>Application pipeline</Typography>
            <Stack direction="row" spacing={1} flexWrap="wrap" useFlexGap>
              {PIPELINE.map((s) => (
                <Chip key={s} label={`${s.replace(/_/g, ' ')}: ${metrics?.total_applications != null ? '' : ''}${s === 'APPLIED' ? metrics?.active_applicants ?? 0 : s === 'INTERVIEW_SCHEDULED' ? metrics?.interviews_scheduled ?? 0 : s === 'SELECTED' ? metrics?.selected ?? 0 : ''}`.trim()} size="small" />
              ))}
            </Stack>
            <Typography variant="body2" color="text.secondary" sx={{ mt: 1 }}>
              Total applications: {metrics?.total_applications ?? 0} · Interviews scheduled: {metrics?.interviews_scheduled ?? 0} · Selected: {metrics?.selected ?? 0}
            </Typography>
            <Typography variant="body2" color="text.secondary">
              Placement rate: {metrics?.placement_rate ?? 0}%
            </Typography>
          </Card>
        </Grid>
      </Grid>
    </Box>
  );
};

export default HRDashboard;

