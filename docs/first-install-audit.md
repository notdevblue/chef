# First-install audit

The [first-dispatch checklist](install.md#first-dispatch) incorporates the 2026-12-06 audit of Chef 0.14.6 and follow-up validation on 0.14.9.

On macOS, clean Claude, Codex, and Grok installs and updates matched the published tree. Each created a slot from the public example and dispatched a named researcher that returned the correct file value. A separate managed mission collected one research result per service. Codex was checked before and after hook trust.

The audit found missing Codex role registration, conflicting Grok install paths, a macOS process cleanup issue, and unattended prompts for writing project-local adapters. The install guide now covers host trust, explicit role registration, active-path checks, and the private registry fallback. It distinguishes readiness from a completed dispatch.

The 0.14.9 checks did not exercise live accounts on Linux or Windows, every account routing combination, or a full implementation and independent review. CI exercised the OS/Python matrix, with 414 collected tests above the 300-case budget. See the [baseline CI](https://github.com/notdevblue/chef/actions/runs/47500582110) and [follow-up CI](https://github.com/notdevblue/chef/actions/runs/47609721131).
