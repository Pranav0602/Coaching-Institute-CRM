import React, { useEffect, useState } from 'react';
import {
  Alert, Box, Button, Chip, CircularProgress, Dialog, DialogActions,
  DialogContent, DialogTitle, Divider, Drawer, Grid, IconButton, MenuItem, Stack,
  Tab, Tabs, TextField, Typography,
} from '@mui/material';
import Edit from '@mui/icons-material/Edit';
import Print from '@mui/icons-material/Print';
import Save from '@mui/icons-material/Save';
import Close from '@mui/icons-material/Close';
import GroupAdd from '@mui/icons-material/GroupAdd';
import api from '../../services/api';
import { useAuth, ROLES } from '../../context/AuthContext';
import { InstallmentScheduleSection } from './InstallmentScheduleSection';
import { EnrolmentEditDialog } from './EnrolmentEditDialog';

const money = (value) => {
  if (value === null || value === undefined || value === '') return '—';
  const num = Number(value);
  if (Number.isNaN(num)) return value;
  return `₹${num.toLocaleString('en-IN')}`;
};

const formatDate = (value) => {
  if (!value) return '—';
  try {
    return new Date(value).toLocaleDateString(undefined, { dateStyle: 'medium' });
  } catch {
    return value;
  }
};

const InfoRow = ({ label, value }) => (
  <Grid item xs={12} sm={6}>
    <Typography variant="caption" color="text.secondary" sx={{ fontWeight: 700, textTransform: 'uppercase', letterSpacing: 0.4 }}>
      {label}
    </Typography>
    <Typography variant="body2" sx={{ fontWeight: 500 }}>{value === null || value === undefined || value === '' ? '—' : value}</Typography>
  </Grid>
);

const SectionTitle = ({ children }) => (
  <Typography variant="subtitle2" sx={{ fontWeight: 800, mt: 2, mb: 1 }}>{children}</Typography>
);

const errMsg = (err, fallback) => {
  const data = err?.response?.data ?? err ?? {};
  return data?.message || data?.detail || err?.message || fallback;
};

const GENDERS = ['MALE', 'FEMALE', 'OTHER'];
const EDIT_ROLES = [ROLES.RECEPTIONIST, ROLES.ADMISSION_COUNSELOR, ROLES.BRANCH_ADMIN, ROLES.SUPER_ADMIN];
// Roles that may edit placement readiness/status + placed details.
const PLACEMENT_EDIT_ROLES = [ROLES.HR, ROLES.BRANCH_ADMIN, ROLES.SUPER_ADMIN];
const PLACEMENT_STATUSES = ['SEEKING', 'INTERVIEWING', 'PLACED', 'NOT_INTERESTED', 'OPTED_OUT'];

// Fields edited in "Edit Student Profile". System-managed fields (id, reg_no,
// created_at, audit, admission_status, is_deleted...) are intentionally omitted.
const emptyProfileForm = {
  dob: '', gender: 'MALE', blood_group: '', address: '', emergency_contact: '',
  secondary_phone: '', course: '', academic_branch: '', college_name: '',
  source_course_label: '', source_softwares: '', documents_url: '', guardian_name: '', guardian_phone: '',
  guardian_relationship: '', agreed_fee: 0, fee_notes: '',
};

