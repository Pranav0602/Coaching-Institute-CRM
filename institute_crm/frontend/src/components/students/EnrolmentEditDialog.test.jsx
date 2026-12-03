import React from 'react';
import { render, screen, fireEvent, waitFor } from '@testing-library/react';
import { vi, describe, it, expect, beforeEach } from 'vitest';

const { apiMock } = vi.hoisted(() => ({ apiMock: { get: vi.fn(), post: vi.fn(() => Promise.resolve({ data: {} })) } }));
vi.mock('../../services/api', () => ({ default: apiMock }));

import { EnrolmentEditDialog } from './EnrolmentEditDialog';

const CIVIL = {
  id: 'c1',
  software_options: ['AutoCAD', 'Master Revit', 'Microsoft Project (MSP)', 'Primavera', 'Estimation & Costing', 'Navisworks', 'BIM 360 (Design)'],
  mandatory_softwares: ['AutoCAD'], selectable_software_count: 2, domain_options: [], mandatory_domains: [], selectable_domain_count: null,
};

const enrolment = {
  id: 'b1', enrolment_id: 'e1', course_id: 'c1', enrolment_status: 'ACTIVE', name: 'B1', code: 'B1',
  softwares: ['AutoCAD', 'Master Revit', 'Navisworks'],
};

describe('EnrolmentEditDialog checkbox software', () => {
  beforeEach(() => { apiMock.post.mockClear(); apiMock.post.mockResolvedValue({ data: {} }); });

  it('loads course metadata, pre-checks current + mandatory, sends softwares', async () => {
    render(
      <EnrolmentEditDialog
        open
        onClose={() => {}}
        enrolment={enrolment}
        batches={[{ id: 'b1', name: 'B1', code: 'B1', course: 'c1', branch: 'br' }]}
        studentBranchId="br"
        profileKey="R1"
        courses={[CIVIL]}
        onSaved={() => {}}
      />,
    );
    const autoCAD = screen.getByLabelText('AutoCAD');
    expect(autoCAD.checked).toBe(true);
    expect(autoCAD.disabled).toBe(true);
    // existing optional selections restored
    expect(screen.getByLabelText('Master Revit').checked).toBe(true);
    expect(screen.getByLabelText('Navisworks').checked).toBe(true);
    // change selection
    fireEvent.click(screen.getByLabelText('Master Revit'));
    fireEvent.click(screen.getByLabelText('Primavera'));
    fireEvent.click(screen.getByRole('button', { name: /Save/i }));
    await waitFor(() => expect(apiMock.post).toHaveBeenCalled());
    const [url, payload] = apiMock.post.mock.calls[0];
    expect(url).toBe('/profiles/students/R1/enrolments/e1/edit/');
    expect(payload.softwares.sort()).toEqual(['Navisworks', 'Primavera'].sort());
    expect(payload.domains).toEqual([]);
    expect(payload.batch).toBe('b1');
    expect(payload.status).toBe('ACTIVE');
  });

  it('blocks save until required count satisfied', () => {
    render(
      <EnrolmentEditDialog open onClose={() => {}} enrolment={{ ...enrolment, softwares: ['AutoCAD'] }} batches={[{ id: 'b1', name: 'B1', code: 'B1', course: 'c1', branch: 'br' }]} studentBranchId="br" profileKey="R1" courses={[CIVIL]} onSaved={() => {}} />,
    );
    expect(screen.getByRole('button', { name: /Save/i }).disabled).toBe(true);
  });

  it('keeps batch+status only for legacy course', () => {
    render(
      <EnrolmentEditDialog open onClose={() => {}} enrolment={enrolment} batches={[{ id: 'b1', name: 'B1', code: 'B1', course: 'c1', branch: 'br' }]} studentBranchId="br" profileKey="R1" courses={[{ id: 'c1' }]} onSaved={() => {}} />,
    );
    expect(screen.queryByLabelText('AutoCAD')).toBeNull();
  });
});
