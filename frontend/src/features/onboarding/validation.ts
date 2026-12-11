export type Gender = 'female' | 'male' | 'other' | 'undisclosed';
export type Residence = 'commute' | 'dorm';

/** Form state for all 4 steps (numbers kept as strings while typing). */
export interface Form {
  department: string;
  admissionYear: string;
  age: string;
  gender: Gender | '';
  residence: Residence | '';
  commuteMinutes: string;
  hobbies: string[];
  interests: string[];
  goals: string[];
  goalText: string;
}
export type FieldErrors = Partial<Record<keyof Form, string>>;

export const TOTAL_STEPS = 4;
export const emptyForm: Form = {
  department: '',
  admissionYear: '',
  age: '',
  gender: '',
  residence: '',
  commuteMinutes: '',
  hobbies: [],
  interests: [],
  goals: [],
  goalText: '',
};

const isInt = (s: string) => /^\d+$/.test(s.trim());

/** Client-side mirror of the server rules (SRS FR-COM-05: required items block the next step). */
export function validateStep(step: number, f: Form, year: number): FieldErrors {
  const e: FieldErrors = {};
  if (step === 1) {
    if (!f.department) e.department = '학과를 선택해 주세요.';
    if (!isInt(f.admissionYear)) e.admissionYear = '입학년도를 숫자로 입력해 주세요.';
    else if (Number(f.admissionYear) > year || Number(f.admissionYear) < 2000)
      e.admissionYear = `2000~${year} 사이로 입력해 주세요.`;
    if (f.age.trim() && (!isInt(f.age) || Number(f.age) < 15 || Number(f.age) > 100))
      e.age = '15~100 사이로 입력해 주세요.';
  }
  if (step === 2) {
    if (!f.residence) e.residence = '거주 형태를 선택해 주세요.';
    if (f.residence === 'commute' && f.commuteMinutes.trim()) {
      if (!isInt(f.commuteMinutes) || Number(f.commuteMinutes) > 180)
        e.commuteMinutes = '0~180분 사이로 입력해 주세요.';
    }
  }
  if (step === 3 && f.interests.length < 1) e.interests = '관심 분야를 1개 이상 골라 주세요.';
  if (step === 4 && f.goalText.length > 100) e.goalText = '100자 이내로 써 주세요.';
  return e;
}

export const studentTypeOf = (admissionYear: number, year: number): 'freshman' | 'enrolled' =>
  admissionYear >= year ? 'freshman' : 'enrolled';

const num = (s: string) => (s.trim() === '' ? null : Number(s));

/** Draft/complete payload from form state. */
export function toAnswers(f: Form) {
  return {
    department: f.department || null,
    admissionYear: num(f.admissionYear),
    age: num(f.age),
    gender: f.gender || null,
    residence: f.residence || null,
    commuteMinutes: f.residence === 'commute' ? num(f.commuteMinutes) : null,
    hobbies: f.hobbies,
    interests: f.interests,
    goals: f.goals,
    goalText: f.goalText.trim() || null,
  };
}

export const toggle = (list: string[], id: string) =>
  list.includes(id) ? list.filter((x) => x !== id) : [...list, id];
