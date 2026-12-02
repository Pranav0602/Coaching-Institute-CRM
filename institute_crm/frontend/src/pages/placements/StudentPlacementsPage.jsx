import React, { useCallback, useEffect, useState } from 'react';
import {
  Alert, Box, Button, Card, CardContent, Chip, CircularProgress, Divider, FormControl,
  Grid, InputLabel, MenuItem, Select, Stack, Switch, Tab, Tabs, TextField, Typography,
} from '@mui/material';
import { PageHeader } from '../PageLayout';
import placementsApi from '../../services/placements';

const PLACEMENT_STATUSES = ['SEEKING', 'INTERVIEWING', 'PLACED', 'NOT_INTERESTED', 'OPTED_OUT'];
const APP_STATUS_LABEL = {
  INTERESTED: 'Interested', APPLIED: 'Applied', SHORTLISTED: 'Shortlisted',
  INTERVIEW_SCHEDULED: 'Interview Scheduled', SELECTED: 'Selected', OFFER_ACCEPTED: 'Offer Accepted',
  REJECTED: 'Rejected', WITHDRAWN: 'Withdrawn',
};

const fmtDate = (v) => (v ? new Date(v).toLocaleString() : '—');

const OfferCard = ({ offer, actions }) => (
  <Card sx={{ mb: 1.5 }}>
    <CardContent>
      <Stack direction="row" spacing={1} alignItems="center" justifyContent="space-between" flexWrap="wrap" useFlexGap>
        <Box>
          <Typography sx={{ fontWeight: 700 }}>{offer.company_name} — {offer.job_title}</Typography>
          <Typography variant="caption" color="text.secondary">
            {(offer.job_type || '').replace(/_/g, ' ')} · {offer.work_mode} · {offer.location || '—'}
            {offer.application_deadline ? ` · Apply by ${fmtDate(offer.application_deadline)}` : ''}
            {offer.drive_date ? ` · Drive ${fmtDate(offer.drive_date)}` : ''}
          </Typography>
        </Box>
        <Stack direction="row" spacing={1} flexWrap="wrap" useFlexGap>{actions}</Stack>
      </Stack>
      {offer.description && <Typography variant="body2" color="text.secondary" sx={{ mt: 1 }}>{offer.description}</Typography>}
      {Array.isArray(offer.skills_required) && offer.skills_required.length > 0 && (
        <Stack direction="row" spacing={0.5} sx={{ mt: 1 }} flexWrap="wrap" useFlexGap>
          {offer.skills_required.map((s) => <Chip key={s} size="small" label={s} />)}
        </Stack>
      )}
    </CardContent>
  </Card>
);

const AppliedCard = ({ app, actions }) => (
  <Card sx={{ mb: 1.5 }}>
    <CardContent>
      <Stack direction="row" spacing={1} alignItems="center" justifyContent="space-between" flexWrap="wrap" useFlexGap>
        <Box>
          <Typography sx={{ fontWeight: 700 }}>{app.job_offer?.company_name} — {app.job_offer?.job_title}</Typography>
          <Typography variant="caption" color="text.secondary">
            Applied {fmtDate(app.applied_at)}{app.job_offer?.drive_date ? ` · Drive ${fmtDate(app.job_offer.drive_date)}` : ''}
          </Typography>
        </Box>
        <Stack direction="row" spacing={1} alignItems="center">
          <Chip size="small" label={APP_STATUS_LABEL[app.status] || app.status} color="primary" />
          {actions}
        </Stack>
      </Stack>
      {app.interview_date && <Typography variant="body2" sx={{ mt: 1 }}>Interview: {fmtDate(app.interview_date)}</Typography>}
      {app.hr_notes && <Typography variant="body2" color="text.secondary" sx={{ mt: 1 }}>HR remarks: {app.hr_notes}</Typography>}
      {app.remarks && <Typography variant="body2" color="text.secondary" sx={{ mt: 0.5 }}>Your note: {app.remarks}</Typography>}
    </CardContent>
  </Card>
);

