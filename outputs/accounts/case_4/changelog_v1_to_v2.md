# Changelog: v1 → v2

**Account:** case_4
**Generated:** 2026-03-04T18:07:36.039933

## Summary
- **Total Changes:** 5
- **Fields Added:** 0
- **Fields Modified:** 5
- **Fields Removed:** 0
- **Unknowns Resolved:** 2
- **New Unknowns:** 0

## Detailed Changes

### `company_name`
- **Type:** modified
- **Source:** onboarding
- **Old Value:** "sprinkler leaks"
- **New Value:** "important"
- **Reason:** Updated from onboarding

### `emergency_keywords`
- **Type:** modified
- **Source:** onboarding
- **Old Value:** ["leak", "emergency", "fire", "tamper alarm", "sprinkler leak", "trouble signal"]
- **New Value:** ["leak", "emergency", "fire", "urgent", "water flowing", "tamper alarm", "sprinkler leak", "trouble signal"]
- **Reason:** Added: ['urgent', 'water flowing'], Removed: []

### `transfer_numbers`
- **Type:** modified
- **Source:** onboarding
- **Old Value:** {}
- **New Value:** {"primary": "212-555-0100", "emergency": "212-555-0160"}

### `integration_constraints`
- **Type:** modified
- **Source:** onboarding
- **Old Value:** []
- **New Value:** ["never create monitoring-only tickets in servicetrade - those go to our monitoring department separately", "servicetrade rules?\n\nclient: create inspection and repair jobs in servicetrade"]
- **Reason:** Added: ['never create monitoring-only tickets in servicetrade - those go to our monitoring department separately', 'servicetrade rules?\n\nclient: create inspection and repair jobs in servicetrade']

### `special_instructions`
- **Type:** modified
- **Source:** onboarding
- **Old Value:** ["also do backflow testing and fire watch services", "also get calls from property managers about compliance issues"]
- **New Value:** ["also do backflow testing and fire watch services", "also get calls from property managers about compliance issues", "never create monitoring-only tickets in servicetrade - those go to our monitoring department separately"]

## Resolved Unknowns

- ✅ No transfer numbers identified - need to confirm during onboarding
- ✅ No contact information found in transcript

