"""
Test message protocol types (STEP 1).

Validates:
- Round-trip serialization
- Invalid message type rejection
- Missing field rejection
- Determinism
- Immutability
"""

import pytest
from streaming.message_types import (
    MessageType,
    AudioChunkMessage,
    EndOfUtteranceMessage,
    CommandMessage,
    PingMessage,
    PartialTranscriptMessage,
    FinalTranscriptMessage,
    EditResultMessage,
    ErrorMessage,
)


# ============================================================
# Round-Trip Serialization Tests
# ============================================================

def test_audio_chunk_round_trip():
    """Test AudioChunkMessage serialization round-trip."""
    msg = AudioChunkMessage(
        type=MessageType.AUDIO_CHUNK,
        data="YWJjZGVm",  # base64
        seq=42
    )
    
    data = msg.to_dict()
    restored = AudioChunkMessage.from_dict(data)
    
    assert restored == msg
    assert restored.type == MessageType.AUDIO_CHUNK
    assert restored.data == "YWJjZGVm"
    assert restored.seq == 42


def test_end_of_utterance_round_trip():
    """Test EndOfUtteranceMessage serialization round-trip."""
    msg = EndOfUtteranceMessage(type=MessageType.END_OF_UTTERANCE)
    
    data = msg.to_dict()
    restored = EndOfUtteranceMessage.from_dict(data)
    
    assert restored == msg
    assert restored.type == MessageType.END_OF_UTTERANCE


def test_command_round_trip():
    """Test CommandMessage serialization round-trip."""
    msg = CommandMessage(
        type=MessageType.COMMAND,
        text="delete last sentence"
    )
    
    data = msg.to_dict()
    restored = CommandMessage.from_dict(data)
    
    assert restored == msg
    assert restored.type == MessageType.COMMAND
    assert restored.text == "delete last sentence"


def test_ping_round_trip():
    """Test PingMessage serialization round-trip."""
    msg = PingMessage(type=MessageType.PING)
    
    data = msg.to_dict()
    restored = PingMessage.from_dict(data)
    
    assert restored == msg
    assert restored.type == MessageType.PING


def test_partial_transcript_round_trip():
    """Test PartialTranscriptMessage serialization round-trip."""
    msg = PartialTranscriptMessage(
        type=MessageType.PARTIAL_TRANSCRIPT,
        text="hello wor"
    )
    
    data = msg.to_dict()
    restored = PartialTranscriptMessage.from_dict(data)
    
    assert restored == msg
    assert restored.type == MessageType.PARTIAL_TRANSCRIPT
    assert restored.text == "hello wor"


def test_final_transcript_round_trip():
    """Test FinalTranscriptMessage serialization round-trip."""
    msg = FinalTranscriptMessage(
        type=MessageType.FINAL_TRANSCRIPT,
        text="hello world",
        version=3
    )
    
    data = msg.to_dict()
    restored = FinalTranscriptMessage.from_dict(data)
    
    assert restored == msg
    assert restored.type == MessageType.FINAL_TRANSCRIPT
    assert restored.text == "hello world"
    assert restored.version == 3


def test_final_transcript_round_trip_null_version():
    """Test FinalTranscriptMessage with None version."""
    msg = FinalTranscriptMessage(
        type=MessageType.FINAL_TRANSCRIPT,
        text="hello world",
        version=None
    )
    
    data = msg.to_dict()
    restored = FinalTranscriptMessage.from_dict(data)
    
    assert restored == msg
    assert restored.version is None


def test_edit_result_round_trip():
    """Test EditResultMessage serialization round-trip."""
    msg = EditResultMessage(
        type=MessageType.EDIT_RESULT,
        status="success",
        version=4,
        message="Edit applied"
    )
    
    data = msg.to_dict()
    restored = EditResultMessage.from_dict(data)
    
    assert restored == msg
    assert restored.type == MessageType.EDIT_RESULT
    assert restored.status == "success"
    assert restored.version == 4
    assert restored.message == "Edit applied"


def test_edit_result_round_trip_nulls():
    """Test EditResultMessage with None values."""
    msg = EditResultMessage(
        type=MessageType.EDIT_RESULT,
        status="noop",
        version=None,
        message=None
    )
    
    data = msg.to_dict()
    restored = EditResultMessage.from_dict(data)
    
    assert restored == msg
    assert restored.version is None
    assert restored.message is None


def test_error_round_trip():
    """Test ErrorMessage serialization round-trip."""
    msg = ErrorMessage(
        type=MessageType.ERROR,
        message="Session closed"
    )
    
    data = msg.to_dict()
    restored = ErrorMessage.from_dict(data)
    
    assert restored == msg
    assert restored.type == MessageType.ERROR
    assert restored.message == "Session closed"




# ============================================================
# Invalid Message Type Rejection
# ============================================================

def test_invalid_message_type_rejected():
    """Test that unknown message type raises ValueError."""
    with pytest.raises(ValueError):
        AudioChunkMessage.from_dict({
            "type": "INVALID_TYPE",
            "data": "abc",
            "seq": 1
        })


def test_invalid_enum_value_rejected():
    """Test that invalid enum value raises ValueError."""
    with pytest.raises(ValueError):
        CommandMessage.from_dict({
            "type": "NOT_A_MESSAGE_TYPE",
            "text": "test"
        })


# ============================================================
# Missing Required Fields Rejection
# ============================================================

def test_audio_chunk_missing_type():
    """Test AudioChunkMessage rejects missing type."""
    with pytest.raises(ValueError, match="Missing required field: type"):
        AudioChunkMessage.from_dict({
            "data": "abc",
            "seq": 1
        })


