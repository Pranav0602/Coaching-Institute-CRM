import React from 'react';
import {
  Box, Checkbox, Chip, FormControlLabel, FormGroup, FormHelperText, Typography,
} from '@mui/material';

/**
 * Reusable structured checkbox selector for course software (and, for Mechanical
 * PGD courses, domains). Renders from server-provided course metadata
 * (`software_options`, `mandatory_softwares`, `selectable_software_count`,
 * `domain_options`, `mandatory_domains`, `selectable_domain_count`); no
 * hardcoded course codes.
 *
 * `value` is the user-chosen OPTIONAL software list; `domains` is the
 * user-chosen optional domain list. Mandatory entries are always rendered
 * checked + disabled ("Included"). Unchecked boxes are disabled once the
 * required count is reached.
 */
const includes = (list, item) => (list || []).includes(item);

export const CourseSoftwareSelector = ({
  course,
  value = [],
  onChange,
  domains = [],
  onDomainsChange,
  disabled = false,
  error = null,
  softwareLabel = 'Softwares',
  domainLabel = 'Domains',
  showSoftware = true,
  showDomains = true,
}) => {
  const softwarePool = course?.software_options || [];
  const mandatorySW = course?.mandatory_softwares || [];
  const requiredCount = course?.selectable_software_count ?? null;
  const domainPool = course?.domain_options || [];
  const mandatoryDom = course?.mandatory_domains || [];
  const requiredDomainCount = course?.selectable_domain_count ?? null;

  const optionalPool = softwarePool.filter((s) => !mandatorySW.includes(s));
  const mandatoryExtraSW = mandatorySW.filter((s) => !softwarePool.includes(s));
  const selectedOptional = (value || []).filter((s) => optionalPool.includes(s));
  const swAtLimit = requiredCount != null && selectedOptional.length >= requiredCount;

  const toggleSoftware = (name) => {
    const set = new Set(value || []);
    if (set.has(name)) set.delete(name); else set.add(name);
    onChange?.([...set].filter((s) => optionalPool.includes(s)));
  };

  const optionalDomainPool = domainPool.filter((d) => !mandatoryDom.includes(d));
  const mandatoryExtraDom = mandatoryDom.filter((d) => !domainPool.includes(d));
  const selectedOptionalDomains = (domains || []).filter((d) => optionalDomainPool.includes(d));
  const domAtLimit = requiredDomainCount != null && selectedOptionalDomains.length >= requiredDomainCount;

  const toggleDomain = (name) => {
    const set = new Set(domains || []);
    if (set.has(name)) set.delete(name); else set.add(name);
    onDomainsChange?.([...set].filter((d) => optionalDomainPool.includes(d)));
  };

  const renderSoftware = showSoftware && softwarePool.length > 0;
  const renderDomains = showDomains && domainPool.length > 0;

  if (!renderSoftware && !renderDomains) return null;

  return (
    <Box sx={{ my: 1 }}>
      {renderSoftware && (
        <Box sx={{ mb: 2 }}>
          <Typography variant="subtitle2" sx={{ fontWeight: 800 }}>{softwareLabel}</Typography>
          {requiredCount != null && (
            <Box sx={{ mt: 0.5, mb: 0.5 }}>
              <Chip
                size="small"
                color={selectedOptional.length === requiredCount ? 'success' : 'default'}
                label={`Select any ${requiredCount} software${requiredCount === 1 ? '' : 's'} (${selectedOptional.length}/${requiredCount} selected)`}
              />
            </Box>
          )}
          <FormGroup>
            {softwarePool.map((name) => {
              const locked = mandatorySW.includes(name);
              const checked = locked || includes(value, name);
              const disable = disabled || locked || (!checked && swAtLimit);
              return (
                <FormControlLabel
                  key={name}
                  control={
                    <Checkbox
                      checked={checked}
                      disabled={disable}
                      onChange={() => toggleSoftware(name)}
                      inputProps={{ 'aria-label': name }}
                    />
                  }
                  label={
                    <span>
                      {name}
                      {locked && <Chip size="small" label="Included" sx={{ ml: 1 }} color="success" />}
                    </span>
                  }
                />
              );
            })}
            {mandatoryExtraSW.map((name) => (
              <FormControlLabel
                key={`m-${name}`}
                control={<Checkbox checked disabled readOnly inputProps={{ 'aria-label': name }} />}
                label={<span>{name}<Chip size="small" label="Included" sx={{ ml: 1 }} color="success" /></span>}
              />
            ))}
          </FormGroup>
          {requiredCount != null && selectedOptional.length !== requiredCount && (
            <FormHelperText error>
              Select exactly {requiredCount} software option(s); {selectedOptional.length} selected.
            </FormHelperText>
          )}
        </Box>
      )}

      {renderDomains && (
        <Box>
          <Typography variant="subtitle2" sx={{ fontWeight: 800 }}>{domainLabel}</Typography>
          {requiredDomainCount != null && (
            <Box sx={{ mt: 0.5, mb: 0.5 }}>
              <Chip
                size="small"
                color={selectedOptionalDomains.length === requiredDomainCount ? 'success' : 'default'}
                label={`Select any ${requiredDomainCount} domain${requiredDomainCount === 1 ? '' : 's'} (${selectedOptionalDomains.length}/${requiredDomainCount} selected)`}
              />
            </Box>
          )}
          <FormGroup>
            {domainPool.map((name) => {
              const locked = mandatoryDom.includes(name);
              const checked = locked || includes(domains, name);
              const disable = disabled || locked || (!checked && domAtLimit);
              return (
                <FormControlLabel
                  key={name}
                  control={
                    <Checkbox
                      checked={checked}
                      disabled={disable}
                      onChange={() => toggleDomain(name)}
                      inputProps={{ 'aria-label': name }}
                    />
                  }
                  label={<span>{name}{locked && <Chip size="small" label="Included" sx={{ ml: 1 }} color="success" />}</span>}
                />
              );
            })}
            {mandatoryExtraDom.map((name) => (
              <FormControlLabel
                key={`d-${name}`}
                control={<Checkbox checked disabled readOnly inputProps={{ 'aria-label': name }} />}
                label={<span>{name}<Chip size="small" label="Included" sx={{ ml: 1 }} color="success" /></span>}
              />
            ))}
          </FormGroup>
          {requiredDomainCount != null && selectedOptionalDomains.length !== requiredDomainCount && (
            <FormHelperText error>
              Select exactly {requiredDomainCount} domain(s); {selectedOptionalDomains.length} selected.
            </FormHelperText>
          )}
        </Box>
      )}

      {error && <FormHelperText error>{error}</FormHelperText>}
    </Box>
  );
};

/** Whether the current selection satisfies the course's software + domain rules. */
export const softwareSelectionValid = (course, value = [], domains = []) => {
  if (!course) return true;
  const mandatorySW = course.mandatory_softwares || [];
  const softwarePool = course.software_options || [];
  const optionalPool = softwarePool.filter((s) => !mandatorySW.includes(s));
  const chosen = (value || []).filter((s) => optionalPool.includes(s));
  if (course.software_options?.length) {
    const required = course.selectable_software_count ?? null;
    if (required != null && chosen.length !== required) return false;
  }
  const mandatoryDom = course.mandatory_domains || [];
  const domainPool = course.domain_options || [];
  const optionalDomainPool = domainPool.filter((d) => !mandatoryDom.includes(d));
  const chosenDomains = (domains || []).filter((d) => optionalDomainPool.includes(d));
  if (course.domain_options?.length) {
    const requiredD = course.selectable_domain_count ?? null;
    if (requiredD != null && chosenDomains.length !== requiredD) return false;
  }
  return true;
};

export default CourseSoftwareSelector;
