"""
Message type contracts for Slice 8.

PURE DATA ONLY. No business logic. No session handling.
"""

from enum import Enum
from dataclasses import dataclass, asdict
from typing import Optional


class MessageType(str, Enum):
    """WebSocket message types (FROZEN)."""
    # Client → Server
    AUDIO_CHUNK = "AUDIO_CHUNK"
    END_OF_UTTERANCE = "END_OF_UTTERANCE"
    COMMAND = "COMMAND"
    PING = "PING"
    
    # Server → Client
    PARTIAL_TRANSCRIPT = "PARTIAL_TRANSCRIPT"
    FINAL_TRANSCRIPT = "FINAL_TRANSCRIPT"
    EDIT_RESULT = "EDIT_RESULT"
    ERROR = "ERROR"
    PONG = "PONG"


# ============================================================
# Client → Server Messages
# ============================================================

@dataclass(frozen=True)
class AudioChunkMessage:
    """
    Audio chunk from client.
    
    Fields:
        type: Message type identifier
        data: Base64-encoded audio bytes
        seq: Sequence number for ordering
    """
    type: MessageType
    data: str  # base64-encoded
    seq: int
    
    def to_dict(self) -> dict:
        """Serialize to dict."""
        return {
            "type": self.type.value,
            "data": self.data,
            "seq": self.seq
        }
    
    @staticmethod
    def from_dict(data: dict) -> "AudioChunkMessage":
        """Deserialize from dict."""
        if "type" not in data:
            raise ValueError("Missing required field: type")
        if "data" not in data:
            raise ValueError("Missing required field: data")
        if "seq" not in data:
            raise ValueError("Missing required field: seq")
        
        return AudioChunkMessage(
            type=MessageType(data["type"]),
            data=data["data"],
            seq=int(data["seq"])
        )


@dataclass(frozen=True)
class EndOfUtteranceMessage:
    """
    Signal end of utterance (VAD).
    
    Fields:
        type: Message type identifier
    """
    type: MessageType
    
    def to_dict(self) -> dict:
        """Serialize to dict."""
        return {"type": self.type.value}
    
    @staticmethod
    def from_dict(data: dict) -> "EndOfUtteranceMessage":
        """Deserialize from dict."""
        if "type" not in data:
            raise ValueError("Missing required field: type")
        
        return EndOfUtteranceMessage(
            type=MessageType(data["type"])
        )


@dataclass(frozen=True)
class CommandMessage:
    """
    Voice command from client.
    
    Fields:
        type: Message type identifier
        text: Command utterance text
    """
    type: MessageType
    text: str
    
    def to_dict(self) -> dict:
        """Serialize to dict."""
        return {
            "type": self.type.value,
            "text": self.text
        }
    
    @staticmethod
    def from_dict(data: dict) -> "CommandMessage":
        """Deserialize from dict."""
        if "type" not in data:
            raise ValueError("Missing required field: type")
        if "text" not in data:
            raise ValueError("Missing required field: text")
        
        return CommandMessage(
            type=MessageType(data["type"]),
            text=data["text"]
        )


@dataclass(frozen=True)
class PingMessage:
    """
    Keep-alive ping.
    
    Fields:
        type: Message type identifier
    """
    type: MessageType
    
    def to_dict(self) -> dict:
        """Serialize to dict."""
        return {"type": self.type.value}
    
    @staticmethod
    def from_dict(data: dict) -> "PingMessage":
        """Deserialize from dict."""
        if "type" not in data:
            raise ValueError("Missing required field: type")
        
        return PingMessage(
            type=MessageType(data["type"])
        )


@dataclass(frozen=True)
class PongMessage:
    """
    Keep-alive pong response to client.
    
    Fields:
        type: Message type identifier
    """
    type: MessageType = MessageType.PONG

    def to_dict(self) -> dict:
        """Serialize to dict."""
        return {"type": self.type.value}


# ============================================================
# Server → Client Messages
# ============================================================

@dataclass(frozen=True)
class PartialTranscriptMessage:
    """
    Partial (in-progress) transcript.
    
    Fields:
        type: Message type identifier
        text: Current transcript text
    """
    type: MessageType
    text: str
    
    def to_dict(self) -> dict:
        """Serialize to dict."""
        return {
            "type": self.type.value,
            "text": self.text,
            "is_final": False,
        }
    
    @staticmethod
    def from_dict(data: dict) -> "PartialTranscriptMessage":
        """Deserialize from dict."""
        if "type" not in data:
            raise ValueError("Missing required field: type")
        if "text" not in data:
            raise ValueError("Missing required field: text")
        
        return PartialTranscriptMessage(
            type=MessageType(data["type"]),
            text=data["text"]
        )


@dataclass(frozen=True)
class FinalTranscriptMessage:
    """
    Final transcript.
    
    Fields:
        type: Message type identifier
        text: Final transcript text
        version: Transcript version (None if no version)
    """
    type: MessageType
    text: str
    version: Optional[int]
    
    def to_dict(self) -> dict:
        """Serialize to dict."""
        return {
            "type": self.type.value,
            "text": self.text,
            "version": self.version,
            "is_final": True,
        }
    
    @staticmethod
    def from_dict(data: dict) -> "FinalTranscriptMessage":
        """Deserialize from dict."""
        if "type" not in data:
            raise ValueError("Missing required field: type")
        if "text" not in data:
            raise ValueError("Missing required field: text")
        if "version" not in data:
            raise ValueError("Missing required field: version")
        
        return FinalTranscriptMessage(
            type=MessageType(data["type"]),
            text=data["text"],
            version=data["version"] if data["version"] is not None else None
        )


@dataclass(frozen=True)
class EditResultMessage:
    """
    Edit command result.
    
    Fields:
        type: Message type identifier
        status: Result status (success|noop|rejected)
        version: Transcript version (None if not applicable)
        message: Optional message (e.g., rejection reason)
    """
    type: MessageType
    status: str  # "success" | "noop" | "rejected"
    version: Optional[int]
    message: Optional[str]
    
    def to_dict(self) -> dict:
        """Serialize to dict."""
        return {
            "type": self.type.value,
            "status": self.status,
            "version": self.version,
            "message": self.message
        }
    
    @staticmethod
    def from_dict(data: dict) -> "EditResultMessage":
        """Deserialize from dict."""
        if "type" not in data:
            raise ValueError("Missing required field: type")
        if "status" not in data:
            raise ValueError("Missing required field: status")
        if "version" not in data:
            raise ValueError("Missing required field: version")
        if "message" not in data:
            raise ValueError("Missing required field: message")
        
        return EditResultMessage(
            type=MessageType(data["type"]),
            status=data["status"],
            version=data["version"] if data["version"] is not None else None,
            message=data["message"] if data["message"] is not None else None
        )


@dataclass(frozen=True)
class ErrorMessage:
    """
    Error notification.
    
    Fields:
        type: Message type identifier
        code: Machine-readable error code (e.g. INSUFFICIENT_CREDITS, ACCOUNT_SETUP_REQUIRED)
        message: Human-readable error description
    """
    type: MessageType
    message: str
    code: str = "UNKNOWN"
    
    def to_dict(self) -> dict:
        """Serialize to dict."""
        return {
            "type": self.type.value,
            "code": self.code,
            "message": self.message
        }
    
    @staticmethod
    def from_dict(data: dict) -> "ErrorMessage":
        """Deserialize from dict."""
        if "type" not in data:
            raise ValueError("Missing required field: type")
        if "message" not in data:
            raise ValueError("Missing required field: message")
        
        return ErrorMessage(
            type=MessageType(data["type"]),
            message=data["message"]
        )