export const StudentPlacementsPage = () => {
  const [tab, setTab] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [eligible, setEligible] = useState([]);
  const [interested, setInterested] = useState([]);
  const [applied, setApplied] = useState([]);
  const [profile, setProfile] = useState(null);
  const [saving, setSaving] = useState(false);
  const [notice, setNotice] = useState(null);

  const [form, setForm] = useState({
    resume_url: '', portfolio_url: '', linkedin_url: '', skills_summary: '',
    preferred_roles: '', preferred_locations: '', is_placement_eligible: true, placement_status: 'SEEKING',
  });

  const load = useCallback(async () => {
    setLoading(true); setError(null);
    try {
      const [e, i, a, p] = await Promise.all([
        placementsApi.eligibleOffers().catch(() => []),
        placementsApi.interestedOffers().catch(() => []),
        placementsApi.appliedOffers().catch(() => []),
        placementsApi.myProfile().catch(() => null),
      ]);
      setEligible(e || []); setInterested(i || []); setApplied(a || []);
      if (p) {
        setProfile(p);
        setForm({
          resume_url: p.resume_url || '', portfolio_url: p.portfolio_url || '', linkedin_url: p.linkedin_url || '',
          skills_summary: p.skills_summary || '',
          preferred_roles: Array.isArray(p.preferred_roles) ? p.preferred_roles.join(', ') : (p.preferred_roles || ''),
          preferred_locations: Array.isArray(p.preferred_locations) ? p.preferred_locations.join(', ') : (p.preferred_locations || ''),
          is_placement_eligible: p.is_placement_eligible !== false, placement_status: p.placement_status || 'SEEKING',
        });
      }
    } catch (err) { setError(err?.message || 'Could not load placements.'); }
    finally { setLoading(false); }
  }, []);

  useEffect(() => { load(); }, [load]);

  const markInterested = async (o) => { await placementsApi.markInterested(o.id); await load(); };
  const unmarkInterested = async (o) => { await placementsApi.unmarkInterested(o.id); await load(); };
  const apply = async (o) => { await placementsApi.apply(o.id); await load(); setTab(2); };
  const withdraw = async (o) => { const offerId = o.job_offer?.id || o.job_offer_id || o.id; await placementsApi.withdraw(offerId); await load(); };

  const saveProfile = async () => {
    setSaving(true); setNotice(null); setError(null);
    try {
      await placementsApi.updateMyProfile({
        ...form,
        preferred_roles: typeof form.preferred_roles === 'string' ? form.preferred_roles.split(',').map((s) => s.trim()).filter(Boolean) : form.preferred_roles,
        preferred_locations: typeof form.preferred_locations === 'string' ? form.preferred_locations.split(',').map((s) => s.trim()).filter(Boolean) : form.preferred_locations,
      });
      setNotice('Placement profile saved.');
      await load();
    } catch (e) { setError(e?.message || 'Could not save profile.'); }
    finally { setSaving(false); }
  };

  return (
    <Box>
      <PageHeader title="Placements" subtitle="Track job offers, apply, and manage your placement profile." />
      {notice && <Alert severity="success" sx={{ mb: 2 }}>{notice}</Alert>}
      {error && <Alert severity="error" sx={{ mb: 2 }}>{error}</Alert>}

      <Stack direction="row" spacing={1} sx={{ mb: 2 }}>
        <Chip label={`${eligible.length} eligible`} />
        <Chip label={`${interested.length} interested`} />
        <Chip label={`${applied.length} applied`} />
      </Stack>

      <Tabs value={tab} onChange={(_, v) => setTab(v)} sx={{ mb: 2 }}>
        <Tab label="Eligible Offers" />
        <Tab label="Interested" />
        <Tab label="Applied & Status" />
        <Tab label="My Placement Profile" />
      </Tabs>

      {loading ? <CircularProgress /> : (
        <>
          {tab === 0 && (eligible.length === 0 ? <Typography color="text.secondary">No eligible offers right now.</Typography>
            : eligible.map((o) => (
              <OfferCard key={o.id} offer={o} actions={<>
                <Button size="small" variant="outlined" onClick={() => markInterested(o)}>Mark Interested</Button>
                <Button size="small" variant="contained" onClick={() => apply(o)}>Apply</Button>
                {o.external_apply_url && <Button size="small" href={o.external_apply_url} target="_blank" rel="noreferrer">External Apply</Button>}
              </>} />
            )))}

          {tab === 1 && (interested.length === 0 ? <Typography color="text.secondary">No saved offers.</Typography>
            : interested.map((o) => (
              <OfferCard key={o.id} offer={o} actions={<>
                <Button size="small" variant="contained" onClick={() => apply(o)}>Apply</Button>
                <Button size="small" variant="outlined" onClick={() => unmarkInterested(o)}>Remove</Button>
              </>} />
            )))}

          {tab === 2 && (applied.length === 0 ? <Typography color="text.secondary">You haven't applied yet.</Typography>
            : applied.map((a) => <AppliedCard key={a.id} app={a} actions={a.status !== 'WITHDRAWN' ? <Button size="small" color="warning" onClick={() => withdraw({ job_offer: a.job_offer, id: a.job_offer?.id })}>Withdraw</Button> : null} />))}

          {tab === 3 && (
            <Card sx={{ p: 2 }}>
              <Grid container spacing={2}>
                <Grid item xs={12}><TextField fullWidth label="Resume URL" value={form.resume_url} onChange={(e) => setForm({ ...form, resume_url: e.target.value })} /></Grid>
                <Grid item xs={12} sm={6}><TextField fullWidth label="Portfolio URL" value={form.portfolio_url} onChange={(e) => setForm({ ...form, portfolio_url: e.target.value })} /></Grid>
                <Grid item xs={12} sm={6}><TextField fullWidth label="LinkedIn URL" value={form.linkedin_url} onChange={(e) => setForm({ ...form, linkedin_url: e.target.value })} /></Grid>
                <Grid item xs={12}><TextField fullWidth multiline minRows={2} label="Skills summary" value={form.skills_summary} onChange={(e) => setForm({ ...form, skills_summary: e.target.value })} /></Grid>
                <Grid item xs={12} sm={6}><TextField fullWidth label="Preferred roles (comma separated)" value={form.preferred_roles} onChange={(e) => setForm({ ...form, preferred_roles: e.target.value })} /></Grid>
                <Grid item xs={12} sm={6}><TextField fullWidth label="Preferred locations (comma separated)" value={form.preferred_locations} onChange={(e) => setForm({ ...form, preferred_locations: e.target.value })} /></Grid>
                <Grid item xs={12} sm={6}>
                  <FormControl fullWidth><InputLabel>Placement status</InputLabel>
                    <Select label="Placement status" value={form.placement_status} onChange={(e) => setForm({ ...form, placement_status: e.target.value })}
                      disabled={form.placement_status === 'PLACED'}>
                      {PLACEMENT_STATUSES.filter((s) => s !== 'PLACED').map((s) => <MenuItem key={s} value={s}>{s.replace(/_/g, ' ')}</MenuItem>)}
                      {form.placement_status === 'PLACED' && <MenuItem value="PLACED">PLACED</MenuItem>}
                    </Select></FormControl>
                </Grid>
                <Grid item xs={12} sm={6}>
                  <Stack direction="row" alignItems="center" spacing={1} sx={{ pt: 1 }}>
                    <Switch checked={!!form.is_placement_eligible} onChange={(e) => setForm({ ...form, is_placement_eligible: e.target.checked })} />
                    <Typography>Opt in to placements</Typography>
                  </Stack>
                </Grid>
              </Grid>
              <Divider sx={{ my: 2 }} />
              <Button variant="contained" onClick={saveProfile} disabled={saving}>{saving ? 'Saving…' : 'Save placement profile'}</Button>
              {profile?.placed_company && (
                <Typography variant="body2" sx={{ mt: 1 }}>Placed at {profile.placed_company}{profile.placed_role ? ` as ${profile.placed_role}` : ''}</Typography>
              )}
            </Card>
          )}
        </>
      )}
    </Box>
  );
};

export default StudentPlacementsPage;
