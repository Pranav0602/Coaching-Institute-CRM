import React from 'react';
import { render, screen, fireEvent } from '@testing-library/react';
import { describe, it, expect } from 'vitest';
import { CourseSoftwareSelector, softwareSelectionValid } from './CourseSoftwareSelector';

const CIVIL = {
  id: 'c1',
  title: 'Certified Courses in Civil CAD - AutoCAD + Any Two',
  software_options: ['AutoCAD', 'Master Revit', 'Microsoft Project (MSP)', 'Primavera', 'Estimation & Costing', 'Navisworks', 'BIM 360 (Design)'],
  mandatory_softwares: ['AutoCAD'],
  selectable_software_count: 2,
  domain_options: [],
  mandatory_domains: [],
  selectable_domain_count: null,
};

describe('CourseSoftwareSelector', () => {
  it('renders pool checkboxes, locks mandatory, shows counter', () => {
    render(<CourseSoftwareSelector course={CIVIL} value={[]} onChange={() => {}} />);
    const autoCAD = screen.getByLabelText('AutoCAD');
    expect(autoCAD.checked).toBe(true);
    expect(autoCAD.disabled).toBe(true);
    expect(screen.getByText('Included')).toBeTruthy();
    expect(screen.getByText(/Select any 2 softwares \(0\/2 selected\)/i)).toBeTruthy();
    expect(screen.getByLabelText('Master Revit')).toBeTruthy();
    expect(screen.getByLabelText('Navisworks')).toBeTruthy();
  });

  it('updates selection and disables unchecked once count reached', () => {
    const Harness = () => {
      const [val, setVal] = React.useState([]);
      return <CourseSoftwareSelector course={CIVIL} value={val} onChange={setVal} />;
    };
    render(<Harness />);
    fireEvent.click(screen.getByLabelText('Master Revit'));
    expect(screen.getByLabelText('Master Revit').checked).toBe(true);
    fireEvent.click(screen.getByLabelText('Navisworks'));
    expect(screen.getByLabelText('Navisworks').checked).toBe(true);
    // count reached -> unchecked disabled
    expect(screen.getByLabelText('Primavera').disabled).toBe(true);
  });

  it('renders Mechanical domains independently', () => {
    const mech = {
      software_options: ['CATIA', 'Solid Works'], mandatory_softwares: [], selectable_software_count: 1,
      domain_options: ['Plastic Product Design', 'Car Interior Design'], mandatory_domains: [], selectable_domain_count: 1,
    };
    render(<CourseSoftwareSelector course={mech} value={[]} onChange={() => {}} domains={[]} onDomainsChange={() => {}} />);
    expect(screen.getByLabelText('CATIA')).toBeTruthy();
    expect(screen.getByLabelText('Plastic Product Design')).toBeTruthy();
    expect(screen.getByText(/Select any 1 domain \(0\/1 selected\)/i)).toBeTruthy();
  });
});

describe('softwareSelectionValid', () => {
  it('requires exact optional count + mandatory handled by server', () => {
    expect(softwareSelectionValid(CIVIL, [])).toBe(false);
    expect(softwareSelectionValid(CIVIL, ['Master Revit'])).toBe(false);
    expect(softwareSelectionValid(CIVIL, ['Master Revit', 'Navisworks'])).toBe(true);
    expect(softwareSelectionValid(CIVIL, ['Master Revit', 'Navisworks', 'Primavera'])).toBe(false);
  });
  it('legacy course always valid', () => {
    expect(softwareSelectionValid({ software_options: [], domain_options: [] }, [])).toBe(true);
    expect(softwareSelectionValid(null, [])).toBe(true);
  });
});
