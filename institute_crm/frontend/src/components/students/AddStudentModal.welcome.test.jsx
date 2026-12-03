import React from 'react';
import { render, screen, fireEvent, waitFor } from '@testing-library/react';
import { vi, describe, it, expect, beforeEach } from 'vitest';

const { apiMock } = vi.hoisted(() => ({
  apiMock: { get: vi.fn(() => Promise.resolve({ data: [] })), post: vi.fn(() => Promise.resolve({ data: {} })) },
}));

vi.mock('../../services/api', () => ({ default: apiMock }));
vi.mock('../../context/AuthContext', async (importOriginal) => {
  const actual = await importOriginal();
  return { ...actual, useAuth: () => ({ user: { role_code: 'RECEPTIONIST' } }) };
});

import { AddStudentModal } from './AddStudentModal';

describe('AddStudentModal credential safety', () => {
  beforeEach(() => {
    apiMock.post.mockClear(); apiMock.get.mockClear();
    apiMock.post.mockResolvedValue({ data: { welcome_email: { status: 'sent', sent: true } } });
  });

  it('removes the predictable preset and never sends a password', async () => {
    render(<AddStudentModal open onClose={() => {}} onCreated={() => {}} branches={[{ id: 'b1', name: 'A', code: 'A' }]} courses={[]} batches={[]} defaultBranchId="b1" />);
    // no temporary-password field, no Welcome@123 preset anywhere
    expect(screen.queryByLabelText(/Temporary Password/i)).toBeNull();
    expect(document.body.innerHTML).not.toContain('Welcome@123');
    // explains server-generated temp password; nothing to type
    expect(screen.getByText(/strong temporary password is generated securely on the server/i)).toBeTruthy();

    fireEvent.change(screen.getByLabelText(/First Name/i), { target: { value: 'Asha' } });
    fireEvent.change(screen.getByLabelText(/Email/i), { target: { value: 'a@x.com' } });
    fireEvent.click(screen.getByRole('button', { name: /Create Student/i }));
    await waitFor(() => expect(apiMock.post).toHaveBeenCalled());
    const payload = apiMock.post.mock.calls[0][1];
    expect(payload).not.toHaveProperty('password');
    expect(payload).not.toHaveProperty('temporary_password');
    expect(JSON.stringify(payload)).not.toContain('Welcome@123');
  });

  it('does not display any plaintext password after creation', async () => {
    const onCreated = vi.fn();
    render(<AddStudentModal open onClose={() => {}} onCreated={onCreated} branches={[{ id: 'b1', name: 'A', code: 'A' }]} courses={[]} batches={[]} defaultBranchId="b1" />);
    fireEvent.change(screen.getByLabelText(/First Name/i), { target: { value: 'Asha' } });
    fireEvent.change(screen.getByLabelText(/Email/i), { target: { value: 'a@x.com' } });
    fireEvent.click(screen.getByRole('button', { name: /Create Student/i }));
    await waitFor(() => expect(onCreated).toHaveBeenCalled());
    expect(document.body.innerHTML).not.toMatch(/Password:\s*\S/);
    expect(document.body.innerHTML).not.toContain('temporary_password');
  });
});
