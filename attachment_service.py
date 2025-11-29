"""
Attachment extraction and processing service
Handles email attachment extraction, content extraction, and indexing
"""

import logging
import os
import email
from pathlib import Path
from typing import Dict, List, Optional, Any
from datetime import datetime
from sqlalchemy.orm import Session

# Import backend services
import sys
backend_path = Path(__file__).parent.parent.parent / "backend"
if str(backend_path) not in sys.path:
    sys.path.insert(0, str(backend_path))

from services.file_extraction_service import FileExtractionService

from models import EmailAttachment, IMAPAccountConfig

logger = logging.getLogger(__name__)

# Attachment storage directory
ATTACHMENTS_DIR = Path(__file__).parent / "attachments"
MAX_ATTACHMENT_SIZE = 10 * 1024 * 1024  # 10MB max


class AttachmentService:
    """Service for handling email attachments"""
    
    def __init__(self):
        self.extraction_service = FileExtractionService()
        ATTACHMENTS_DIR.mkdir(parents=True, exist_ok=True)
    
    def extract_attachments_from_email(
        self,
        db: Session,
        email_msg: email.message.Message,
        email_uid: str,
        account_id: int,
        mailbox: str,
        account_email: str
    ) -> List[EmailAttachment]:
        """
        Extract all attachments from an email message
        
        Args:
            db: Database session
            email_msg: Email message object
            email_uid: IMAP UID of the email
            account_id: Account ID
            mailbox: Mailbox name
            account_email: Email address of the account
        
        Returns:
            List of EmailAttachment objects created
        """
        attachments = []
        
        try:
            # Create directory for this email's attachments
            email_attachments_dir = ATTACHMENTS_DIR / account_email / email_uid
            email_attachments_dir.mkdir(parents=True, exist_ok=True)
            
            attachment_count = 0
            
            # Walk through all parts of the message
            for part in email_msg.walk():
                content_disposition = part.get("Content-Disposition", "")
                
                # Check if this part is an attachment
                if "attachment" in content_disposition.lower() or "inline" in content_disposition.lower():
                    filename = part.get_filename()
                    
                    if not filename:
                        # Try to get filename from Content-ID or generate one
                        content_id = part.get("Content-ID", "")
                        if content_id:
                            filename = content_id.strip("<>")
                        else:
                            attachment_count += 1
                            filename = f"attachment_{attachment_count}"
                    
                    # Decode filename if needed
                    if filename:
                        try:
                            from email.header import decode_header
                            decoded_parts = decode_header(filename)
                            filename = "".join([
                                part.decode(charset or "utf-8", errors="replace") if isinstance(part, bytes)
                                else str(part)
                                for part, charset in decoded_parts
                            ])
                        except:
                            pass
                    
                    # Get content type
                    content_type = part.get_content_type()
                    
                    # Get file size
                    payload = part.get_payload(decode=True)
                    if not payload:
                        continue
                    
                    file_size = len(payload)
                    
                    # Skip if too large
                    if file_size > MAX_ATTACHMENT_SIZE:
                        logger.warning(f"Attachment {filename} too large ({file_size} bytes), skipping")
                        continue
                    
                    # Save attachment to disk
                    file_path = email_attachments_dir / filename
                    
                    # Handle duplicate filenames
                    counter = 1
                    original_file_path = file_path
                    while file_path.exists():
                        stem = original_file_path.stem
                        suffix = original_file_path.suffix
                        file_path = original_file_path.parent / f"{stem}_{counter}{suffix}"
                        counter += 1
                    
                    with open(file_path, "wb") as f:
                        f.write(payload)
                    
                    # Check if inline
                    is_inline = "inline" in content_disposition.lower()
                    
                    # Create attachment record
                    attachment = EmailAttachment(
                        email_uid=email_uid,
                        account_id=account_id,
                        mailbox=mailbox,
                        filename=filename,
                        file_path=str(file_path),
                        mime_type=content_type,
                        file_size=file_size,
                        content_id=part.get("Content-ID"),
                        is_inline=is_inline,
                        extraction_status="pending"
                    )
                    
                    db.add(attachment)
                    db.commit()
                    db.refresh(attachment)
                    
                    attachments.append(attachment)
                    logger.info(f"Extracted attachment: {filename} ({file_size} bytes) from email {email_uid}")
        
        except Exception as e:
            logger.error(f"Error extracting attachments from email {email_uid}: {e}")
        
        return attachments
    
    async def extract_attachment_content(
        self,
        db: Session,
        attachment_id: int
    ) -> bool:
        """
        Extract text content from an attachment for indexing
        
        Args:
            db: Database session
            attachment_id: Attachment ID
        
        Returns:
            True if successful
        """
        attachment = db.query(EmailAttachment).filter(
            EmailAttachment.id == attachment_id
        ).first()
        
        if not attachment:
            logger.error(f"Attachment {attachment_id} not found")
            return False
        
        if attachment.extraction_status == "success":
            logger.info(f"Attachment {attachment_id} already extracted")
            return True
        
        if not os.path.exists(attachment.file_path):
            logger.error(f"Attachment file not found: {attachment.file_path}")
            attachment.extraction_status = "failed"
            db.commit()
            return False
        
        try:
            # Extract content using file extraction service
            result = await self.extraction_service.extract_content(
                attachment.file_path,
                attachment.mime_type or "application/octet-stream"
            )
            
            extracted_content = result.get("content", "")
            
            if extracted_content:
                attachment.extracted_content = extracted_content[:50000]  # Limit size
                attachment.extraction_status = "success"
                logger.info(f"Extracted {len(extracted_content)} chars from attachment {attachment_id}")
            else:
                attachment.extraction_status = "skipped"
                logger.info(f"No text content extracted from attachment {attachment_id}")
            
            db.commit()
            return True
            
        except Exception as e:
            logger.error(f"Error extracting content from attachment {attachment_id}: {e}")
            attachment.extraction_status = "failed"
            db.commit()
            return False
    
    async def extract_all_attachments_content(
        self,
        db: Session,
        email_uid: str,
        account_id: int
    ) -> int:
        """
        Extract content from all attachments of an email
        
        Args:
            db: Database session
            email_uid: Email UID
            account_id: Account ID
        
        Returns:
            Number of attachments processed
        """
        attachments = db.query(EmailAttachment).filter(
            EmailAttachment.email_uid == email_uid,
            EmailAttachment.account_id == account_id,
            EmailAttachment.extraction_status == "pending"
        ).all()
        
        count = 0
        for attachment in attachments:
            if await self.extract_attachment_content(db, attachment.id):
                count += 1
        
        return count


# Global instance
attachment_service = AttachmentService()

