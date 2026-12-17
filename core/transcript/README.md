# Transcript Module

Versioned transcript state management (Slice 2).

## Responsibilities

- Transcript data model (core truth)
- Edit operations (INSERT, DELETE, REPLACE)
- Undo/redo functionality
- Version management
- Safe state mutation

## What This Module Does NOT Do

❌ No STT
❌ No post-processing
❌ No agents
❌ No voice commands
❌ No REST APIs
❌ No database decisions yet

## Design Principle

**TranscriptService is the only place allowed to mutate transcript state.**
Agents, APIs, and UI cannot bypass this.

This is pure domain logic.

## Key Rules

- Segments are immutable (frozen dataclasses)
- Transcript is versioned (every edit increments version)
- Time alignment is preserved (start_time/end_time never corrupted)
- No text blobs allowed (always structured as segments)

This alone prevents 90% of editing bugs.
