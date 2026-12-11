// Friendly aliases over the GENERATED contract types. Never hand-write API shapes.
// Regenerate: `npm run gen:types` (after P1 updates contracts/openapi.json).
import type { components } from './api-types.gen';

type S = components['schemas'];

export type BriefingCard = S['BriefingCard'];
export type BriefingToday = S['BriefingToday'];
export type GuideCardSummary = S['GuideCardSummary'];
export type GuideCardDetail = S['GuideCardDetail'];
export type GuideCategories = S['GuideCategories'];
export type GuideCardList = S['GuideCardList'];
export type Checklist = S['Checklist'];
export type ChecklistItem = S['ChecklistItem'];
export type ChecklistUpdateResponse = S['ChecklistUpdateResponse'];
export type Source = S['Source'];
export type Department = S['Department'];
export type RatingResponse = S['RatingResponse'];
export type ChatPinResponse = S['ChatPinResponse'];
export type ActivityCard = S['ActivityCard'];
export type ActivityRecommendations = S['ActivityRecommendations'];
export type TimetableRequest = S['TimetableRequest'];
export type TimetableResponse = S['TimetableResponse'];
export type TimetablePlan = S['TimetablePlan'];
export type Profile = S['Profile'];
export type UserMe = S['UserMe'];
export type Health = S['Health'];

export type StatusEvent = S['StatusEvent'];
export type DeltaEvent = S['DeltaEvent'];
export type DoneEvent = S['DoneEvent'];
export type ErrorEvent = S['ErrorEvent'];
export type ChatEvent =
  | { event: 'status'; data: StatusEvent }
  | { event: 'delta'; data: DeltaEvent }
  | { event: 'reset'; data: Record<string, never> }
  | { event: 'done'; data: DoneEvent }
  | { event: 'error'; data: ErrorEvent };
