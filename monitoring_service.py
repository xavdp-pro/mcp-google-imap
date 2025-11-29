"""
Email monitoring service
Handles periodic checking for new emails and processing them
"""

import logging
import json
import imaplib
import email
from typing import Optional, Dict, Any, List
from datetime import datetime, timedelta
from sqlalchemy.orm import Session
from contextlib import contextmanager

from models import IMAPAccountConfig, ScheduledEmailTask, EmailCache
from attachment_service import attachment_service
from rag_service import email_rag_service
from utils import decode_mime_header, get_email_body, get_conversation_id, parse_email_date

logger = logging.getLogger(__name__)


class IMAPConnection:
    """Context manager for IMAP connections"""
    
    def __init__(self, config: IMAPAccountConfig):
        self.config = config
        self.imap = None
    
    def __enter__(self):
        try:
            if self.config.imap_use_ssl:
                self.imap = imaplib.IMAP4_SSL(self.config.imap_host, self.config.imap_port_ssl)
            else:
                self.imap = imaplib.IMAP4(self.config.imap_host, self.config.imap_port_ssl)
            self.imap.login(self.config.email_address, self.config.imap_password)
            logger.info(f"Connected to IMAP server {self.config.imap_host}:{self.config.imap_port_ssl}")
            return self.imap
        except Exception as e:
            logger.error(f"IMAP connection error: {e}")
            raise
    
    def __exit__(self, exc_type, exc_val, exc_tb):
        if self.imap:
            try:
                self.imap.close()
                self.imap.logout()
            except:
                pass




