# Post-Processing Module

Deterministic text normalization and correction (Slice 1).

## Responsibilities

- Whitespace normalization
- Number normalization
- Punctuation fixes
- Language-specific corrections (deterministic)

## What This Module Does NOT Do

❌ No file I/O
❌ No learning
❌ No datasets at runtime
❌ No randomness
❌ No API calls

## Design Principle

Pure functions: Input → Output. This makes accuracy work:
- Auditable
- Testable
- Measurable
- Reusable

## Future

Unused datasets later become tests for this module — not runtime inputs.
