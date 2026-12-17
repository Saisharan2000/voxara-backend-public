"""
SES Email Service — P1-A1-015

Sends transactional emails via AWS SES (boto3).
Used for feedback confirmation, status updates, and system notifications.
"""

import logging
import os
from typing import Optional

import boto3
from botocore.exceptions import ClientError

logger = logging.getLogger(__name__)

SES_REGION = os.getenv("SES_REGION", "ap-south-1")
SES_FROM_EMAIL = os.getenv("SES_FROM_EMAIL", "noreply@voxara.store")
SES_FROM_NAME = os.getenv("SES_FROM_NAME", "Voxara")

_ses_client = None


def _get_ses_client():
    global _ses_client
    if _ses_client is None:
        _ses_client = boto3.client(
            "ses",
            region_name=SES_REGION,
            aws_access_key_id=os.getenv("AWS_ACCESS_KEY_ID"),
            aws_secret_access_key=os.getenv("AWS_SECRET_ACCESS_KEY"),
        )
    return _ses_client


def send_email(
    to_email: str,
    subject: str,
    body_html: str,
    body_text: Optional[str] = None,
) -> Optional[str]:
    """
    Send a transactional email via SES.

    Returns the SES MessageId on success, None on failure.
    Failures are logged but never raised — email is best-effort.
    """
    client = _get_ses_client()
    source = f"{SES_FROM_NAME} <{SES_FROM_EMAIL}>"

    message_body = {"Html": {"Charset": "UTF-8", "Data": body_html}}
    if body_text:
        message_body["Text"] = {"Charset": "UTF-8", "Data": body_text}

    try:
        resp = client.send_email(
            Source=source,
            Destination={"ToAddresses": [to_email]},
            Message={
                "Subject": {"Charset": "UTF-8", "Data": subject},
                "Body": message_body,
            },
        )
        message_id = resp.get("MessageId")
        logger.info("[SES] Sent email to=%s subject='%s' id=%s", to_email, subject, message_id)
        return message_id
    except ClientError as exc:
        logger.error("[SES] Failed to send email to=%s: %s", to_email, exc)
        return None


# ============================================================================
# FEEDBACK EMAIL TEMPLATES
# ============================================================================

def send_feedback_confirmation(to_email: str, feedback_type: str, subject: Optional[str] = None) -> Optional[str]:
    """Send confirmation email when user submits feedback."""
    display_subject = subject or feedback_type.replace("_", " ").title()

    html = f"""
    <div style="font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif; max-width: 560px; margin: 0 auto; padding: 24px;">
        <h2 style="color: #1a1a2e; margin-bottom: 16px;">We received your feedback</h2>
        <p style="color: #444; line-height: 1.6;">
            Thanks for reaching out. Your <strong>{feedback_type}</strong> report
            {f'— "<em>{display_subject}</em>" —' if subject else ''}
            has been logged and our team will review it.
        </p>
        <p style="color: #444; line-height: 1.6;">
            We'll email you when there's an update on your report.
        </p>
        <hr style="border: none; border-top: 1px solid #eee; margin: 24px 0;">
        <p style="color: #999; font-size: 13px;">
            Voxara — Your voice, your knowledge, your privacy.
        </p>
    </div>
    """
    text = (
        f"We received your {feedback_type} report"
        f"{f' — {display_subject}' if subject else ''}.\n\n"
        "Our team will review it and email you when there's an update.\n\n"
        "— Voxara"
    )
    return send_email(to_email, "Voxara: We received your feedback", html, text)


def send_feedback_status_update(
    to_email: str,
    feedback_type: str,
    new_status: str,
    admin_note: Optional[str] = None,
    subject: Optional[str] = None,
) -> Optional[str]:
    """Send email when feedback status changes (in_progress, resolved, closed)."""
    status_labels = {
        "in_progress": "Being reviewed",
        "resolved": "Resolved",
        "closed": "Closed",
    }
    status_label = status_labels.get(new_status, new_status.replace("_", " ").title())
    display_subject = subject or feedback_type.replace("_", " ").title()

    note_block = ""
    note_text = ""
    if admin_note:
        note_block = f"""
        <div style="background: #f5f5f5; border-left: 3px solid #1a1a2e; padding: 12px 16px; margin: 16px 0;">
            <p style="color: #444; margin: 0; line-height: 1.6;">{admin_note}</p>
        </div>
        """
        note_text = f"\n\nNote from our team:\n{admin_note}\n"

    html = f"""
    <div style="font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif; max-width: 560px; margin: 0 auto; padding: 24px;">
        <h2 style="color: #1a1a2e; margin-bottom: 16px;">Update on your feedback</h2>
        <p style="color: #444; line-height: 1.6;">
            Your <strong>{feedback_type}</strong> report
            {f'— "<em>{display_subject}</em>" —' if subject else ''}
            has been updated to: <strong>{status_label}</strong>
        </p>
        {note_block}
        <p style="color: #444; line-height: 1.6;">
            Thank you for helping us improve Voxara.
        </p>
        <hr style="border: none; border-top: 1px solid #eee; margin: 24px 0;">
        <p style="color: #999; font-size: 13px;">
            Voxara — Your voice, your knowledge, your privacy.
        </p>
    </div>
    """
    text = (
        f"Your {feedback_type} report"
        f"{f' — {display_subject}' if subject else ''}"
        f" has been updated to: {status_label}"
        f"{note_text}\n\n"
        "Thank you for helping us improve Voxara.\n\n"
        "— Voxara"
    )
    return send_email(to_email, f"Voxara: Your feedback is now {status_label}", html, text)
