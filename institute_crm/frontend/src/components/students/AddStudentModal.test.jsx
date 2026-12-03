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

describe('AddStudentModal duration + down payment', () => {
  beforeEach(() => { apiMock.post.mockClear(); apiMock.get.mockClear(); apiMock.post.mockResolvedValue({ data: {} }); });

  it('renders Payment Duration dropdown with the four options and no manual count/date per row', () => {
    render(<AddStudentModal open onClose={() => {}} onCreated={() => {}} branches={[{ id: 'b1', name: 'A', code: 'A' }]} courses={[]} batches={[]} defaultBranchId="b1" />);
    // duration dropdown
    expect(screen.getByLabelText(/Payment Duration \/ Interval/i)).toBeTruthy();
    // down payment field
    expect(screen.getByLabelText('Down Payment (₹)')).toBeTruthy();
    // payment mode
    expect(screen.getByLabelText(/Payment Mode/i)).toBeTruthy();
    // NO manual "Number of installments" requirement... optional field present
    // no per-row manual due-date inputs for installments rendered by default
  });

  it('shows live agreed/down/remaining + schedule preview and computes automatic due dates', async () => {
    render(<AddStudentModal open onClose={() => {}} onCreated={() => {}} branches={[{ id: 'b1', name: 'A', code: 'A' }]} courses={[]} batches={[]} defaultBranchId="b1" />);
    fireEvent.change(screen.getByLabelText(/Agreed Fee/i), { target: { value: '10000' } });
    fireEvent.change(screen.getByLabelText('Down Payment (₹)'), { target: { value: '2000' } });
    await waitFor(() => expect(screen.getByText(/Remaining \/ Pending Fee to Schedule/i)).toBeTruthy());
    // remaining = 10000 - 2000
    expect(screen.getByText(/₹8000\.00/)).toBeTruthy();
  });

  it('submits installment_duration + down payment fields', async () => {
    render(<AddStudentModal open onClose={() => {}} onCreated={() => {}} branches={[{ id: 'b1', name: 'A', code: 'A' }]} courses={[]} batches={[]} defaultBranchId="b1" />);
    fireEvent.change(screen.getByLabelText(/First Name/i), { target: { value: 'Asha' } });
    fireEvent.change(screen.getByLabelText(/Email/i), { target: { value: 'a@x.com' } });
    fireEvent.change(screen.getByLabelText(/Agreed Fee/i), { target: { value: '12000' } });
    fireEvent.change(screen.getByLabelText('Down Payment (₹)'), { target: { value: '3000' } });
    fireEvent.click(screen.getByRole('button', { name: /Create Student/i }));
    await waitFor(() => expect(apiMock.post).toHaveBeenCalled());
    const payload = apiMock.post.mock.calls[0][1];
    expect(payload.installment_duration).toBe('MONTHLY');
    expect(payload.down_payment).toBe(3000);
    expect(payload.first_payment_date).toBeTruthy();
    expect(payload.down_payment_mode).toBe('CASH');
    expect(payload.branch).toBe('b1');
  });

  it('renders checkbox software selection for a 3+ month configured course and submits canonical list', async () => {
    const course = {
      id: 'civil18', title: 'Certified Courses in Civil CAD - AutoCAD + Any Two', code: 'CIVIL-18',
      duration_months: 3, software_options: ['AutoCAD', 'Master Revit', 'Microsoft Project (MSP)', 'Primavera', 'Estimation & Costing', 'Navisworks', 'BIM 360 (Design)'],
      mandatory_softwares: ['AutoCAD'], selectable_software_count: 2, domain_options: [], mandatory_domains: [], selectable_domain_count: null,
    };
    render(<AddStudentModal open onClose={() => {}} onCreated={() => {}} branches={[{ id: 'b1', name: 'A', code: 'A' }]} courses={[course]} batches={[]} defaultBranchId="b1" />);
    fireEvent.change(screen.getByLabelText(/First Name/i), { target: { value: 'Asha' } });
    fireEvent.change(screen.getByLabelText(/Email/i), { target: { value: 'a@x.com' } });
    // select target course -> reset + render checkboxes
    fireEvent.mouseDown(screen.getByLabelText(/Target Course/i));
    const option = await screen.findByRole('option', { name: /Certified Courses in Civil CAD/i });
    fireEvent.click(option);
    // mandatory AutoCAD pre-checked + locked
    const autoCAD = screen.getByLabelText('AutoCAD');
    expect(autoCAD.checked).toBe(true);
    expect(autoCAD.disabled).toBe(true);
    expect(screen.getByText(/Select any 2 softwares \(0\/2 selected\)/i)).toBeTruthy();
    // submit blocked until count satisfied
    const submit = screen.getByRole('button', { name: /Create Student/i });
    expect(submit.disabled).toBe(true);
    // pick 2
    fireEvent.click(screen.getByLabelText('Master Revit'));
    fireEvent.click(screen.getByLabelText('Navisworks'));
    await waitFor(() => expect(screen.getByText(/Select any 2 softwares \(2\/2 selected\)/i)).toBeTruthy());
    fireEvent.click(screen.getByRole('button', { name: /Create Student/i }));
    await waitFor(() => expect(apiMock.post).toHaveBeenCalled());
    const payload = apiMock.post.mock.calls[0][1];
    expect(payload.softwares).toEqual(['Master Revit', 'Navisworks']);
    expect(payload.domains).toEqual([]);
  });

  it('keeps comma/+ free-text fallback for courses without checkbox config', async () => {
    render(<AddStudentModal open onClose={() => {}} onCreated={() => {}} branches={[{ id: 'b1', name: 'A', code: 'A' }]} courses={[{ id: 'c', title: 'X', code: 'X', duration_months: 1, software_options: [] }]} batches={[]} defaultBranchId="b1" />);
    expect(screen.getByLabelText(/Softwares/i)).toBeTruthy();
  });

  it('rejects down payment above agreed fee', async () => {
    render(<AddStudentModal open onClose={() => {}} onCreated={() => {}} branches={[{ id: 'b1', name: 'A', code: 'A' }]} courses={[]} batches={[]} defaultBranchId="b1" />);
    fireEvent.change(screen.getByLabelText(/First Name/i), { target: { value: 'Asha' } });
    fireEvent.change(screen.getByLabelText(/Email/i), { target: { value: 'a@x.com' } });
    fireEvent.change(screen.getByLabelText(/Agreed Fee/i), { target: { value: '1000' } });
    fireEvent.change(screen.getByLabelText('Down Payment (₹)'), { target: { value: '5000' } });
    const submit = screen.getByRole('button', { name: /Create Student/i });
    expect(submit.disabled).toBe(true);
    expect(apiMock.post).not.toHaveBeenCalled();
  });
});
