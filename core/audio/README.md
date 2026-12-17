# Audio Module

Audio validation and normalization (Slice 1).

## Responsibilities

- Audio validation (format, duration, sample rate)
- Audio metadata extraction
- Audio input normalization

## What This Module Does NOT Do

❌ Does NOT read transcript
❌ Does NOT call STT
❌ Does NOT store anything permanently
❌ Does NOT decode full audio into memory

## Design Principle

Audio service provides a validated reference to audio files, nothing more.
