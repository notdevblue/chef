# Reading-state conflicts preserve the reader's draft

The record now uses an expected revision for reading-state writes. On conflict, the service leaves stored state unchanged and the UI retains the pending choice. This does not apply to title edits or synchronization.

See the [design example](design-confirm.md) for the full contract. A real decision record links its generated answer history separately.
