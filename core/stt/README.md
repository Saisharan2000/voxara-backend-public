# Speech-to-Text Module

Stateless STT engine wrapper (Slice 1).

## Responsibilities

- Audio → raw text transcription
- Minimal provider wrapping (Nova2)
- Timing measurement

## What This Module Does NOT Do

❌ No retry logic
❌ No phonetics
❌ No formatting
❌ No post-processing
❌ No state management
❌ No caching

## Design Principle

STT does ONE thing: audio → raw text. Everything else belongs downstream.