def test_audio_chunk_missing_data():
    """Test AudioChunkMessage rejects missing data."""
    with pytest.raises(ValueError, match="Missing required field: data"):
        AudioChunkMessage.from_dict({
            "type": "AUDIO_CHUNK",
            "seq": 1
        })


def test_audio_chunk_missing_seq():
    """Test AudioChunkMessage rejects missing seq."""
    with pytest.raises(ValueError, match="Missing required field: seq"):
        AudioChunkMessage.from_dict({
            "type": "AUDIO_CHUNK",
            "data": "abc"
        })


def test_command_missing_text():
    """Test CommandMessage rejects missing text."""
    with pytest.raises(ValueError, match="Missing required field: text"):
        CommandMessage.from_dict({
            "type": "COMMAND"
        })


def test_final_transcript_missing_text():
    """Test FinalTranscriptMessage rejects missing text."""
    with pytest.raises(ValueError, match="Missing required field: text"):
        FinalTranscriptMessage.from_dict({
            "type": "FINAL_TRANSCRIPT",
            "version": 3
        })


def test_final_transcript_missing_version():
    """Test FinalTranscriptMessage rejects missing version."""
    with pytest.raises(ValueError, match="Missing required field: version"):
        FinalTranscriptMessage.from_dict({
            "type": "FINAL_TRANSCRIPT",
            "text": "hello"
        })


def test_edit_result_missing_status():
    """Test EditResultMessage rejects missing status."""
    with pytest.raises(ValueError, match="Missing required field: status"):
        EditResultMessage.from_dict({
            "type": "EDIT_RESULT",
            "version": 3,
            "message": "test"
        })


def test_error_missing_message():
    """Test ErrorMessage rejects missing message."""
    with pytest.raises(ValueError, match="Missing required field: message"):
        ErrorMessage.from_dict({
            "type": "ERROR"
        })


# ============================================================
# Determinism Tests
# ============================================================

def test_determinism_same_input_same_object():
    """Test that same input dict produces equal objects."""
    data = {
        "type": "COMMAND",
        "text": "delete last"
    }
    
    msg1 = CommandMessage.from_dict(data)
    msg2 = CommandMessage.from_dict(data)
    
    assert msg1 == msg2
    assert msg1.text == msg2.text


def test_determinism_serialization_idempotent():
    """Test that serialization is idempotent."""
    msg = EditResultMessage(
        type=MessageType.EDIT_RESULT,
        status="success",
        version=5,
        message="Done"
    )
    
    data1 = msg.to_dict()
    data2 = msg.to_dict()
    
    assert data1 == data2


def test_determinism_round_trip_multiple_times():
    """Test that multiple round-trips produce same result."""
    original = AudioChunkMessage(
        type=MessageType.AUDIO_CHUNK,
        data="test_data",
        seq=100
    )
    
    # Round-trip 3 times
    msg1 = AudioChunkMessage.from_dict(original.to_dict())
    msg2 = AudioChunkMessage.from_dict(msg1.to_dict())
    msg3 = AudioChunkMessage.from_dict(msg2.to_dict())
    
    assert original == msg1 == msg2 == msg3


# ============================================================
# Immutability Tests
# ============================================================

def test_immutability_audio_chunk():
    """Test that AudioChunkMessage is immutable."""
    msg = AudioChunkMessage(
        type=MessageType.AUDIO_CHUNK,
        data="test",
        seq=1
    )
    
    with pytest.raises(Exception):  # FrozenInstanceError or AttributeError
        msg.seq = 2


def test_immutability_command():
    """Test that CommandMessage is immutable."""
    msg = CommandMessage(
        type=MessageType.COMMAND,
        text="original"
    )
    
    with pytest.raises(Exception):  # FrozenInstanceError or AttributeError
        msg.text = "modified"


def test_immutability_final_transcript():
    """Test that FinalTranscriptMessage is immutable."""
    msg = FinalTranscriptMessage(
        type=MessageType.FINAL_TRANSCRIPT,
        text="test",
        version=1
    )
    
    with pytest.raises(Exception):  # FrozenInstanceError or AttributeError
        msg.version = 2


def test_immutability_edit_result():
    """Test that EditResultMessage is immutable."""
    msg = EditResultMessage(
        type=MessageType.EDIT_RESULT,
        status="success",
        version=3,
        message="test"
    )
    
    with pytest.raises(Exception):  # FrozenInstanceError or AttributeError
        msg.status = "rejected"


# ============================================================
# MessageType Enum Tests
# ============================================================

def test_message_type_enum_values():
    """Test that MessageType enum has expected values."""
    assert MessageType.AUDIO_CHUNK.value == "AUDIO_CHUNK"
    assert MessageType.END_OF_UTTERANCE.value == "END_OF_UTTERANCE"
    assert MessageType.COMMAND.value == "COMMAND"
    assert MessageType.PING.value == "PING"
    assert MessageType.PARTIAL_TRANSCRIPT.value == "PARTIAL_TRANSCRIPT"
    assert MessageType.FINAL_TRANSCRIPT.value == "FINAL_TRANSCRIPT"
    assert MessageType.EDIT_RESULT.value == "EDIT_RESULT"
    assert MessageType.ERROR.value == "ERROR"


def test_message_type_enum_from_string():
    """Test that MessageType can be constructed from string."""
    assert MessageType("COMMAND") == MessageType.COMMAND
    assert MessageType("ERROR") == MessageType.ERROR
