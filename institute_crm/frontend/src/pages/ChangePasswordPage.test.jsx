import React from 'react';
import { render, screen, fireEvent } from '@testing-library/react';
import { vi, describe, it, expect, beforeEach } from 'vitest';

const { apiMock } = vi.hoisted(() => ({ apiMock: { post: vi.fn() } }));

vi.mock('../services/api', () => ({ default: apiMock }));
vi.mock('../context/AuthContext', () => ({ useAuth: () => ({ logout: vi.fn(), refreshUser: vi.fn() }) }));

import { ChangePasswordPage } from './ChangePasswordPage';

describe('ChangePasswordPage exact validation reasons', () => {
  beforeEach(() => { apiMock.post.mockReset(); });

  it('renders every backend new_password reason, old_password error, and confirm_password error; marks fields', async () => {
    apiMock.post.mockRejectedValueOnce({
      code: 'password_too_weak',
      message: 'That password does not meet the security requirements.',
      errors: {
        old_password: ['Your current password is incorrect.'],
        new_password: [
          'This password is too short. It must contain at least 8 characters.',
          'This password is too common.',
          'This password is entirely numeric.',
          'The password is too similar to the username.',
        ],
        confirm_password: ['The two passwords do not match.'],
      },
    });

    render(<ChangePasswordPage forceFirstLogin />);
    fireEvent.change(screen.getByLabelText(/Current \(temporary\) password/i), { target: { value: 'current-password' } });
    fireEvent.change(screen.getByLabelText(/^New password/i), { target: { value: 'candidate-password' } });
    fireEvent.change(screen.getByLabelText(/Confirm new password/i), { target: { value: 'candidate-password' } });
    fireEvent.click(screen.getByRole('button', { name: /Update password/i }));

    expect(await screen.findAllByText(/This password is too short. It must contain at least 8 characters./i)).not.toHaveLength(0);
    expect(screen.getAllByText(/This password is too common./i)).not.toHaveLength(0);
    expect(screen.getAllByText(/This password is entirely numeric./i)).not.toHaveLength(0);
    expect(screen.getAllByText(/The password is too similar to the username./i)).not.toHaveLength(0);
    expect(screen.getAllByText(/Your current password is incorrect./i)).not.toHaveLength(0);
    expect(screen.getAllByText(/The two passwords do not match./i)).not.toHaveLength(0);
    expect(screen.queryAllByText(/^That password does not meet the security requirements\.$/i)).toHaveLength(0);

    expect(screen.getByLabelText(/Current \(temporary\) password/i).getAttribute('aria-invalid')).toBe('true');
    expect(screen.getByLabelText(/^New password/i).getAttribute('aria-invalid')).toBe('true');
    expect(screen.getByLabelText(/Confirm new password/i).getAttribute('aria-invalid')).toBe('true');
    expect(screen.getAllByText(/At least 8 characters./i).length).toBeGreaterThan(0);
    expect(screen.getByText(/Not too similar to your username, name, or email./i)).toBeTruthy();
    expect(screen.getByText(/Not a common password./i)).toBeTruthy();
    expect(screen.getByText(/Not entirely numeric./i)).toBeTruthy();
  });
});