async def check_new_emails(
    db: Session,
    account_id: int,
    since_date: Optional[datetime] = None,
    mailbox: str = "INBOX"
) -> Dict[str, Any]:
    """
    Check for new emails since a given date
    
    Args:
        db: Database session
        account_id: Account ID to check
        since_date: Check emails since this date (optional, uses last_checked_at if not provided)
        mailbox: Mailbox to check (optional)
    
    Returns:
        Dict with results: {success, new_emails_count, emails: [...]}
    """
    # Get account config
    account = db.query(IMAPAccountConfig).filter(
        IMAPAccountConfig.id == account_id,
        IMAPAccountConfig.is_active == True
    ).first()
    
    if not account:
        return {
            "success": False,
            "error": f"Account {account_id} not found or inactive"
        }
    
    # Use last_checked_at if since_date not provided
    if since_date is None:
        since_date = account.last_checked_at
    
    # Default to 24 hours ago if never checked
    if since_date is None:
        since_date = datetime.utcnow() - timedelta(hours=24)
    
    try:
        new_emails = []
        
        with IMAPConnection(account) as imap:
            # Select mailbox
            status, _ = imap.select(mailbox or account.mailbox_default)
            if status != "OK":
                return {
                    "success": False,
                    "error": f"Cannot select mailbox {mailbox}"
                }
            
            # Build search criteria for emails since date
            date_str = since_date.strftime("%d-%b-%Y")
            search_criteria = f'SINCE {date_str}'
            
            # Search for new messages
            status, data = imap.search(None, search_criteria)
            if status != "OK":
                return {
                    "success": False,
                    "error": f"Error searching emails. Status: {status}"
                }
            
            message_ids = data[0].split()
            if not message_ids:
                # Update last_checked_at
                account.last_checked_at = datetime.utcnow()
                db.commit()
                
                return {
                    "success": True,
                    "new_emails_count": 0,
                    "emails": []
                }
            
            # Process each email
            for msg_id in message_ids:
                try:
                    # Check if already cached
                    uid = msg_id.decode() if isinstance(msg_id, bytes) else str(msg_id)
                    
                    existing = db.query(EmailCache).filter(
                        EmailCache.uid == uid,
                        EmailCache.mailbox == mailbox,
                        EmailCache.email_account == account.email_address
                    ).first()
                    
                    if existing:
                        continue  # Skip already processed emails
                    
                    # Fetch full message
                    status, msg_data = imap.fetch(msg_id, "(RFC822 FLAGS)")
                    if status != "OK":
                        continue
                    
                    raw_email = msg_data[0][1]
                    msg = email.message_from_bytes(raw_email)
                    
                    # Check if already read
                    flags = msg_data[0][0].decode() if isinstance(msg_data[0][0], bytes) else str(msg_data[0][0])
                    is_read = "\\Seen" in flags
                    
                    # Extract headers
                    subject = decode_mime_header(msg.get("Subject", ""))
                    from_addr = decode_mime_header(msg.get("From", ""))
                    to_addr = decode_mime_header(msg.get("To", ""))
                    cc_addr = decode_mime_header(msg.get("Cc", ""))
                    message_id_header = msg.get("Message-ID", "")
                    
                    # Parse date
                    date_received = parse_email_date(msg.get("Date"))
                    
                    # Extract body
                    body_parts = get_email_body(msg)
                    
                    # Check for attachments
                    has_attachments = False
                    if msg.is_multipart():
                        for part in msg.walk():
                            if part.get_content_disposition() == "attachment":
                                has_attachments = True
                                break
                    
                    # Store in cache
                    email_record = EmailCache(
                        uid=uid,
                        mailbox=mailbox,
                        message_id=message_id_header,
                        from_address=from_addr,
                        to_address=to_addr,
                        cc_address=cc_addr,
                        subject=subject,
                        date_received=date_received,
                        body_text=body_parts["text"],
                        body_html=body_parts["html"],
                        is_read=is_read,
                        has_attachments=has_attachments,
                        raw_headers=json.dumps(dict(msg.items())),
                        email_account=account.email_address
                    )
                    db.add(email_record)
                    db.commit()
                    db.refresh(email_record)
                    
                    # Extract attachments
                    if has_attachments:
                        attachments = attachment_service.extract_attachments_from_email(
                            db, msg, uid, account_id, mailbox, account.email_address
                        )
                        
                        # Extract attachment content
                        for attachment in attachments:
                            await attachment_service.extract_attachment_content(db, attachment.id)
                    
                    # Index in Qdrant
                    conversation_id = get_conversation_id(msg, subject)
                    email_rag_service.index_email(
                        email_uid=uid,
                        account_id=account_id,
                        account_email=account.email_address,
                        subject=subject,
                        body_text=body_parts["text"],
                        body_html=body_parts.get("html"),
                        from_address=from_addr,
                        date_received=date_received,
                        conversation_id=conversation_id
                    )
                    
                    new_emails.append({
                        "uid": uid,
                        "subject": subject,
                        "from": from_addr,
                        "date": date_received.isoformat() if date_received else None,
                        "has_attachments": has_attachments
                    })
                    
                except Exception as e:
                    logger.error(f"Error processing email {msg_id}: {e}")
                    continue
            
            # Update last_checked_at
            account.last_checked_at = datetime.utcnow()
            db.commit()
            
            return {
                "success": True,
                "new_emails_count": len(new_emails),
                "emails": new_emails
            }
        
    except Exception as e:
        logger.error(f"Error checking new emails for account {account_id}: {e}")
        return {
            "success": False,
            "error": str(e)
        }


def update_monitoring_task(
    db: Session,
    account_id: int,
    task_orchestrator_id: Optional[str] = None,
    schedule_cron: Optional[str] = None
) -> ScheduledEmailTask:
    """
    Update or create scheduled monitoring task for an account
    
    Args:
        db: Database session
        account_id: Account ID
        task_orchestrator_id: Task orchestrator task ID (optional)
        schedule_cron: Cron expression (optional)
    
    Returns:
        ScheduledEmailTask object
    """
    existing = db.query(ScheduledEmailTask).filter(
        ScheduledEmailTask.account_id == account_id
    ).first()
    
    if existing:
        if task_orchestrator_id:
            existing.task_orchestrator_id = task_orchestrator_id
        if schedule_cron:
            existing.schedule_cron = schedule_cron
        existing.updated_at = datetime.utcnow()
        db.commit()
        db.refresh(existing)
        return existing
    else:
        task = ScheduledEmailTask(
            account_id=account_id,
            task_orchestrator_id=task_orchestrator_id,
            schedule_cron=schedule_cron,
            is_active=True
        )
        db.add(task)
        db.commit()
        db.refresh(task)
        return task

