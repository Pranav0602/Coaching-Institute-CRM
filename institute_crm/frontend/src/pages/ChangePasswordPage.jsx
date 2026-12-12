import React, { useState } from 'react';
import { Box, Container, Paper, Typography, TextField, Button, Stack, Alert, CircularProgress, Link } from '@mui/material';
import Lock from '@mui/icons-material/Lock';
import Shield from '@mui/icons-material/Shield';
import { useAuth } from '../context/AuthContext';
import api from '../services/api';
import {
  apiErrorMessages, fieldErrorMessages, PASSWORD_POLICY_GUIDELINES,
} from '../services/apiErrors';

// First-login (and voluntary) password replacement.
// When `forceFirstLogin` is set, a provisioned account (e.g. a newly admitted
// student holding a server-generated temporary password) cannot reach any other
// screen until it sets a new private password. Uses the existing
// POST /api/v1/accounts/auth/change-password/ flow. No password is stored in
// browser state beyond the in-memory field being typed.
export const ChangePasswordPage = ({ forceFirstLogin = false }) => {
  const { logout, refreshUser } = useAuth();
  const [oldPassword, setOldPassword] = useState('');
  const [newPassword, setNewPassword] = useState('');
  const [confirmPassword, setConfirmPassword] = useState('');
  const [errorMessages, setErrorMessages] = useState([]);
  const [fieldErrors, setFieldErrors] = useState({ old_password: [], new_password: [], confirm_password: [] });
  const [success, setSuccess] = useState('');
  const [submitting, setSubmitting] = useState(false);

  const clearErrors = () => {
    setErrorMessages([]);
    setFieldErrors({ old_password: [], new_password: [], confirm_password: [] });
  };

  const clientError = (field, message) => {
    setErrorMessages([message]);
    setFieldErrors({ old_password: [], new_password: [], confirm_password: [], [field]: [message] });
  };

  const handleSubmit = async (e) => {
    e.preventDefault();
    clearErrors();
    setSuccess('');
    if (newPassword !== confirmPassword) { clientError('confirm_password', 'New passwords do not match.'); return; }
    if (newPassword === oldPassword) { clientError('new_password', 'Choose a password different from your current one.'); return; }
    setSubmitting(true);
    try {
      const res = await api.post('/accounts/auth/change-password/', {
        old_password: oldPassword,
        new_password: newPassword,
        confirm_password: confirmPassword,
      });
      setSuccess(res?.data?.message || res?.message || 'Password changed successfully.');
      setOldPassword(''); setNewPassword(''); setConfirmPassword('');
      // Clear in-memory temporary state and refresh the session flag.
      if (refreshUser) await refreshUser();
    } catch (err) {
      const nextFieldErrors = {
        old_password: fieldErrorMessages(err, 'old_password'),
        new_password: fieldErrorMessages(err, 'new_password'),
        confirm_password: fieldErrorMessages(err, 'confirm_password'),
      };
      setFieldErrors(nextFieldErrors);
      setErrorMessages(apiErrorMessages(
        err,
        ['old_password', 'new_password', 'confirm_password', 'detail', 'non_field_errors'],
        'Could not change password. Check your current password and try again.',
      ));
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <Container maxWidth="sm" sx={{ py: 6 }}>
      <Paper sx={{ p: { xs: 3, sm: 4 }, borderRadius: 3 }}>
        <Stack spacing={2} alignItems="center" sx={{ mb: 1 }}>
          <Shield color="primary" sx={{ fontSize: 44 }} />
          <Typography variant="h5" fontWeight={800}>Set a new password</Typography>
        </Stack>
        {forceFirstLogin && (
          <Alert severity="info" sx={{ mb: 2 }}>
            For your security, replace your temporary password before continuing. You are signed in with a server-generated temporary password that must not be reused.
          </Alert>
        )}
        <Alert severity="info" sx={{ mb: 2 }}>
          <Typography variant="subtitle2" sx={{ fontWeight: 800, mb: 0.5 }}>Password security requirements</Typography>
          <Box component="ul" sx={{ m: 0, pl: 2.5 }}>
            {PASSWORD_POLICY_GUIDELINES.map((item) => <li key={item}>{item}</li>)}
          </Box>
        </Alert>
        {errorMessages.length > 0 && (
          <Alert severity="error" sx={{ mb: 2 }}>
            <Typography variant="subtitle2" sx={{ fontWeight: 800, mb: 0.5 }}>Password could not be changed</Typography>
            {errorMessages.length === 1 ? errorMessages[0] : (
              <Box component="ul" sx={{ m: 0, pl: 2.5 }}>
                {errorMessages.map((message) => <li key={message}>{message}</li>)}
              </Box>
            )}
          </Alert>
        )}
        {success && <Alert severity="success" sx={{ mb: 2 }}>{success}</Alert>}
        <Box component="form" onSubmit={handleSubmit}>
          <Stack spacing={2}>
            <TextField
              label="Current (temporary) password" type="password" fullWidth required
              value={oldPassword} onChange={(e) => setOldPassword(e.target.value)}
              InputProps={{ startAdornment: <Lock sx={{ mr: 1, color: 'text.secondary', fontSize: 20 }} /> }}
              autoComplete="current-password"
              error={fieldErrors.old_password.length > 0}
              helperText={fieldErrors.old_password.join('\n') || undefined}
            />
            <TextField
              label="New password" type="password" fullWidth required
              value={newPassword} onChange={(e) => setNewPassword(e.target.value)}
              autoComplete="new-password"
              error={fieldErrors.new_password.length > 0}
              FormHelperTextProps={{ component: 'div' }}
              helperText={fieldErrors.new_password.length > 0 ? (
                <Box component="ul" sx={{ m: 0, pl: 2 }}>
                  {fieldErrors.new_password.map((message) => <li key={message}>{message}</li>)}
                </Box>
              ) : PASSWORD_POLICY_GUIDELINES.join(' ')}
            />
            <TextField
              label="Confirm new password" type="password" fullWidth required
              value={confirmPassword} onChange={(e) => setConfirmPassword(e.target.value)}
              autoComplete="new-password"
              error={fieldErrors.confirm_password.length > 0}
              helperText={fieldErrors.confirm_password.join('\n') || undefined}
            />
            <Button type="submit" variant="contained" size="large" disabled={submitting} fullWidth>
              {submitting ? <CircularProgress size={22} color="inherit" /> : 'Update password'}
            </Button>
            {forceFirstLogin && (
              <>
                <Typography variant="caption" color="text.secondary" align="center">
                  Lost your temporary password? Sign out and use <Link href="#recovery" onClick={() => logout && logout()}>account recovery</Link> on the sign-in page, or ask your admissions contact.
                </Typography>
                <Button variant="text" color="inherit" onClick={() => logout && logout()}>Sign out</Button>
              </>
            )}
          </Stack>
        </Box>
      </Paper>
    </Container>
  );
};

export default ChangePasswordPage;
