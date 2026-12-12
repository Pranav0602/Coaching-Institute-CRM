const pushMessages = (value, out) => {
  if (value === null || value === undefined || value === '') return;
  if (Array.isArray(value)) {
    value.forEach((item) => pushMessages(item, out));
    return;
  }
  if (typeof value === 'object') {
    Object.values(value).forEach((item) => pushMessages(item, out));
    return;
  }
  const text = String(value).trim();
  if (text) out.push(text);
};

export const errorSource = (err) => {
  if (!err) return {};
  return err.response?.data ?? err.data ?? err.errors ?? err ?? {};
};

export const fieldErrorMessages = (err, field) => {
  const source = errorSource(err);
  const errors = source.errors ?? err?.errors ?? {};
  const out = [];
  pushMessages(errors?.[field], out);
  pushMessages(err?.[field], out);
  pushMessages(source?.[field], out);
  return [...new Set(out)];
};

export const apiErrorMessages = (err, fields = [], fallback = 'Something went wrong. Please try again.') => {
  const source = errorSource(err);
  const errors = source.errors ?? err?.errors ?? {};
  const out = [];

  for (const field of fields) pushMessages(errors?.[field], out);
  if (fields.includes('detail') || fields.includes('non_field_errors')) {
    pushMessages(errors?.detail, out);
    pushMessages(errors?.non_field_errors, out);
    pushMessages(source?.detail, out);
    pushMessages(source?.non_field_errors, out);
  }

  if (out.length === 0) {
    pushMessages(source.message, out);
    pushMessages(source.detail, out);
    pushMessages(err?.message, out);
    pushMessages(err?.detail, out);
  }
  if (out.length === 0) pushMessages(fallback, out);
  return [...new Set(out)];
};

export const apiErrorMessage = (err, fields = [], fallback = 'Something went wrong. Please try again.') =>
  apiErrorMessages(err, fields, fallback)[0] || fallback;

export const PASSWORD_POLICY_GUIDELINES = [
  'At least 8 characters.',
  'Not too similar to your username, name, or email.',
  'Not a common password.',
  'Not entirely numeric.',
];