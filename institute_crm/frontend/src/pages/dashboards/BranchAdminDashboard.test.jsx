import React from 'react';
import { fireEvent, render, screen } from '@testing-library/react';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { beforeEach, describe, expect, it, vi } from 'vitest';

const apiGet = vi.fn();

vi.mock('../../services/api', () => ({
  default: { get: (...args) => apiGet(...args) },
  unwrapList: (res) => Array.isArray(res?.data) ? res.data : [],
}));
vi.mock('@mui/icons-material', () => ({
  School: () => null, People: () => null, EventNote: () => null,
  AttachMoney: () => null, Refresh: () => null, HowToReg: () => null,
}));

import { BranchAdminDashboard } from './BranchAdminDashboard';

describe('BranchAdminDashboard navigation', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    apiGet.mockResolvedValue({ data: [] });
  });

  it('navigates to Batches Progress client-side', async () => {
    render(
      <MemoryRouter initialEntries={['/']}>
        <Routes>
          <Route path="/" element={<BranchAdminDashboard />} />
          <Route path="/batches" element={<div>Batches route</div>} />
        </Routes>
      </MemoryRouter>,
    );

    const batchesLink = await screen.findByRole('link', { name: 'Open Batches Progress' });
    expect(batchesLink.getAttribute('href')).toBe('/batches');
    fireEvent.click(batchesLink);
    expect(await screen.findByText('Batches route')).toBeTruthy();
  });
});
