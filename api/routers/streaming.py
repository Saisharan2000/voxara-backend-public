"""
WebSocket streaming router.

Handles authenticated real-time transcription via WebSocket.
Integrates:
- JWT authentication (token sent in first init message body, not URL)
- PersistentSessionManager
- Slice 8 WebSocket handler
"""

import json
import logging
from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from api.websocket_auth import authenticate_websocket, reject_websocket, WebSocketAuthError

logger = logging.getLogger(__name__)
from api.dependencies import get_persistent_session_manager
from streaming.websocket import websocket_handler
from api.entitlements.feature_gate import gate_feature
from api.entitlements.models import FeatureId, EnforcementSurface
from fastapi import HTTPException


router = APIRouter()

# Use the shared singleton so adapters see the same session ownership map
_persistent_session_manager = get_persistent_session_manager()


@router.websocket("/ws/transcribe")
async def websocket_transcribe_endpoint(
    websocket: WebSocket,
):
    """
    WebSocket endpoint for authenticated real-time transcription.

    Flow:
        1. Accept WebSocket connection
        2. Read first message (init) containing session_id + token
        3. Authenticate via JWT (extract user_id)
        4. Create persistent session (DB-backed) and reply with pong
        5. Delegate to Slice 8 transport handler
        6. Close session on disconnect

    Authentication:
        - JWT passed in first message body: {type:"init", session_id:"...", token:"..."}
        - Token is never in the URL (avoids proxy/server log exposure)
        - Validates with Supabase auth

    Session Lifecycle:
        - Creates session owned by user_id
        - Persists to database
        - Closes cleanly on disconnect

    Security:
        - Session tied to user_id
        - Ownership validated throughout
        - Token never logged
    """
    user_id = None
    session_id = None

    try:
        # 1️⃣ Accept WebSocket so we can receive the init message
        await websocket.accept()

        # 2️⃣ Read first message -- must be an init frame with token + session_id
        try:
            raw = await websocket.receive_text()
            msg = json.loads(raw)
        except Exception:
            await websocket.close(code=4000, reason="Invalid init message")
            return

        if msg.get("type", "").lower() != "init":
            await websocket.close(code=4001, reason="Expected init message first")
            return

        token = msg.get("token", "")
        client_session_id = msg.get("session_id", "")
        # 'wav' = iOS LinearPCM recording; 'aac' = Android AAC_ADTS recording.
        # Default 'wav' so older clients without this field still work.
        audio_format = msg.get("audio_format", "wav")

        # 3️⃣ Authenticate
        try:
            user_id = await authenticate_websocket(token)
        except WebSocketAuthError as e:
            logger.warning("WS auth failed: %s", e)
            await websocket.close(code=4003, reason="Authentication failed")
            return

        # 3b️⃣ Feature gate — REALTIME_STREAMING requires Starter+
        try:
            gate_feature(user_id, FeatureId.REALTIME_STREAMING, EnforcementSurface.WEBSOCKET)
            logger.info(f"[WS_GATE] REALTIME_STREAMING granted for user {user_id}")
        except HTTPException as e:
            logger.warning(f"[WS_GATE] REALTIME_STREAMING DENIED for user {user_id}: {e.detail}")
            await websocket.close(code=4003, reason=f"Access denied: {e.detail.get('reason_code', 'plan_limit')}")
            return

        # 4️⃣ Create persistent session for this user
        #    If the client provided a session_id from a prior REST call, use it;
        #    otherwise let the manager create a fresh one.
        if client_session_id:
            # Register the externally-created session in the manager
            try:
                _persistent_session_manager.get_session(client_session_id)
                session_id = client_session_id
            except Exception:
                # Session doesn't exist yet -- create a new one
                session_state = _persistent_session_manager.create_session(user_id)
                session_id = session_state.session_id
        else:
            session_state = _persistent_session_manager.create_session(user_id)
            session_id = session_state.session_id

        # 5️⃣ Send pong to move client AUTHENTICATING -> CONNECTED
        await websocket.send_text(json.dumps({"type": "pong"}))

        # 6️⃣ Delegate to Slice 8 transport handler (connection already accepted)
        await websocket_handler(websocket, session_id, already_accepted=True, audio_format=audio_format)

    except WebSocketDisconnect:
        # Normal disconnection
        pass

    except Exception as e:
        logger.error("Unexpected WS error (conn=%s session=%s): %s", id(websocket), session_id, e)

    finally:
        # 7️⃣ Clean session closure
        if session_id:
            try:
                _persistent_session_manager.close_session(session_id, user_id)
            except Exception as e:
                logger.warning("Session cleanup error for %s: %s", session_id, e)
