import React from 'react';
import { render, screen, fireEvent, waitFor } from '@testing-library/react';
import { vi, describe, it, expect, beforeEach, afterEach } from 'vitest';

const { apiMock } = vi.hoisted(() => ({ apiMock: { get: vi.fn(), post: vi.fn(), warmBackend: vi.fn() } }));

vi.mock('../services/api', () => ({ default: apiMock, warmBackend: apiMock.warmBackend }));
vi.mock('../context/AuthContext', () => ({ useAuth: () => ({ login: vi.fn() }) }));

import { Login } from './Login';

const passwordReasons = [
  'This password is too short. It must contain at least 8 characters.',
  'This password is too common.',
  'This password is entirely numeric.',
  'The password is too similar to the username.',
];

async function openReset() {
  render(<Login />);
  fireEvent.click(screen.getByRole('button', { name: /Forgot/i }));
  const account = (await screen.findAllByLabelText(/Username or Email/i)).at(-1);
  fireEvent.change(account, { target: { value: 'studentname@Regno' } });
  fireEvent.click(screen.getByRole('button', { name: /Send Verification Code/i }));
  const otp = await screen.findByLabelText(/Verification Code \(OTP\)/i, {}, { timeout: 3000 });
  return { otp };
}

describe('Login reset-password exact errors', () => {
  beforeEach(() => {
    apiMock.post.mockReset(); apiMock.get.mockReset(); apiMock.warmBackend.mockReset();
    apiMock.post.mockImplementation((url) => {
      if (url === '/accounts/auth/forgot-password/') return Promise.resolve({ data: { message: 'ok', demo_otp: '123456' } });
      return Promise.resolve({ data: {} });
    });
  });
  afterEach(() => { vi.useRealTimers(); });

  it('rejects new password shorter than 8 and keeps step 2', async () => {
    const { otp } = await openReset();
    await waitFor(() => expect(screen.getByLabelText(/Verification Code \(OTP\)/i)).toBeTruthy());
    fireEvent.change(otp, { target: { value: '123456' } });
    fireEvent.change(screen.getByLabelText(/^New Password/i), { target: { value: '1234567' } });
    fireEvent.change(screen.getByLabelText(/Confirm New Password/i), { target: { value: '1234567' } });
    fireEvent.click(screen.getByRole('button', { name: /Confirm New Password/i }));
    expect((await screen.findAllByText(/New password must be at least 8 characters long./i)).length).toBeGreaterThan(0);
    expect(screen.getByLabelText(/^New Password/i)).toBeTruthy();
    expect(screen.queryByText(/Password Updated!/i)).toBeNull();
  });

  it('shows every backend password reason, OTP error, confirm error, and does not advance to success', async () => {
    const { otp } = await openReset();
    apiMock.post.mockRejectedValueOnce({
      code: 'password_too_weak',
      message: 'That password does not meet the security requirements.',
      errors: { new_password: passwordReasons, otp: ['Invalid or expired verification code.'], confirm_password: ['The two passwords do not match.'] },
    });
    fireEvent.change(otp, { target: { value: '123456' } });
    const newPassword = screen.getByLabelText(/^New Password/i);
    const confirmPassword = screen.getByLabelText(/Confirm New Password/i);
    fireEvent.change(newPassword, { target: { value: '12345678' } });
    fireEvent.change(confirmPassword, { target: { value: '12345678' } });
    fireEvent.click(screen.getByRole('button', { name: /Confirm New Password/i }));

    for (const reason of passwordReasons) expect((await screen.findAllByText(reason)).length).toBeGreaterThan(0);
    expect(screen.getAllByText(/Invalid or expired verification code./i).length).toBeGreaterThan(0);
    expect(screen.getAllByText(/The two passwords do not match./i).length).toBeGreaterThan(0);
    expect(screen.queryByText(/Password Updated!/i)).toBeNull();
    expect(otp.getAttribute('aria-invalid')).toBe('true');
    expect(newPassword.getAttribute('aria-invalid')).toBe('true');
    expect(confirmPassword.getAttribute('aria-invalid')).toBe('true');
  });

  it('stays on step 2 and shows invalid OTP rather than success', async () => {
    const { otp } = await openReset();
    apiMock.post.mockRejectedValueOnce({ code: 'invalid_otp', errors: { otp: ['Invalid or expired verification code.'] } });
    fireEvent.change(otp, { target: { value: '000000' } });
    fireEvent.change(screen.getByLabelText(/^New Password/i), { target: { value: 'ValidStrongPassword!' } });
    fireEvent.change(screen.getByLabelText(/Confirm New Password/i), { target: { value: 'ValidStrongPassword!' } });
    fireEvent.click(screen.getByRole('button', { name: /Confirm New Password/i }));
    expect((await screen.findAllByText(/Invalid or expired verification code./i)).length).toBeGreaterThan(0);
    expect(screen.queryByText(/Password Updated!/i)).toBeNull();
  });
});
