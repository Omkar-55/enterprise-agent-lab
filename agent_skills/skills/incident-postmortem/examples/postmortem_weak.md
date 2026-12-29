# Incident report

## Summary
Payments went down because the developer carelessly changed the pool size. This was human error.

## Timeline
Deploy, then errors, then rollback.

## Root cause
The engineer failed to test the change.

## Action items
| Action | Owner | Due | Type |
|---|---|---|---|
| Be more careful with config | Team | soon | prevent |
| Improve monitoring | TBD | | detect |
