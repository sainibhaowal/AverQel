# Quiet Hours UI (`components/settings/quiet-hours`)

Modular, AverQel-native controls for user-local quiet hours and urgent alert break-through,
rendered inside `/dashboard/settings/notifications`.

## Files

| File | Responsibility |
| --- | --- |
| `index.ts` | Barrel export (`QuietHoursCard`, subcomponents, `formatHour`, types). |
| `types.ts` | `QuietHoursStatus` and `QuietHoursValue` TypeScript types. |
| `time-utils.ts` | Hour formatting, IANA local clock lookup, active-window check, timeline segment math, and option constants. |
| `QuietHoursTimeline.tsx` | Noon → Midnight → Noon 24-hour bar with live local-time marker. |
| `QuietHoursToggleRow.tsx` | Reusable accessible `role="switch"` setting row. |
| `QuietHoursCard.tsx` | Composes header status pill, master toggle, timeline, hour/timezone controls, and urgent break-through row. |

## Related backend & docs

- Backend service: [`backend/app/notifications/services/quiet_hours.py`](../../../../backend/app/notifications/services/quiet_hours.py)
- API routes: `/api/v1/notifications/preferences`
- Documentation: [`backend/docs/platform/05-feedback-support-notifications.md`](../../../../backend/docs/platform/05-feedback-support-notifications.md)
