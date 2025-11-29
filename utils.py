"""
Utility functions for email processing
Conversation detection, thread grouping, etc.
"""

import logging
import re
from typing import Optional, Dict, Any, List
from datetime import datetime
from email.utils import parsedate_to_datetime
from email.header import decode_header

logger = logging.getLogger(__name__)


def decode_mime_header(raw_header: str) -> str:
    """Decode a MIME encoded header (like Subject)."""
    if not raw_header:
        return "(no subject)"
    try:
        parts = decode_header(raw_header)
        decoded_fragments = []
        for text, charset in parts:
            if isinstance(text, bytes):
                try:
                    decoded_fragments.append(text.decode(charset or "utf-8", errors="replace"))
                except LookupError:
                    decoded_fragments.append(text.decode("utf-8", errors="replace"))
            else:
                decoded_fragments.append(str(text))
        return "".join(decoded_fragments)
    except Exception as e:
        logger.warning(f"Error decoding header: {e}")
        return str(raw_header) if raw_header else "(no subject)"


def get_conversation_id(msg: Any, subject: str) -> str:
    """
    Generate or extract conversation ID from email message
    
    Args:
        msg: Email message object
        subject: Decoded subject
    
    Returns:
        Conversation ID string
    """
    # Try to get In-Reply-To or References header
    in_reply_to = msg.get("In-Reply-To", "")
    references = msg.get("References", "")
    
    # Extract Message-ID from In-Reply-To or References
    if in_reply_to:
        # Extract first Message-ID from In-Reply-To
        msg_id_match = re.search(r'<([^>]+)>', in_reply_to)
        if msg_id_match:
            return msg_id_match.group(1)
    
    if references:
        # Extract first Message-ID from References
        msg_id_match = re.search(r'<([^>]+)>', references)
        if msg_id_match:
            return msg_id_match.group(1)
    
    # If no thread info, use normalized subject
    normalized_subject = normalize_subject(subject)
    message_id = msg.get("Message-ID", "")
    
    # Combine normalized subject with first part of Message-ID
    if message_id:
        msg_id_part = message_id.split("@")[0] if "@" in message_id else message_id[:10]
        return f"{normalized_subject}_{msg_id_part}"
    
    return normalized_subject


def normalize_subject(subject: str) -> str:
    """
    Normalize email subject by removing Re:, Fwd:, etc.
    
    Args:
        subject: Original subject
    
    Returns:
        Normalized subject
    """
    if not subject:
        return ""
    
    # Remove common prefixes
    prefixes = ["re:", "fwd:", "fw:", "ré:", "tr:", "vs:"]
    normalized = subject.strip()
    
    while True:
        changed = False
        for prefix in prefixes:
            if normalized.lower().startswith(prefix):
                normalized = normalized[len(prefix):].strip()
                changed = True
                break
        
        if not changed:
            break
    
    # Remove [brackets] at start
    normalized = re.sub(r'^\[.*?\]\s*', '', normalized, flags=re.IGNORECASE)
    
    return normalized.strip()


def extract_participants(msg: Any) -> List[str]:
    """
    Extract all participants from an email (From, To, CC, BCC)
    
    Args:
        msg: Email message object
    
    Returns:
        List of email addresses
    """
    participants = set()
    
    # Extract from headers
    for header in ["From", "To", "Cc", "Bcc"]:
        header_value = msg.get(header, "")
        if header_value:
            # Extract email addresses
            emails = re.findall(r'[\w\.-]+@[\w\.-]+\.\w+', header_value)
            participants.update(emails)
    
    return sorted(list(participants))


def parse_email_date(date_str: Optional[str]) -> Optional[datetime]:
    """
    Parse email date string to datetime
    
    Args:
        date_str: Date string from email header
    
    Returns:
        datetime object or None
    """
    if not date_str:
        return None
    
    try:
        return parsedate_to_datetime(date_str)
    except:
        try:
            # Try simple parsing
            return datetime.strptime(date_str[:25], "%a, %d %b %Y %H:%M:%S")
        except:
            logger.warning(f"Could not parse date: {date_str}")
            return None


def group_emails_by_conversation(emails: List[Dict[str, Any]]) -> Dict[str, List[Dict[str, Any]]]:
    """
    Group emails by conversation ID
    
    Args:
        emails: List of email dicts with conversation_id field
    
    Returns:
        Dict mapping conversation_id to list of emails
    """
    conversations = {}
    
    for email in emails:
        conv_id = email.get("conversation_id") or "uncategorized"
        
        if conv_id not in conversations:
            conversations[conv_id] = []
        
        conversations[conv_id].append(email)
    
    # Sort emails within each conversation by date
    for conv_id in conversations:
        conversations[conv_id].sort(
            key=lambda e: e.get("date_received") or datetime.min,
            reverse=True
        )
    
    return conversations


def is_email_reply(msg: Any) -> bool:
    """
    Check if email is a reply
    
    Args:
        msg: Email message object
    
    Returns:
        True if email is a reply
    """
    in_reply_to = msg.get("In-Reply-To", "")
    references = msg.get("References", "")
    
    return bool(in_reply_to or references)


def get_email_thread_root(msg: Any) -> Optional[str]:
    """
    Get the root Message-ID of the thread
    
    Args:
        msg: Email message object
    
    Returns:
        Root Message-ID or None
    """
    references = msg.get("References", "")
    in_reply_to = msg.get("In-Reply-To", "")
    
    if references:
        # Extract first Message-ID from References (oldest)
        msg_ids = re.findall(r'<([^>]+)>', references)
        if msg_ids:
            return msg_ids[0]
    
    if in_reply_to:
        msg_id_match = re.search(r'<([^>]+)>', in_reply_to)
        if msg_id_match:
            return msg_id_match.group(1)
    
    # If no references, this might be the root
    message_id = msg.get("Message-ID", "")
    if message_id:
        return message_id.strip("<>")
    
    return None


def get_email_body(msg: Any) -> Dict[str, str]:
    """
    Extract text and HTML body from email message
    
    Args:
        msg: Email message object
    
    Returns:
        Dict with 'text' and 'html' keys
    """
    body_text = ""
    body_html = ""
    
    if msg.is_multipart():
        for part in msg.walk():
            content_type = part.get_content_type()
            content_disposition = str(part.get("Content-Disposition", ""))
            
            # Skip attachments
            if "attachment" in content_disposition:
                continue
            
            if content_type == "text/plain" and not body_text:
                try:
                    payload = part.get_payload(decode=True)
                    if payload:
                        charset = part.get_content_charset() or "utf-8"
                        body_text = payload.decode(charset, errors="replace")
                except Exception as e:
                    logger.warning(f"Error decoding text body: {e}")
            
            elif content_type == "text/html" and not body_html:
                try:
                    payload = part.get_payload(decode=True)
                    if payload:
                        charset = part.get_content_charset() or "utf-8"
                        body_html = payload.decode(charset, errors="replace")
                except Exception as e:
                    logger.warning(f"Error decoding HTML body: {e}")
    else:
        # Simple message
        content_type = msg.get_content_type()
        try:
            payload = msg.get_payload(decode=True)
            if payload:
                charset = msg.get_content_charset() or "utf-8"
                if content_type == "text/html":
                    body_html = payload.decode(charset, errors="replace")
                else:
                    body_text = payload.decode(charset, errors="replace")
        except Exception as e:
            logger.warning(f"Error decoding body: {e}")
    
    return {"text": body_text, "html": body_html}

