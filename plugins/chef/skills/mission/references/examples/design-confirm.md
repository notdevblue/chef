# How should reading-state updates handle conflicts?

**Recommended — Reject a stale revision and keep the reader's draft.** The reader can compare against the latest value before retrying.

| BookEntry field | Type | Constraint |
| --- | --- | --- |
| Id | int64 | Positive primary key |
| ReadingState | enum | Planned, Reading, Finished |
| Revision | int32 | Starts at 1 and increases after each successful write |

Update state and revision atomically. Require `EntryId`, `ExpectedRevision`, and `ReadingState`. Return the new revision on success or a conflict without writing. This approval covers reading-state changes only.
