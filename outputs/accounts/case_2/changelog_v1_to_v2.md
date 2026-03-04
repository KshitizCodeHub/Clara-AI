# Changelog: v1 → v2

**Account:** case_2
**Generated:** 2026-03-04T18:07:34.806148

## Summary
- **Total Changes:** 4
- **Fields Added:** 0
- **Fields Modified:** 4
- **Fields Removed:** 0
- **Unknowns Resolved:** 2
- **New Unknowns:** 0

## Detailed Changes

### `emergency_keywords`
- **Type:** modified
- **Source:** onboarding
- **Old Value:** ["leak", "emergency", "fire", "sprinkler leak"]
- **New Value:** ["leak", "emergency", "fire", "water flowing", "sprinkler leak", "alarm triggered", "trouble signal"]
- **Reason:** Added: ['alarm triggered', 'trouble signal', 'water flowing'], Removed: []

### `transfer_numbers`
- **Type:** modified
- **Source:** onboarding
- **Old Value:** {}
- **New Value:** {"primary": "206-555-0100", "emergency": "206-555-0199"}

### `integration_constraints`
- **Type:** modified
- **Source:** onboarding
- **Old Value:** ["never create sprinkler jobs in servicetrade"]
- **New Value:** ["never create sprinkler jobs in servicetrade", "servicetrade constraints - confirm?\n\nclient: correct"]
- **Reason:** Added: ['servicetrade constraints - confirm?\n\nclient: correct']

### `special_instructions`
- **Type:** modified
- **Source:** onboarding
- **Old Value:** ["important - never create sprinkler jobs in servicetrade", "never create sprinkler jobs in servicetrade"]
- **New Value:** ["important - never create sprinkler jobs in servicetrade", "never create sprinkler jobs in servicetrade", "make sure to ask what type - sprinkler, alarm, extinguisher, or hood", "also kitchen hood suppression system activation"]

## Resolved Unknowns

- ✅ No transfer numbers identified - need to confirm during onboarding
- ✅ No contact information found in transcript