export const StudentProfileDialog = ({ open, row, onClose, onUpdated, batches: batchesProp }) => {
  const { user: currentUser } = useAuth();
  const canEdit = EDIT_ROLES.includes(currentUser?.role_code);
  const canEditPlacement = PLACEMENT_EDIT_ROLES.includes(currentUser?.role_code)
    || currentUser?.id === row?.user?.id;
  // Installment-schedule editing: every internal-staff role with student access;
  // students/parents read-only. API re-enforces. (Separate from profile editing.)
  const scheduleRole = currentUser?.role_code;
  const canEditSchedule = !!scheduleRole && ![ROLES.STUDENT, ROLES.PARENT].includes(scheduleRole);

  const [attendance, setAttendance] = useState(null);
  const [loadingAttendance, setLoadingAttendance] = useState(false);
  const [tab, setTab] = useState('overview');
  const [editing, setEditing] = useState(false);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState(null);
  const [notice, setNotice] = useState(null);
  const [contact, setContact] = useState({ first_name: '', last_name: '', email: '', phone: '' });
  const [profileForm, setProfileForm] = useState(emptyProfileForm);
  const [courses, setCourses] = useState([]);

  // Batch assignment
  const [assignOpen, setAssignOpen] = useState(false);
  const [assignBatchId, setAssignBatchId] = useState('');
  const [assignSaving, setAssignSaving] = useState(false);
  const [batches, setBatches] = useState(batchesProp || []);
  const [assignError, setAssignError] = useState(null);

  // Enrolment editing (profile-editing staff); updated profile returned by server
  const [enrolEdit, setEnrolEdit] = useState(null);

  // Placement section
  const [placementEditing, setPlacementEditing] = useState(false);
  const [placementSaving, setPlacementSaving] = useState(false);
  const [placementForm, setPlacementForm] = useState(null);
  const [placementNotice, setPlacementNotice] = useState(null);

  const user = row?.user || {};
  const profile = row?.profile || {};
  const profileKey = profile?.id || profile?.reg_no;

  useEffect(() => {
    if (!open || !user?.id) return undefined;
    setTab('overview');
    setEditing(false);
    setError(null);
    setNotice(null);
    setContact({
      first_name: user.first_name || '',
      last_name: user.last_name || '',
      email: user.email || '',
      phone: user.phone || '',
    });
    let cancelled = false;
    setLoadingAttendance(true);
    api.get('/academics/attendances/summary/', { params: { student_id: user.id } })
      .then((res) => { if (!cancelled) setAttendance(res?.data ?? res ?? null); })
      .catch(() => { if (!cancelled) setAttendance(null); })
      .finally(() => { if (!cancelled) setLoadingAttendance(false); });
    return () => { cancelled = true; };
  }, [open, user?.id]);

  useEffect(() => {
    if (!open) return;
    setProfileForm({
      dob: profile.dob || '',
      gender: profile.gender || 'MALE',
      blood_group: profile.blood_group || '',
      address: profile.address || '',
      emergency_contact: profile.emergency_contact || '',
      secondary_phone: profile.secondary_phone || '',
      course: profile.course || '',
      academic_branch: profile.academic_branch || '',
      college_name: profile.college_name || '',
      source_course_label: profile.source_course_label || '',
      source_softwares: profile.source_softwares || '',
      documents_url: Array.isArray(profile.documents_url) ? profile.documents_url.join('\n') : (profile.documents_url || ''),
      guardian_name: profile.guardian_name || '',
      guardian_phone: profile.guardian_phone || profile.guardian?.phone || '',
      guardian_relationship: profile.guardian_relationship || profile.guardian?.relationship || '',
      agreed_fee: profile.agreed_fee ?? 0,
      fee_notes: profile.fee_notes || '',
    });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open, profileKey]);

  useEffect(() => {
    if (!open) return;
    api.get('/academics/courses/').then((res) => setCourses(res?.data ?? res ?? [])).catch(() => setCourses([]));
    api.get('/academics/batches/').then((res) => setBatches((res?.data ?? res ?? []))).catch(() => setBatches(batchesProp || []));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open]);

  const updateProfileField = (field) => (e) => setProfileForm((c) => ({ ...c, [field]: e.target.value }));

  const handleSave = async () => {
    setSaving(true);
    setError(null);
    setNotice(null);
    try {
      // Contact (account-level) — authorized staff; reception may correct contact.
      if (user?.id) {
        await api.patch(`/accounts/users/${user.id}/`, {
          first_name: contact.first_name,
          last_name: contact.last_name,
          email: contact.email,
          phone: contact.phone,
        });
      }
      if (profileKey) {
        const profilePayload = { ...profileForm };
        // documents_url -> list; empty strings -> null
        profilePayload.documents_url = profilePayload.documents_url
          ? profilePayload.documents_url.split('\n').map((s) => s.trim()).filter(Boolean)
          : [];
        ['dob', 'blood_group', 'address', 'emergency_contact', 'secondary_phone', 'course', 'academic_branch',
          'source_course_label', 'source_softwares', 'guardian_name', 'guardian_phone', 'guardian_relationship', 'fee_notes']
          .forEach((k) => { if (profilePayload[k] === '') profilePayload[k] = null; });
        // college_name is optional text; blank round-trips cleanly (no null conversion needed)
        if (profilePayload.college_name === null) profilePayload.college_name = '';
        ['agreed_fee'].forEach((k) => {
          profilePayload[k] = Number(profilePayload[k] || 0);
        });
        const profileRes = await api.patch(`/profiles/students/${encodeURIComponent(profileKey)}/`, profilePayload);
        const savedProfile = profileRes?.data ?? profileRes;
        if (savedProfile?.agreed_fee !== undefined) {
          setProfileForm((current) => ({ ...current, agreed_fee: savedProfile.agreed_fee }));
        }
      }
      setEditing(false);
      setNotice('Student profile saved.');
      await onUpdated?.();
    } catch (err) {
      setError(errMsg(err, 'Could not save student profile.'));
    } finally {
      setSaving(false);
    }
  };

  // Valid batches for this student: active batch in student's branch + matching course.
  const studentBranchId = user?.branch || profile?.branch_branch || row?.branch_id || '';
  const studentCourseId = profile?.course || '';
  const validBatches = (batches || []).filter((b) => {
    if (b.is_deleted) return false;
    if (profile?.batch && b.id === profile.batch) return false; // exclude current
    const branchOk = !studentBranchId || b.branch === studentBranchId;
    const courseOk = !studentCourseId || b.course === studentCourseId;
    return branchOk && courseOk;
  });

  const handleAssignBatch = async () => {
    if (!assignBatchId) { setAssignError('Select a batch.'); return; }
    setAssignSaving(true);
    setAssignError(null);
    try {
      await api.post(`/profiles/students/${encodeURIComponent(profileKey)}/assign-batch/`, { batch: assignBatchId });
      setAssignOpen(false);
      setAssignBatchId('');
      onUpdated?.();
    } catch (err) {
      setAssignError(errMsg(err, 'Could not assign batch.'));
    } finally {
      setAssignSaving(false);
    }
  };

  const handlePrint = async () => {
    let card = null;
    if (profile?.id) {
      try {
        const res = await api.get(`/profiles/students/${encodeURIComponent(profile.id)}/id-card/`);
        card = res?.data ?? res;
      } catch {
        card = null;
      }
    }
    const data = card || {
      full_name: row?.full_name, reg_no: profile?.reg_no, course_title: profile?.course_title,
      batch_name: profile?.batch_name, branch_name: profile?.branch_name, phone: user?.phone,
    };
    const win = window.open('', '_blank', 'width=420,height=640');
    if (!win) { setError('Allow pop-ups to print the student ID card.'); return; }
    win.document.write(`
      <html><head><title>Student ID Card</title>
      <style>
        body{font-family:Arial,Helvetica,sans-serif;margin:0;padding:24px;background:#fff;}
        .card{width:320px;margin:0 auto;border:3px solid #6366F1;border-radius:16px;padding:22px;text-align:center;}
        .avatar{width:64px;height:64px;border-radius:50%;background:#6366F1;color:#fff;display:flex;align-items:center;justify-content:center;font-size:26px;font-weight:800;margin:0 auto 10px;}
        h2{margin:6px 0;} .muted{color:#64748b;font-size:12px;} .chip{display:inline-block;background:#EEF2FF;color:#4338CA;border-radius:999px;padding:4px 12px;font-size:12px;margin:8px 0;}
        .row{font-size:13px;margin:4px 0;} .sig{margin-top:18px;color:#94a3b8;font-size:11px;border-top:1px dashed #cbd5e1;padding-top:8px;}
      </style></head><body>
        <div class="card">
          <div class="avatar">${(data.full_name || 'S').charAt(0)}</div>
          <h2>${data.full_name || 'Student'}</h2>
          <div class="muted">${data.reg_no || '—'}</div>
          <div class="chip">${data.course_title || 'Course'}</div>
          <div class="row">Batch: ${data.batch_name || '—'}</div>
          <div class="row">Branch: ${data.branch_name || '—'}</div>
          <div class="row">Phone: ${data.phone || '—'}</div>
          <div class="sig">Authorized Signature</div>
        </div>
        <script>window.onload = function(){ window.print(); };</script>
      </body></html>`);
    win.document.close();
  };

  const placement = profile?.placement_summary || {};
  const placementStatusLabel = (s) => (s || 'SEEKING').replace(/_/g, ' ');

  const startPlacementEdit = () => {
    setPlacementForm({
      placement_status: placement.placement_status || 'SEEKING',
      is_placement_eligible: placement.is_placement_eligible !== false,
      resume_url: placement.resume_url || '',
      portfolio_url: placement.portfolio_url || '',
      linkedin_url: placement.linkedin_url || '',
      skills_summary: placement.skills_summary || '',
      preferred_roles: Array.isArray(placement.preferred_roles) ? placement.preferred_roles.join(', ') : '',
      preferred_locations: Array.isArray(placement.preferred_locations) ? placement.preferred_locations.join(', ') : '',
      placed_company: placement.placed_company || '',
      placed_role: placement.placed_role || '',
      placed_package: placement.placed_package ?? '',
    });
    setPlacementNotice(null);
    setPlacementEditing(true);
  };

  const handleSavePlacement = async () => {
    if (!profileKey) return;
    setPlacementSaving(true);
    setPlacementNotice(null);
    try {
      const payload = {
        ...placementForm,
        preferred_roles: (placementForm.preferred_roles || '').split(',').map((s) => s.trim()).filter(Boolean),
        preferred_locations: (placementForm.preferred_locations || '').split(',').map((s) => s.trim()).filter(Boolean),
        placed_package: placementForm.placed_package === '' || placementForm.placed_package == null ? null : Number(placementForm.placed_package),
      };
      const regNo = profile?.reg_no || profileKey;
      if (canEditPlacement && currentUser?.role_code !== ROLES.STUDENT) {
        await api.patch(`/placements/students/${encodeURIComponent(regNo)}/placement-status/`, payload);
      } else {
        await api.patch('/placements/my-profile/', payload);
      }
      setPlacementEditing(false);
      setPlacementNotice('Placement details saved.');
      onUpdated?.();
    } catch (err) {
      setPlacementNotice(errMsg(err, 'Could not save placement details.'));
    } finally {
      setPlacementSaving(false);
    }
  };

  const fee = profile?.fee_summary || {};
  const guardianName = profile?.guardian_name || profile?.guardian?.name;
  const guardianPhone = profile?.guardian_phone || profile?.guardian?.phone || profile?.emergency_contact;
  const guardianRelation = profile?.guardian_relationship || profile?.guardian?.relationship;

  return (
    <Drawer
      anchor="right"
      open={open}
      onClose={onClose}
      PaperProps={{ sx: { width: { xs: '100%', sm: 720 }, maxWidth: '100vw', display: 'flex', flexDirection: 'column' } }}
    >
      <Box sx={{ fontWeight: 800, display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 1, p: 2, pb: 1, borderBottom: '1px solid', borderColor: 'divider' }}>
        <Box>
          {row?.full_name || 'Student Profile'}
          <Chip size="small" label={user?.is_active === false ? 'Inactive' : 'Active'} color={user?.is_active === false ? 'default' : 'success'} sx={{ ml: 1.5 }} />
        </Box>
        <Stack direction="row" spacing={1} alignItems="center">
          <Button size="small" startIcon={<Print />} onClick={handlePrint}>ID Card</Button>
          {canEdit && (editing ? (
            <Button size="small" startIcon={<Close />} onClick={() => { setEditing(false); setError(null); }} disabled={saving}>Cancel</Button>
          ) : (
            <Button size="small" startIcon={<Edit />} onClick={() => { setEditing(true); setNotice(null); }}>Edit Student Profile</Button>
          ))}
          <IconButton size="small" aria-label="Close profile" onClick={onClose}><Close fontSize="small" /></IconButton>
        </Stack>
      </Box>
      {!editing && (
        <Tabs value={tab} onChange={(_, value) => setTab(value)} variant="scrollable" scrollButtons="auto" aria-label="Student profile sections" sx={{ px: 1, borderBottom: '1px solid', borderColor: 'divider' }}>
          <Tab value="overview" label="Overview" />
          <Tab value="academics" label="Academics & Attendance" />
          <Tab value="fees" label="Fee Plan" />
          <Tab value="placement" label="Placement" />
        </Tabs>
      )}
      <Box sx={{ flexGrow: 1, overflowY: 'auto', p: 3 }}>
        {error && <Alert severity="error" sx={{ mb: 2 }}>{error}</Alert>}
        {notice && <Alert severity="success" sx={{ mb: 2 }}>{notice}</Alert>}

        {editing ? (
          <Box component="form" onSubmit={(e) => { e.preventDefault(); handleSave(); }}>
            <SectionTitle>Contact</SectionTitle>
            <Grid container spacing={2}>
              <Grid item xs={12} sm={6}><TextField label="First Name" fullWidth value={contact.first_name} onChange={(e) => setContact({ ...contact, first_name: e.target.value })} /></Grid>
              <Grid item xs={12} sm={6}><TextField label="Last Name" fullWidth value={contact.last_name} onChange={(e) => setContact({ ...contact, last_name: e.target.value })} /></Grid>
              <Grid item xs={12} sm={6}><TextField label="Email" type="email" fullWidth value={contact.email} onChange={(e) => setContact({ ...contact, email: e.target.value })} /></Grid>
              <Grid item xs={12} sm={6}><TextField label="Phone" fullWidth value={contact.phone} onChange={(e) => setContact({ ...contact, phone: e.target.value })} /></Grid>
            </Grid>

            <SectionTitle>Personal</SectionTitle>
            <Grid container spacing={2}>
              <Grid item xs={12} sm={6}><TextField label="Date of Birth" type="date" fullWidth value={profileForm.dob || ''} onChange={updateProfileField('dob')} InputLabelProps={{ shrink: true }} /></Grid>
              <Grid item xs={12} sm={6}><TextField select label="Gender" fullWidth value={profileForm.gender || 'MALE'} onChange={updateProfileField('gender')}>{GENDERS.map((g) => <MenuItem key={g} value={g}>{g}</MenuItem>)}</TextField></Grid>
              <Grid item xs={12} sm={6}><TextField label="Blood Group" fullWidth value={profileForm.blood_group || ''} onChange={updateProfileField('blood_group')} /></Grid>
              <Grid item xs={12} sm={6}><TextField label="Secondary Phone" fullWidth value={profileForm.secondary_phone || ''} onChange={updateProfileField('secondary_phone')} /></Grid>
              <Grid item xs={12}><TextField label="Address" fullWidth multiline minRows={2} value={profileForm.address || ''} onChange={updateProfileField('address')} /></Grid>
              <Grid item xs={12} sm={6}><TextField label="Emergency Contact" fullWidth value={profileForm.emergency_contact || ''} onChange={updateProfileField('emergency_contact')} /></Grid>
            </Grid>

            <SectionTitle>Guardian / parent</SectionTitle>
            <Grid container spacing={2}>
              <Grid item xs={12} sm={4}><TextField label="Guardian Name" fullWidth value={profileForm.guardian_name || ''} onChange={updateProfileField('guardian_name')} /></Grid>
              <Grid item xs={12} sm={4}><TextField label="Guardian Phone" fullWidth value={profileForm.guardian_phone || ''} onChange={updateProfileField('guardian_phone')} /></Grid>
              <Grid item xs={12} sm={4}><TextField label="Relationship" fullWidth value={profileForm.guardian_relationship || ''} onChange={updateProfileField('guardian_relationship')} /></Grid>
            </Grid>

            <SectionTitle>Academic</SectionTitle>
            <Grid container spacing={2}>
              <Grid item xs={12} sm={6}>
                <TextField select label="Course" fullWidth value={profileForm.course || ''} onChange={updateProfileField('course')}>
                  <MenuItem value="">— None —</MenuItem>
                  {courses.map((c) => <MenuItem key={c.id} value={c.id}>{c.title}</MenuItem>)}
                </TextField>
              </Grid>
              <Grid item xs={12} sm={6}><TextField label="Academic Branch" fullWidth value={profileForm.academic_branch || ''} onChange={updateProfileField('academic_branch')} /></Grid>
              <Grid item xs={12} sm={6}><TextField label="College Name" fullWidth value={profileForm.college_name || ''} onChange={updateProfileField('college_name')} /></Grid>
              <Grid item xs={12} sm={6}><TextField label="Source Course Label" fullWidth value={profileForm.source_course_label || ''} onChange={updateProfileField('source_course_label')} /></Grid>
              <Grid item xs={12} sm={6}><TextField label="Source Softwares" fullWidth value={profileForm.source_softwares || ''} onChange={updateProfileField('source_softwares')} /></Grid>
              <Grid item xs={12}>
                <TextField label="Documents (one URL per line)" fullWidth multiline minRows={2} value={profileForm.documents_url || ''} onChange={updateProfileField('documents_url')} />
              </Grid>
            </Grid>

            <SectionTitle>Fee terms (INR)</SectionTitle>
            <Grid container spacing={2}>
              <Grid item xs={6} sm={3}><TextField label="Agreed Fee" type="number" fullWidth value={profileForm.agreed_fee} onChange={updateProfileField('agreed_fee')} /></Grid>
              <Grid item xs={12}><TextField label="Fee Notes" fullWidth multiline minRows={2} value={profileForm.fee_notes || ''} onChange={updateProfileField('fee_notes')} /></Grid>
            </Grid>

            <Divider sx={{ my: 2 }} />
            <Typography variant="caption" color="text.secondary">
              REG NO, IDs, created/updated timestamps, admission status and audit fields are system-managed and not editable.
            </Typography>
          </Box>
        ) : (
          <>
            {tab === 'overview' && (<>
            <SectionTitle>Personal information</SectionTitle>
            <Grid container spacing={1.5}>
              <InfoRow label="Full Name" value={row?.full_name} />
              <InfoRow label="REG NO" value={profile?.reg_no} />
              <InfoRow label="Email" value={user?.email} />
              <InfoRow label="MOB.NO" value={user?.phone} />
              <InfoRow label="Alternate Mobile" value={profile?.secondary_phone} />
              <InfoRow label="Date of Birth" value={formatDate(profile?.dob)} />
              <InfoRow label="Gender" value={profile?.gender} />
              <InfoRow label="Blood Group" value={profile?.blood_group} />
              <InfoRow label="Address" value={profile?.address} />
              <InfoRow label="Emergency Contact" value={profile?.emergency_contact} />
            </Grid>

            <SectionTitle>Guardian / parent contact</SectionTitle>
            <Grid container spacing={1.5}>
              <InfoRow label="Guardian Name" value={guardianName} />
              <InfoRow label="Guardian Contact" value={guardianPhone} />
              <InfoRow label="Relationship" value={guardianRelation} />
            </Grid>

            </>)}
            {tab === 'academics' && (<>
            <SectionTitle>Academic enrollment</SectionTitle>
            <Grid container spacing={1.5}>
              <InfoRow label="Course" value={profile?.course_title} />
              <InfoRow label="Batch" value={profile?.batch_name || 'Not assigned'} />
              <InfoRow label="Branch" value={row?.branch_name || profile?.branch_name} />
              <InfoRow label="Softwares" value={(profile?.softwares || []).join(', ')} />
              <InfoRow label="Academic Branch" value={profile?.academic_branch} />
              <InfoRow label="College Name" value={profile?.college_name} />
              <InfoRow label="Admission Date" value={formatDate(user?.date_joined || profile?.created_at)} />
              <InfoRow label="Account Status" value={user?.is_active === false ? 'Inactive' : 'Active'} />
              <InfoRow label="Admission Status" value={profile?.admission_status} />
              <InfoRow label="Attendance" value={loadingAttendance ? 'Loading…' : (attendance?.percentage !== null && attendance?.percentage !== undefined ? `${attendance.percentage}% (${attendance.present || 0}/${attendance.total_sessions || 0} present)` : 'No attendance recorded')} />
            </Grid>

            {/* Batch groupings */}
            <SectionTitle>Batches</SectionTitle>
            <Grid container spacing={1.5}>
              <Grid item xs={12} sm={6}>
                <Typography variant="caption" color="text.secondary" sx={{ fontWeight: 700, textTransform: 'uppercase' }}>Ongoing Batch</Typography>
                <Typography variant="body2" sx={{ fontWeight: 500 }}>{profile?.ongoing_batch ? `${profile.ongoing_batch.name} (${profile.ongoing_batch.code})` : 'No ongoing batch'}</Typography>
                {profile?.ongoing_batch && (
                  <Typography variant="caption" color="text.secondary">
                    {profile.ongoing_batch.course_title || '—'}{profile.ongoing_batch.start_date ? ` · ${formatDate(profile.ongoing_batch.start_date)}–${formatDate(profile.ongoing_batch.end_date)}` : ''}
                  </Typography>
                )}
                {canEdit && profile?.ongoing_batch && (
                  <Button size="small" startIcon={<Edit />} sx={{ mt: 0.5, px: 0 }} onClick={() => setEnrolEdit(profile.ongoing_batch)}>Edit enrolment</Button>
                )}
              </Grid>
              <Grid item xs={12} sm={6}>
                <Typography variant="caption" color="text.secondary" sx={{ fontWeight: 700, textTransform: 'uppercase' }}>Pending Batches</Typography>
                {(profile?.pending_batches || []).length === 0
                  ? <Typography variant="body2" color="text.secondary">No pending batches</Typography>
                  : (profile.pending_batches).map((b) => (
                    <Box key={b.enrolment_id || b.id} sx={{ display: 'flex', alignItems: 'center', gap: 0.5 }}>
                      <Typography variant="body2">{b.name} ({b.code}){b.course_title ? ` · ${b.course_title}` : ''}{b.start_date ? ` · ${formatDate(b.start_date)}` : ''}</Typography>
                      {canEdit && <Button size="small" startIcon={<Edit />} sx={{ px: 0 }} onClick={() => setEnrolEdit(b)}>Edit</Button>}
                    </Box>
                  ))}
              </Grid>
              <Grid item xs={12}>
                <Typography variant="caption" color="text.secondary" sx={{ fontWeight: 700, textTransform: 'uppercase' }}>Completed Batches</Typography>
                {(profile?.completed_batches || []).length === 0
                  ? <Typography variant="body2" color="text.secondary">No completed batches</Typography>
                  : (profile.completed_batches).map((b) => (
                    <Box key={b.enrolment_id || b.id} sx={{ display: 'flex', alignItems: 'center', gap: 0.5 }}>
                      <Typography variant="body2">{b.name} ({b.code}){b.course_title ? ` · ${b.course_title}` : ''}{b.end_date ? ` · ended ${formatDate(b.end_date)}` : ''}</Typography>
                      {canEdit && <Button size="small" startIcon={<Edit />} sx={{ px: 0 }} onClick={() => setEnrolEdit(b)}>Edit</Button>}
                    </Box>
                  ))}
              </Grid>
            </Grid>

            {/* Assign / change batch */}
            {canEdit && (
              <Box sx={{ mt: 2 }}>
                <Button size="small" variant="outlined" startIcon={<GroupAdd />} onClick={() => { setAssignOpen(true); setAssignError(null); setAssignBatchId(profile?.batch || ''); }}>
                  {profile?.batch_name ? 'Change batch' : 'Assign batch'}
                </Button>
                {!profile?.batch_name && <Typography variant="caption" color="text.secondary" sx={{ ml: 1 }}>This student has no batch assigned.</Typography>}
              </Box>
            )}

            </>)}
            {tab === 'placement' && (<>
            {/* Placement section */}
            <SectionTitle>Placement</SectionTitle>
            {placementNotice && <Alert severity="info" sx={{ mb: 1 }}>{placementNotice}</Alert>}
            {!placementEditing ? (
              <>
                <Grid container spacing={1.5}>
                  <Grid item xs={12} sm={6}>
                    <Typography variant="caption" color="text.secondary" sx={{ fontWeight: 700, textTransform: 'uppercase' }}>Placement status</Typography>
                    <Box sx={{ mt: 0.5 }}><Chip size="small" label={placementStatusLabel(placement.placement_status)} color={placement.placement_status === 'PLACED' ? 'success' : 'default'} /></Box>
                  </Grid>
                  <Grid item xs={12} sm={6}>
                    <Typography variant="caption" color="text.secondary" sx={{ fontWeight: 700, textTransform: 'uppercase' }}>Placement eligible</Typography>
                    <Typography variant="body2">{placement.is_placement_eligible === false ? 'No' : 'Yes'}</Typography>
                  </Grid>
                  <InfoRow label="Resume" value={placement.resume_url ? <a href={placement.resume_url} target="_blank" rel="noreferrer">Resume</a> : '—'} />
                  <InfoRow label="Portfolio" value={placement.portfolio_url ? <a href={placement.portfolio_url} target="_blank" rel="noreferrer">Portfolio</a> : '—'} />
                  <InfoRow label="LinkedIn" value={placement.linkedin_url ? <a href={placement.linkedin_url} target="_blank" rel="noreferrer">LinkedIn</a> : '—'} />
                  <InfoRow label="Skills" value={placement.skills_summary || (placement.preferred_roles || []).join(', ') || '—'} />
                  <InfoRow label="Preferred roles" value={(placement.preferred_roles || []).join(', ') || '—'} />
                  <InfoRow label="Preferred locations" value={(placement.preferred_locations || []).join(', ') || '—'} />
                  {placement.placement_status === 'PLACED' && (
                    <>
                      <InfoRow label="Placed company" value={placement.placed_company || '—'} />
                      <InfoRow label="Placed role" value={placement.placed_role || '—'} />
                      <InfoRow label="Placed package" value={placement.placed_package ? money(placement.placed_package) : '—'} />
                    </>
                  )}
                </Grid>
                <Grid container spacing={1.5} sx={{ mt: 1 }}>
                  <Grid item xs={4} sm={4}>
                    <Typography variant="caption" color="text.secondary" sx={{ fontWeight: 700, textTransform: 'uppercase', display: 'block' }}>Eligible offers</Typography>
                    <Typography variant="h6">{placement.eligible_offers_count ?? 0}</Typography>
                    <Typography variant="caption" color="text.secondary">
                      {(placement.eligible_offers || []).slice(0, 3).map((o) => `${o.company_name} – ${o.job_title}`).join('; ')}
                    </Typography>
                  </Grid>
                  <Grid item xs={4} sm={4}>
                    <Typography variant="caption" color="text.secondary" sx={{ fontWeight: 700, textTransform: 'uppercase', display: 'block' }}>Interested offers</Typography>
                    <Typography variant="h6">{placement.interested_offers_count ?? 0}</Typography>
                    <Typography variant="caption" color="text.secondary">
                      {(placement.interested_offers || []).slice(0, 3).map((o) => `${o.company_name} – ${o.job_title}`).join('; ')}
                    </Typography>
                  </Grid>
                  <Grid item xs={4} sm={4}>
                    <Typography variant="caption" color="text.secondary" sx={{ fontWeight: 700, textTransform: 'uppercase', display: 'block' }}>Applied offers</Typography>
                    <Typography variant="h6">{placement.applied_offers_count ?? 0}</Typography>
                    <Typography variant="caption" color="text.secondary">
                      {(placement.applied_offers || []).slice(0, 3).map((a) => `${a.job_offer?.company_name || ''} (${a.status})`).join('; ')}
                    </Typography>
                  </Grid>
                </Grid>
                {canEditPlacement && (
                  <Button size="small" startIcon={<Edit />} sx={{ mt: 1 }} onClick={startPlacementEdit}>Edit placement</Button>
                )}
              </>
            ) : (
              <Grid container spacing={2}>
                <Grid item xs={12} sm={6}>
                  <TextField select fullWidth label="Placement status" value={placementForm.placement_status} onChange={(e) => setPlacementForm({ ...placementForm, placement_status: e.target.value })}>
                    {PLACEMENT_STATUSES.map((s) => <MenuItem key={s} value={s}>{s.replace(/_/g, ' ')}</MenuItem>)}
                  </TextField>
                </Grid>
                <Grid item xs={12} sm={6}>
                  <TextField select fullWidth label="Placement eligible" value={placementForm.is_placement_eligible ? 'yes' : 'no'} onChange={(e) => setPlacementForm({ ...placementForm, is_placement_eligible: e.target.value === 'yes' })}>
                    <MenuItem value="yes">Yes</MenuItem><MenuItem value="no">No</MenuItem>
                  </TextField>
                </Grid>
                <Grid item xs={12} sm={6}><TextField fullWidth label="Resume URL" value={placementForm.resume_url} onChange={(e) => setPlacementForm({ ...placementForm, resume_url: e.target.value })} /></Grid>
                <Grid item xs={12} sm={6}><TextField fullWidth label="Portfolio URL" value={placementForm.portfolio_url} onChange={(e) => setPlacementForm({ ...placementForm, portfolio_url: e.target.value })} /></Grid>
                <Grid item xs={12} sm={6}><TextField fullWidth label="LinkedIn URL" value={placementForm.linkedin_url} onChange={(e) => setPlacementForm({ ...placementForm, linkedin_url: e.target.value })} /></Grid>
                <Grid item xs={12}><TextField fullWidth multiline minRows={2} label="Skills summary" value={placementForm.skills_summary} onChange={(e) => setPlacementForm({ ...placementForm, skills_summary: e.target.value })} /></Grid>
                <Grid item xs={12} sm={6}><TextField fullWidth label="Preferred roles (comma separated)" value={placementForm.preferred_roles} onChange={(e) => setPlacementForm({ ...placementForm, preferred_roles: e.target.value })} /></Grid>
                <Grid item xs={12} sm={6}><TextField fullWidth label="Preferred locations (comma separated)" value={placementForm.preferred_locations} onChange={(e) => setPlacementForm({ ...placementForm, preferred_locations: e.target.value })} /></Grid>
                <Grid item xs={12} sm={6}><TextField fullWidth label="Placed company" value={placementForm.placed_company} onChange={(e) => setPlacementForm({ ...placementForm, placed_company: e.target.value })} /></Grid>
                <Grid item xs={12} sm={6}><TextField fullWidth label="Placed role" value={placementForm.placed_role} onChange={(e) => setPlacementForm({ ...placementForm, placed_role: e.target.value })} /></Grid>
                <Grid item xs={12} sm={6}><TextField fullWidth type="number" label="Placed package" value={placementForm.placed_package} onChange={(e) => setPlacementForm({ ...placementForm, placed_package: e.target.value })} /></Grid>
                <Grid item xs={12}>
                  <Stack direction="row" spacing={1}>
                    <Button size="small" onClick={() => setPlacementEditing(false)} disabled={placementSaving}>Cancel</Button>
                    <Button size="small" variant="contained" startIcon={<Save />} onClick={handleSavePlacement} disabled={placementSaving}>{placementSaving ? 'Saving…' : 'Save placement'}</Button>
                  </Stack>
                </Grid>
              </Grid>
            )}

            </>)}
            {tab === 'fees' && (<>
            {/* Installment schedule (already-registered student); read-only for students/parents */}
            <InstallmentScheduleSection
              studentId={user?.id}
              agreedFee={profile?.agreed_fee ?? fee.agreed_fee ?? 0}
              canEdit={canEditSchedule}
              onChanged={onUpdated}
              courseDurationMonths={
                (courses.find((c) => String(c.id) === String(profile?.course)) || {}).duration_months
                ?? profile?.ongoing_batch?.duration_months ?? null
              }
            />

            <Divider sx={{ my: 2 }} />
            <SectionTitle>Financial summary (live, read-only)</SectionTitle>
            <Grid container spacing={1.5}>
              <InfoRow label="Agreed / Billed Fee" value={money(profile?.agreed_fee ?? fee.agreed_fee)} />
              <InfoRow label="Fees Paid" value={money(profile?.total_paid ?? profile?.fees_paid ?? fee.total_paid)} />
              <InfoRow label="Pending Balance" value={money(profile?.pending_balance ?? profile?.outstanding_balance ?? fee.pending_balance)} />
              <InfoRow label="Next Due" value={formatDate(profile?.next_due_date ?? profile?.next_due ?? fee.next_due_date)} />
              <InfoRow label="Fee Status" value={profile?.fee_status ?? fee.fee_status} />
              {profile?.fee_notes && <InfoRow label="Fee Notes" value={profile.fee_notes} />}
            </Grid>
            </>)}
          </>
        )}
      </Box>
      <Box sx={{ px: 3, py: 2, borderTop: '1px solid', borderColor: 'divider', display: 'flex', justifyContent: 'flex-end', gap: 1 }}>
        {editing ? (
          <>
            <Button onClick={() => setEditing(false)} disabled={saving}>Cancel</Button>
            <Button type="submit" variant="contained" startIcon={saving ? <CircularProgress size={16} color="inherit" /> : <Save />} onClick={handleSave} disabled={saving}>
              {saving ? 'Saving…' : 'Save Profile'}
            </Button>
          </>
        ) : (
          <Button onClick={onClose}>Close</Button>
        )}
      </Box>

      {/* Edit enrolment dialog */}
      <EnrolmentEditDialog
        open={Boolean(enrolEdit)}
        onClose={() => setEnrolEdit(null)}
        enrolment={enrolEdit}
        batches={batches}
        studentBranchId={studentBranchId}
        profileKey={profileKey}
        courses={courses}
        onSaved={async () => { await onUpdated?.(); }}
      />

      {/* Assign / change batch dialog */}
      <Dialog open={assignOpen} onClose={() => !assignSaving && setAssignOpen(false)} maxWidth="xs" fullWidth>
        <DialogTitle sx={{ fontWeight: 800 }}>{profile?.batch_name ? 'Change batch' : 'Assign batch'}</DialogTitle>
        <DialogContent>
          <Typography variant="body2" color="text.secondary" sx={{ mb: 2 }}>
            Choose a valid batch for this student’s branch{studentCourseId ? ' and course' : ''}.
          </Typography>
          {assignError && <Alert severity="error" sx={{ mb: 2 }}>{assignError}</Alert>}
          {validBatches.length === 0 ? (
            <Alert severity="info">No valid batches available in this branch{studentCourseId ? '/course' : ''}.</Alert>
          ) : (
            <TextField select fullWidth label="Batch" value={assignBatchId} onChange={(e) => setAssignBatchId(e.target.value)}>
              {validBatches.map((b) => <MenuItem key={b.id} value={b.id}>{b.name} ({b.code})</MenuItem>)}
            </TextField>
          )}
        </DialogContent>
        <DialogActions>
          <Button onClick={() => setAssignOpen(false)} disabled={assignSaving}>Cancel</Button>
          <Button variant="contained" onClick={handleAssignBatch} disabled={assignSaving || !assignBatchId}>
            {assignSaving ? 'Saving…' : (profile?.batch_name ? 'Change batch' : 'Assign')}
          </Button>
        </DialogActions>
      </Dialog>
    </Drawer>
  );
};
