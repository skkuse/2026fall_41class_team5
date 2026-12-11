import { describe, expect, it } from 'vitest';
import { parseCourseLink } from './ReviewSheet';

describe('parseCourseLink', () => {
  it('reads plan and section ids', () => {
    expect(parseCourseLink('/timetable?plans=267&course=8022092')).toEqual({
      timetableId: 267,
      courseId: '8022092',
    });
  });
  it('ignores other links', () => {
    expect(parseCourseLink('/timetable?plans=1,2')).toBeNull();
    expect(parseCourseLink('/clubs?plans=1&course=2')).toBeNull();
  });
});
