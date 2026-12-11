import { describe, expect, it } from 'vitest';
import { emptyForm, studentTypeOf, toAnswers, toggle, validateStep, type Form } from './validation';

const f = (p: Partial<Form> = {}): Form => ({ ...emptyForm, ...p });

describe('validateStep', () => {
  it('step 1 requires department and admission year', () => {
    expect(Object.keys(validateStep(1, f(), 2026)).sort()).toEqual(['admissionYear', 'department']);
    expect(validateStep(1, f({ department: '경영학과', admissionYear: '2024' }), 2026)).toEqual({});
  });
  it('rejects future / non-numeric year and bad age', () => {
    expect(
      validateStep(1, f({ department: 'x', admissionYear: '2027' }), 2026).admissionYear,
    ).toBeTruthy();
    expect(
      validateStep(1, f({ department: 'x', admissionYear: '20a4' }), 2026).admissionYear,
    ).toBeTruthy();
    expect(
      validateStep(1, f({ department: 'x', admissionYear: '2024', age: '9' }), 2026).age,
    ).toBeTruthy();
  });
  it('step 2 requires residence; commute minutes 0-180', () => {
    expect(validateStep(2, f(), 2026).residence).toBeTruthy();
    expect(validateStep(2, f({ residence: 'dorm' }), 2026)).toEqual({});
    expect(
      validateStep(2, f({ residence: 'commute', commuteMinutes: '181' }), 2026).commuteMinutes,
    ).toBeTruthy();
    expect(validateStep(2, f({ residence: 'commute', commuteMinutes: '0' }), 2026)).toEqual({});
    expect(validateStep(2, f({ residence: 'dorm', commuteMinutes: '999' }), 2026)).toEqual({});
  });
  it('step 3 needs at least one interest', () => {
    expect(validateStep(3, f(), 2026).interests).toBeTruthy();
    expect(validateStep(3, f({ interests: ['career'] }), 2026)).toEqual({});
  });
  it('step 4 goalText <= 100 chars', () => {
    expect(validateStep(4, f({ goalText: 'a'.repeat(100) }), 2026)).toEqual({});
    expect(validateStep(4, f({ goalText: 'a'.repeat(101) }), 2026).goalText).toBeTruthy();
  });
});

describe('helpers', () => {
  it('studentTypeOf', () => {
    expect(studentTypeOf(2026, 2026)).toBe('freshman');
    expect(studentTypeOf(2024, 2026)).toBe('enrolled');
  });
  it('toggle', () => expect(toggle(toggle([], 'a'), 'a')).toEqual([]));
  it('toAnswers drops commute minutes for dorm and blanks to null', () => {
    const a = toAnswers(f({ residence: 'dorm', commuteMinutes: '30', age: '', goalText: ' ' }));
    expect(a).toMatchObject({
      commuteMinutes: null,
      age: null,
      goalText: null,
      admissionYear: null,
    });
  });
});
