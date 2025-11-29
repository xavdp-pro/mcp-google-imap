#!/usr/bin/env python3
"""
MCP Server for Google IMAP
Handles IMAP email operations with database storage for caching and history
"""

import asyncio
import json
import logging
import os
import imaplib
import email
from pathlib import Path
from typing import Any, Dict, List, Optional
from datetime import datetime
from email.header import decode_header
from email.utils import parsedate_to_datetime
from dotenv import load_dotenv

# Database imports
from sqlalchemy import create_engine, Column, Integer, String, Text, Boolean, DateTime, Index, func
from sqlalchemy.orm import sessionmaker, Session
from contextlib import contextmanager

# Import models to get Base and all model classes
from models import Base

# Import all models (including EmailCache which is now in models.py)
from models import (
    Base,  # Base for SQLAlchemy
    EmailCache,  # Existing cache model (moved to models.py)
    IMAPAccountConfig, EmailPermission, EmailConversation,
    EmailAttachment, EmailActionHistory, ScheduledEmailTask
)

# Import services
from auth_service import (
    is_admin, has_email_permission, get_user_accessible_accounts,
    get_account_config, grant_email_permission, revoke_email_permission
)
from rag_service import email_rag_service
from attachment_service import attachment_service
from history_service import record_action, get_user_history
from monitoring_service import check_new_emails, update_monitoring_task
from utils import get_conversation_id, group_emails_by_conversation

# MCP SDK
try:
    from mcp.server import Server
    from mcp.types import Tool, TextContent
except ImportError:
    logging.warning("MCP SDK not available, running in standalone mode")
    Server = None
    Tool = None
    TextContent = None

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("google-imap-mcp")

# Load environment variables
env_path = Path(__file__).parent / ".env"
if env_path.exists():
    load_dotenv(env_path)
    logger.info(f"Loaded environment from {env_path}")
else:
    logger.warning(f".env file not found at {env_path}, using system environment")

# Initialize MCP server
if Server:
    app = Server("google-imap")
else:
    app = None

# IMAP configuration from environment (legacy support, new system uses IMAPAccountConfig)
IMAP_HOST = os.getenv("IMAP_HOST", "imap.gmail.com")
IMAP_PORT_SSL = int(os.getenv("IMAP_PORT_SSL", "993"))
IMAP_USE_SSL = os.getenv("IMAP_USE_SSL", "true").lower() == "true"
IMAP_EMAIL = os.getenv("IMAP_EMAIL")
IMAP_PASSWORD = os.getenv("IMAP_PASSWORD")
IMAP_MAILBOX = os.getenv("IMAP_MAILBOX", "INBOX")

# Database configuration (MariaDB for aj7)
DB_USER = "aj7"
DB_NAME = "aj7"
DB_PASSWORD_FILE = Path("/apps/aj7/etc/mysql/localhost/passwd")
DB_HOST = "localhost"
DB_PORT = 3306

# Read database password
if DB_PASSWORD_FILE.exists():
    with open(DB_PASSWORD_FILE, "r") as f:
        DB_PASSWORD = f.read().strip()
else:
    logger.error(f"Database password file not found: {DB_PASSWORD_FILE}")
    DB_PASSWORD = ""

# Database URL
DATABASE_URL = f"mysql+pymysql://{DB_USER}:{DB_PASSWORD}@{DB_HOST}:{DB_PORT}/{DB_NAME}?charset=utf8mb4"

# SQLAlchemy setup (using Base from models.py)
engine = create_engine(DATABASE_URL, pool_pre_ping=True, echo=False)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


# ============================================================================
# Database Models (now imported from models.py)
# ============================================================================
# All models including EmailCache are now in models.py


# Import new models (they use the same Base declarative_base)
from models import (
    IMAPAccountConfig, EmailPermission, EmailConversation,
    EmailAttachment, EmailActionHistory, ScheduledEmailTask
)

# Create tables (no transactions, no integrity constraints per rules)
def init_database():
    """Initialize database tables"""
    try:
        # All models (EmailCache and new models) use the same Base from models.py
        Base.metadata.create_all(bind=engine)
        logger.info("Database tables created/verified successfully")
    except Exception as e:
        logger.error(f"Error creating database tables: {e}")


@contextmanager
def get_db_session() -> Session:
    """Get database session context manager
    
    Note: Commits are done explicitly in functions, not here (per project rules: no transactions)
    """
    db = SessionLocal()
    try:
        yield db
    except Exception as e:
        logger.error(f"Database session error: {e}")
        raise
    finally:
        db.close()


# ============================================================================
# IMAP Helper Functions
# ============================================================================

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


def get_email_body(msg: email.message.Message) -> Dict[str, str]:
    """Extract text and HTML body from email message"""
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


class IMAPConnection:
    """Context manager for IMAP connections"""
    
    def __init__(self, host: str, port: int, use_ssl: bool, email: str, password: str):
        self.host = host
        self.port = port
        self.use_ssl = use_ssl
        self.email = email
        self.password = password
        self.imap = None
    
    def __enter__(self):
        try:
            if self.use_ssl:
                self.imap = imaplib.IMAP4_SSL(self.host, self.port)
            else:
                self.imap = imaplib.IMAP4(self.host, self.port)
            self.imap.login(self.email, self.password)
            logger.info(f"Connected to IMAP server {self.host}:{self.port}")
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


# ============================================================================
# Helper Functions
# ============================================================================

def get_imap_config(account_id: Optional[int] = None) -> Dict[str, Any]:
    """
    Get IMAP configuration from account_id or environment variables
    
    Args:
        account_id: Account ID (optional)
    
    Returns:
        Dict with imap config: email, password, host, port, use_ssl, mailbox
    """
    if account_id:
        with get_db_session() as db:
            account = get_account_config(db, account_id)
            if account:
                return {
                    "email": account.email_address,
                    "password": account.imap_password,
                    "host": account.imap_host,
                    "port": account.imap_port_ssl,
                    "use_ssl": account.imap_use_ssl,
                    "mailbox": account.mailbox_default
                }
    
    # Fallback to environment variables
    return {
        "email": IMAP_EMAIL,
        "password": IMAP_PASSWORD,
        "host": IMAP_HOST,
        "port": IMAP_PORT_SSL,
        "use_ssl": IMAP_USE_SSL,
        "mailbox": IMAP_MAILBOX
    }


# ============================================================================
# IMAP Functions
# ============================================================================

async def list_emails(
    mailbox: str = IMAP_MAILBOX,
    limit: int = 10,
    unread_only: bool = False,
    cache_only: bool = False,
    account_id: Optional[int] = None
) -> Dict[str, Any]:
    """
    List emails from IMAP server or cache
    
    Args:
        mailbox: Email folder (INBOX, Sent, etc.)
        limit: Maximum number of emails to fetch
        unread_only: Only fetch unread emails
        cache_only: Only return cached emails, don't fetch from IMAP
        account_id: Account ID to use (optional, uses env vars if not provided)
    
    Returns:
        Dict with emails list
    """
    # Get IMAP config
    config = get_imap_config(account_id)
    imap_email = config["email"]
    imap_password = config["password"]
    imap_host = config["host"]
    imap_port_ssl = config["port"]
    imap_use_ssl = config["use_ssl"]
    
    if not mailbox or mailbox == IMAP_MAILBOX:
        mailbox = config["mailbox"]
    
    if not imap_email or not imap_password:
        return {
            "success": False,
            "error": "IMAP credentials not configured (IMAP_EMAIL, IMAP_PASSWORD or account_id)"
        }
    
    emails_data = []
    
    # Try to get from cache first if requested
    if cache_only:
        with get_db_session() as db:
            query = db.query(EmailCache).filter(
                EmailCache.mailbox == mailbox,
                EmailCache.email_account == imap_email
            )
            
            if unread_only:
                query = query.filter(EmailCache.is_read == False)
            
            cached_emails = query.order_by(
                EmailCache.date_received.desc()
            ).limit(limit).all()
            
            for email_record in cached_emails:
                emails_data.append({
                    "uid": email_record.uid,
                    "message_id": email_record.message_id,
                    "from": email_record.from_address,
                    "to": email_record.to_address,
                    "subject": email_record.subject,
                    "date": email_record.date_received.isoformat() if email_record.date_received else None,
                    "body_preview": (email_record.body_text or email_record.body_html or "")[:200] if (email_record.body_text or email_record.body_html) else "",
                    "is_read": email_record.is_read,
                    "has_attachments": email_record.has_attachments,
                    "cached": True
                })
            
            return {
                "success": True,
                "emails": emails_data,
                "folder": mailbox,
                "count": len(emails_data),
                "from_cache": True
            }
    
    # Fetch from IMAP
    try:
        with IMAPConnection(imap_host, imap_port_ssl, imap_use_ssl, imap_email, imap_password) as imap:
            status, _ = imap.select(mailbox)
            if status != "OK":
                return {
                    "success": False,
                    "error": f"Cannot select mailbox {mailbox}. Status: {status}"
                }
            
            # Build search criteria
            search_criteria = "ALL"
            if unread_only:
                search_criteria = "UNSEEN"
            
            # Search for messages
            status, data = imap.search(None, search_criteria)
            if status != "OK":
                return {
                    "success": False,
                    "error": f"Error searching emails. Status: {status}"
                }
            
            message_ids = data[0].split()
            if not message_ids:
                return {
                    "success": True,
                    "emails": [],
                    "folder": mailbox,
                    "count": 0
                }
            
            # Get the last N messages
            last_ids = message_ids[-limit:] if len(message_ids) > limit else message_ids
            
            # Fetch emails
            for msg_id in reversed(last_ids):
                try:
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
                    date_received = None
                    date_str = msg.get("Date")
                    if date_str:
                        try:
                            date_received = parsedate_to_datetime(date_str)
                        except:
                            pass
                    
                    # Extract body
                    body_parts = get_email_body(msg)
                    
                    # Check for attachments
                    has_attachments = False
                    if msg.is_multipart():
                        for part in msg.walk():
                            if part.get_content_disposition() == "attachment":
                                has_attachments = True
                                break
                    
                    uid = msg_id.decode() if isinstance(msg_id, bytes) else str(msg_id)
                    
                    # Store in cache
                    with get_db_session() as db:
                        existing = db.query(EmailCache).filter(
                            EmailCache.uid == uid,
                            EmailCache.mailbox == mailbox,
                            EmailCache.email_account == imap_email
                        ).first()
                        
                        if not existing:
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
                                email_account=imap_email
                            )
                            db.add(email_record)
                            db.commit()
                        else:
                            # Update existing record
                            existing.is_read = is_read
                            existing.subject = subject
                            existing.body_text = body_parts["text"]
                            existing.body_html = body_parts["html"]
                            existing.date_fetched = datetime.utcnow()
                            db.commit()
                    
                    emails_data.append({
                        "uid": uid,
                        "message_id": message_id_header,
                        "from": from_addr,
                        "to": to_addr,
                        "cc": cc_addr,
                        "subject": subject,
                        "date": date_received.isoformat() if date_received else None,
                        "body_preview": (body_parts["text"] or body_parts["html"] or "")[:200],
                        "is_read": is_read,
                        "has_attachments": has_attachments,
                        "cached": False
                    })
                    
                except Exception as e:
                    logger.error(f"Error processing email {msg_id}: {e}")
                    continue
        
        return {
            "success": True,
            "emails": emails_data,
            "folder": mailbox,
            "count": len(emails_data),
            "from_cache": False
        }
        
    except Exception as e:
        logger.error(f"Error listing emails: {e}")
        return {
            "success": False,
            "error": str(e)
        }


async def get_email_detail(uid: str, mailbox: str = IMAP_MAILBOX) -> Dict[str, Any]:
    """
    Get full details of a specific email
    
    Args:
        uid: Email UID
        mailbox: Mailbox name
    
    Returns:
        Dict with email details
    """
    # First try cache
    with get_db_session() as db:
        cached = db.query(EmailCache).filter(
            EmailCache.uid == uid,
            EmailCache.mailbox == mailbox,
            EmailCache.email_account == IMAP_EMAIL
        ).first()
        
        if cached:
            return {
                "success": True,
                "uid": cached.uid,
                "message_id": cached.message_id,
                "from": cached.from_address,
                "to": cached.to_address,
                "cc": cached.cc_address,
                "subject": cached.subject,
                "date": cached.date_received.isoformat() if cached.date_received else None,
                "body_text": cached.body_text,
                "body_html": cached.body_html,
                "is_read": cached.is_read,
                "has_attachments": cached.has_attachments,
                "from_cache": True
            }
    
    # Fetch from IMAP
    if not IMAP_EMAIL or not IMAP_PASSWORD:
        return {
            "success": False,
            "error": "IMAP credentials not configured"
        }
    
    try:
        with IMAPConnection(IMAP_HOST, IMAP_PORT_SSL, IMAP_USE_SSL, IMAP_EMAIL, IMAP_PASSWORD) as imap:
            status, _ = imap.select(mailbox)
            if status != "OK":
                return {
                    "success": False,
                    "error": f"Cannot select mailbox {mailbox}"
                }
            
            # Fetch email
            status, msg_data = imap.fetch(uid.encode() if isinstance(uid, str) else uid, "(RFC822)")
            if status != "OK":
                return {
                    "success": False,
                    "error": f"Cannot fetch email UID {uid}"
                }
            
            raw_email = msg_data[0][1]
            msg = email.message_from_bytes(raw_email)
            
            # Extract all data
            subject = decode_mime_header(msg.get("Subject", ""))
            from_addr = decode_mime_header(msg.get("From", ""))
            to_addr = decode_mime_header(msg.get("To", ""))
            cc_addr = decode_mime_header(msg.get("Cc", ""))
            message_id_header = msg.get("Message-ID", "")
            
            date_received = None
            date_str = msg.get("Date")
            if date_str:
                try:
                    date_received = parsedate_to_datetime(date_str)
                except:
                    pass
            
            body_parts = get_email_body(msg)
            
            has_attachments = False
            if msg.is_multipart():
                for part in msg.walk():
                    if part.get_content_disposition() == "attachment":
                        has_attachments = True
                        break
            
            return {
                "success": True,
                "uid": uid,
                "message_id": message_id_header,
                "from": from_addr,
                "to": to_addr,
                "cc": cc_addr,
                "subject": subject,
                "date": date_received.isoformat() if date_received else None,
                "body_text": body_parts["text"],
                "body_html": body_parts["html"],
                "is_read": False,  # Would need to check flags
                "has_attachments": has_attachments,
                "from_cache": False
            }
            
    except Exception as e:
        logger.error(f"Error getting email detail: {e}")
        return {
            "success": False,
            "error": str(e)
        }


async def mark_as_read(uids: List[str], mailbox: str = IMAP_MAILBOX) -> Dict[str, Any]:
    """
    Mark emails as read
    
    Args:
        uids: List of email UIDs
        mailbox: Mailbox name
    
    Returns:
        Dict with result
    """
    if not IMAP_EMAIL or not IMAP_PASSWORD:
        return {
            "success": False,
            "error": "IMAP credentials not configured"
        }
    
    try:
        with IMAPConnection(IMAP_HOST, IMAP_PORT_SSL, IMAP_USE_SSL, IMAP_EMAIL, IMAP_PASSWORD) as imap:
            status, _ = imap.select(mailbox)
            if status != "OK":
                return {
                    "success": False,
                    "error": f"Cannot select mailbox {mailbox}"
                }
            
            marked_count = 0
            uid_str = ",".join([uid.encode().decode() if isinstance(uid, bytes) else str(uid) for uid in uids])
            
            status, response = imap.store(uid_str, "+FLAGS", "(\\Seen)")
            if status == "OK":
                marked_count = len(uids)
            
            # Update cache
            with get_db_session() as db:
                db.query(EmailCache).filter(
                    EmailCache.uid.in_(uids),
                    EmailCache.mailbox == mailbox,
                    EmailCache.email_account == IMAP_EMAIL
                ).update({"is_read": True})
                db.commit()
            
            return {
                "success": True,
                "marked_count": marked_count,
                "uids": uids
            }
            
    except Exception as e:
        logger.error(f"Error marking as read: {e}")
        return {
            "success": False,
            "error": str(e)
        }


async def search_emails(
    query: str,
    mailbox: str = IMAP_MAILBOX,
    limit: int = 50
) -> Dict[str, Any]:
    """
    Search emails using IMAP SEARCH
    
    Args:
        query: Search query (e.g., "FROM sender@example.com", "SUBJECT test")
        mailbox: Mailbox name
        limit: Maximum results
    
    Returns:
        Dict with search results
    """
    if not IMAP_EMAIL or not IMAP_PASSWORD:
        return {
            "success": False,
            "error": "IMAP credentials not configured"
        }
    
    try:
        with IMAPConnection(IMAP_HOST, IMAP_PORT_SSL, IMAP_USE_SSL, IMAP_EMAIL, IMAP_PASSWORD) as imap:
            status, _ = imap.select(mailbox)
            if status != "OK":
                return {
                    "success": False,
                    "error": f"Cannot select mailbox {mailbox}"
                }
            
            # Execute search
            status, data = imap.search(None, query)
            if status != "OK":
                return {
                    "success": False,
                    "error": f"Search failed. Status: {status}"
                }
            
            message_ids = data[0].split()
            if not message_ids:
                return {
                    "success": True,
                    "emails": [],
                    "count": 0,
                    "query": query
                }
            
            # Limit results
            limited_ids = message_ids[-limit:] if len(message_ids) > limit else message_ids
            
            # Fetch results
            emails_data = []
            for msg_id in reversed(limited_ids):
                try:
                    status, msg_data = imap.fetch(msg_id, "(RFC822.HEADER)")
                    if status != "OK":
                        continue
                    
                    raw_email = msg_data[0][1]
                    msg = email.message_from_bytes(raw_email)
                    
                    subject = decode_mime_header(msg.get("Subject", ""))
                    from_addr = decode_mime_header(msg.get("From", ""))
                    date_str = msg.get("Date", "")
                    
                    date_received = None
                    if date_str:
                        try:
                            date_received = parsedate_to_datetime(date_str)
                        except:
                            pass
                    
                    uid = msg_id.decode() if isinstance(msg_id, bytes) else str(msg_id)
                    
                    emails_data.append({
                        "uid": uid,
                        "from": from_addr,
                        "subject": subject,
                        "date": date_received.isoformat() if date_received else None
                    })
                    
                except Exception as e:
                    logger.error(f"Error processing search result {msg_id}: {e}")
                    continue
            
            return {
                "success": True,
                "emails": emails_data,
                "count": len(emails_data),
                "query": query,
                "total_found": len(message_ids)
            }
            
    except Exception as e:
        logger.error(f"Error searching emails: {e}")
        return {
            "success": False,
            "error": str(e)
        }


async def list_mailboxes() -> Dict[str, Any]:
    """
    List available mailboxes/folders
    
    Returns:
        Dict with mailbox list
    """
    if not IMAP_EMAIL or not IMAP_PASSWORD:
        return {
            "success": False,
            "error": "IMAP credentials not configured"
        }
    
    try:
        with IMAPConnection(IMAP_HOST, IMAP_PORT_SSL, IMAP_USE_SSL, IMAP_EMAIL, IMAP_PASSWORD) as imap:
            status, mailboxes = imap.list()
            if status != "OK":
                return {
                    "success": False,
                    "error": f"Cannot list mailboxes. Status: {status}"
                }
            
            mailbox_list = []
            for mailbox in mailboxes:
                mailbox_str = mailbox.decode() if isinstance(mailbox, bytes) else str(mailbox)
                # Parse mailbox name (format: '(\HasNoChildren) "/" "INBOX"')
                parts = mailbox_str.split('"/"')
                if len(parts) > 1:
                    name = parts[-1].strip().strip('"')
                    mailbox_list.append(name)
            
            return {
                "success": True,
                "mailboxes": mailbox_list
            }
            
    except Exception as e:
        logger.error(f"Error listing mailboxes: {e}")
        return {
            "success": False,
            "error": str(e)
        }


# ============================================================================
# MCP Tool Definitions
# ============================================================================

if Tool:
    TOOLS = [
        Tool(
            name="list_emails",
            description="List emails from IMAP server (fetches from server and caches in database)",
            inputSchema={
                "type": "object",
                "properties": {
                    "mailbox": {
                        "type": "string",
                        "description": "Email folder (INBOX, Sent, etc.)",
                        "default": IMAP_MAILBOX
                    },
                    "limit": {
                        "type": "integer",
                        "description": "Maximum number of emails to fetch",
                        "default": 10
                    },
                    "unread_only": {
                        "type": "boolean",
                        "description": "Only fetch unread emails",
                        "default": False
                    },
                    "cache_only": {
                        "type": "boolean",
                        "description": "Only return cached emails, don't fetch from IMAP",
                        "default": False
                    }
                }
            }
        ),
        Tool(
            name="get_email_detail",
            description="Get full details of a specific email by UID",
            inputSchema={
                "type": "object",
                "properties": {
                    "uid": {
                        "type": "string",
                        "description": "Email UID"
                    },
                    "mailbox": {
                        "type": "string",
                        "description": "Mailbox name",
                        "default": IMAP_MAILBOX
                    }
                },
                "required": ["uid"]
            }
        ),
        Tool(
            name="mark_as_read",
            description="Mark emails as read",
            inputSchema={
                "type": "object",
                "properties": {
                    "uids": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "List of email UIDs to mark as read"
                    },
                    "mailbox": {
                        "type": "string",
                        "description": "Mailbox name",
                        "default": IMAP_MAILBOX
                    }
                },
                "required": ["uids"]
            }
        ),
        Tool(
            name="search_emails",
            description="Search emails using IMAP SEARCH syntax (e.g., 'FROM sender@example.com', 'SUBJECT test', 'SINCE 01-Jan-2024')",
            inputSchema={
                "type": "object",
                "properties": {
                    "query": {
                        "type": "string",
                        "description": "IMAP search query"
                    },
                    "mailbox": {
                        "type": "string",
                        "description": "Mailbox name",
                        "default": IMAP_MAILBOX
                    },
                    "limit": {
                        "type": "integer",
                        "description": "Maximum number of results",
                        "default": 50
                    }
                },
                "required": ["query"]
            }
        ),
        Tool(
            name="list_mailboxes",
            description="List available mailboxes/folders on the IMAP server",
            inputSchema={
                "type": "object",
                "properties": {}
            }
        ),
        Tool(
            name="search_conversations_rag",
            description="Search emails and conversations using semantic search (RAG)",
            inputSchema={
                "type": "object",
                "properties": {
                    "query": {
                        "type": "string",
                        "description": "Natural language search query"
                    },
                    "account_id": {
                        "type": "integer",
                        "description": "Account ID to search in (optional)"
                    },
                    "limit": {
                        "type": "integer",
                        "description": "Maximum number of results",
                        "default": 10
                    }
                },
                "required": ["query"]
            }
        ),
        Tool(
            name="list_email_accounts",
            description="List configured email accounts (admin only)",
            inputSchema={
                "type": "object",
                "properties": {}
            }
        ),
        Tool(
            name="setup_email_monitoring",
            description="Setup email monitoring for an account (admin only)",
            inputSchema={
                "type": "object",
                "properties": {
                    "account_id": {
                        "type": "integer",
                        "description": "Account ID to monitor"
                    },
                    "interval_minutes": {
                        "type": "integer",
                        "description": "Check interval in minutes",
                        "default": 5
                    }
                },
                "required": ["account_id"]
            }
        ),
        Tool(
            name="get_conversation_thread",
            description="Get all emails in a conversation thread",
            inputSchema={
                "type": "object",
                "properties": {
                    "conversation_id": {
                        "type": "string",
                        "description": "Conversation ID"
                    },
                    "account_id": {
                        "type": "integer",
                        "description": "Account ID"
                    }
                },
                "required": ["conversation_id", "account_id"]
            }
        ),
        Tool(
            name="get_user_email_history",
            description="Get action history for a user",
            inputSchema={
                "type": "object",
                "properties": {
                    "user_id": {
                        "type": "integer",
                        "description": "User ID (current user if not provided)"
                    },
                    "limit": {
                        "type": "integer",
                        "description": "Maximum number of results",
                        "default": 50
                    }
                }
            }
        )
    ]
else:
    TOOLS = []


# ============================================================================
# MCP Server Handlers
# ============================================================================

if app:
    @app.list_tools()
    async def list_tools() -> List[Tool]:
        return TOOLS

    @app.call_tool()
    async def call_tool(name: str, arguments: Dict[str, Any]) -> List[TextContent]:
        try:
            if name == "list_emails":
                mailbox = arguments.get("mailbox", IMAP_MAILBOX)
                limit = arguments.get("limit", 10)
                unread_only = arguments.get("unread_only", False)
                cache_only = arguments.get("cache_only", False)
                account_id = arguments.get("account_id")
                
                # Get user_id from arguments
                user_id = arguments.get("user_id")
                user_role = arguments.get("user_role")
                user_type = arguments.get("user_type")
                
                # Check permissions if account_id specified
                if account_id and user_id:
                    with get_db_session() as db:
                        if not has_email_permission(db, user_id, account_id, "read", user_role, user_type):
                            return [TextContent(type="text", text="❌ Permission denied: You don't have access to this account")]
                
                result = await list_emails(
                    mailbox=mailbox,
                    limit=limit,
                    unread_only=unread_only,
                    cache_only=cache_only
                )
                
                # Record action
                if user_id:
                    with get_db_session() as db:
                        record_action(
                            db,
                            user_id=user_id,
                            action_type="list",
                            account_id=account_id,
                            mailbox=mailbox,
                            details={
                                "limit": limit,
                                "unread_only": unread_only,
                                "cache_only": cache_only,
                                "count": result.get("count", 0)
                            }
                        )
                
                if not result.get("success"):
                    return [TextContent(type="text", text=f"❌ Error: {result.get('error')}")]
                
                response = f"📧 Emails from {result['folder']} ({result['count']} found)"
                if result.get("from_cache"):
                    response += " [from cache]"
                response += "\n\n"
                
                for email_data in result['emails']:
                    unread_icon = "🔵" if not email_data.get('is_read') else "⚪"
                    response += f"{unread_icon} [{email_data.get('date', 'No date')}] From: {email_data.get('from', 'Unknown')}\n"
                    response += f"   Subject: {email_data.get('subject', '(no subject)')}\n"
                    if email_data.get('body_preview'):
                        response += f"   Preview: {email_data.get('body_preview')}...\n"
                    response += f"   UID: {email_data.get('uid')}\n\n"
                
                return [TextContent(type="text", text=response)]
            
            elif name == "get_email_detail":
                uid = arguments["uid"]
                mailbox = arguments.get("mailbox", IMAP_MAILBOX)
                account_id = arguments.get("account_id")
                
                # Get user_id from arguments
                user_id = arguments.get("user_id")
                user_role = arguments.get("user_role")
                user_type = arguments.get("user_type")
                
                # Check permissions if account_id specified
                if account_id and user_id:
                    with get_db_session() as db:
                        if not has_email_permission(db, user_id, account_id, "read", user_role, user_type):
                            return [TextContent(type="text", text="❌ Permission denied: You don't have access to this account")]
                
                result = await get_email_detail(uid, mailbox)
                
                # Record action
                if user_id:
                    with get_db_session() as db:
                        record_action(
                            db,
                            user_id=user_id,
                            action_type="read",
                            account_id=account_id,
                            email_uid=uid,
                            mailbox=mailbox
                        )
                
                if not result.get("success"):
                    return [TextContent(type="text", text=f"❌ Error: {result.get('error')}")]
                
                response = f"📧 Email Details\n\n"
                response += f"UID: {result.get('uid')}\n"
                response += f"From: {result.get('from', 'Unknown')}\n"
                response += f"To: {result.get('to', 'Unknown')}\n"
                if result.get('cc'):
                    response += f"CC: {result.get('cc')}\n"
                response += f"Subject: {result.get('subject', '(no subject)')}\n"
                response += f"Date: {result.get('date', 'Unknown')}\n"
                response += f"Read: {'Yes' if result.get('is_read') else 'No'}\n"
                response += f"Attachments: {'Yes' if result.get('has_attachments') else 'No'}\n\n"
                
                if result.get('body_html'):
                    response += f"Body (HTML):\n{result.get('body_html')[:500]}...\n"
                elif result.get('body_text'):
                    response += f"Body:\n{result.get('body_text')[:500]}...\n"
                
                return [TextContent(type="text", text=response)]
            
            elif name == "mark_as_read":
                uids = arguments["uids"]
                mailbox = arguments.get("mailbox", IMAP_MAILBOX)
                account_id = arguments.get("account_id")
                
                # Get user_id from arguments
                user_id = arguments.get("user_id")
                user_role = arguments.get("user_role")
                user_type = arguments.get("user_type")
                
                # Check permissions if account_id specified
                if account_id and user_id:
                    with get_db_session() as db:
                        if not has_email_permission(db, user_id, account_id, "write", user_role, user_type):
                            return [TextContent(type="text", text="❌ Permission denied: Write access required")]
                
                result = await mark_as_read(uids, mailbox)
                
                # Record action
                if user_id:
                    with get_db_session() as db:
                        record_action(
                            db,
                            user_id=user_id,
                            action_type="mark_read",
                            account_id=account_id,
                            mailbox=mailbox,
                            details={"uids": uids, "count": result.get("marked_count", 0)}
                        )
                
                if not result.get("success"):
                    return [TextContent(type="text", text=f"❌ Error: {result.get('error')}")]
                
                return [TextContent(type="text", text=f"✅ Marked {result.get('marked_count', 0)} emails as read")]
            
            elif name == "search_emails":
                query = arguments["query"]
                mailbox = arguments.get("mailbox", IMAP_MAILBOX)
                limit = arguments.get("limit", 50)
                account_id = arguments.get("account_id")
                
                # Get user_id from arguments
                user_id = arguments.get("user_id")
                user_role = arguments.get("user_role")
                user_type = arguments.get("user_type")
                
                # Check permissions if account_id specified
                if account_id and user_id:
                    with get_db_session() as db:
                        if not has_email_permission(db, user_id, account_id, "read", user_role, user_type):
                            return [TextContent(type="text", text="❌ Permission denied: You don't have access to this account")]
                
                result = await search_emails(query, mailbox, limit)
                
                # Record action
                if user_id:
                    with get_db_session() as db:
                        record_action(
                            db,
                            user_id=user_id,
                            action_type="search",
                            account_id=account_id,
                            mailbox=mailbox,
                            details={"query": query, "limit": limit, "count": result.get("count", 0)}
                        )
                
                if not result.get("success"):
                    return [TextContent(type="text", text=f"❌ Error: {result.get('error')}")]
                
                response = f"🔍 Search Results: \"{result.get('query')}\"\n"
                response += f"Found: {result.get('count')} emails (out of {result.get('total_found', 0)} total)\n\n"
                
                for email_data in result['emails']:
                    response += f"- [{email_data.get('date', 'No date')}] From: {email_data.get('from', 'Unknown')}\n"
                    response += f"  Subject: {email_data.get('subject', '(no subject)')}\n"
                    response += f"  UID: {email_data.get('uid')}\n\n"
                
                return [TextContent(type="text", text=response)]
            
            elif name == "list_mailboxes":
                result = await list_mailboxes()
                
                if not result.get("success"):
                    return [TextContent(type="text", text=f"❌ Error: {result.get('error')}")]
                
                response = f"📁 Available Mailboxes ({len(result.get('mailboxes', []))}):\n\n"
                for mailbox in result.get('mailboxes', []):
                    response += f"- {mailbox}\n"
                
                return [TextContent(type="text", text=response)]
            
            elif name == "search_conversations_rag":
                query = arguments.get("query")
                account_id = arguments.get("account_id")
                limit = arguments.get("limit", 10)
                
                # Get user_id from arguments if provided (for permission check)
                user_id = arguments.get("user_id")
                user_role = arguments.get("user_role")
                user_type = arguments.get("user_type")
                
                with get_db_session() as db:
                    # Check permissions if account_id specified
                    if account_id and user_id:
                        if not has_email_permission(db, user_id, account_id, "read", user_role, user_type):
                            return [TextContent(type="text", text="❌ Permission denied: You don't have access to this account")]
                    
                    # Record action
                    if user_id:
                        record_action(
                            db,
                            user_id=user_id,
                            action_type="rag_search",
                            account_id=account_id,
                            details={"query": query, "limit": limit}
                        )
                    
                    # Perform RAG search
                    results = email_rag_service.search_emails(
                        query=query,
                        account_id=account_id,
                        limit=limit
                    )
                    
                    if not results:
                        return [TextContent(type="text", text=f"🔍 No emails found for query: \"{query}\"")]
                    
                    response = f"🔍 RAG Search Results: \"{query}\"\n"
                    response += f"Found: {len(results)} emails\n\n"
                    
                    for result in results:
                        response += f"📧 Score: {result.get('score', 0):.2f}\n"
                        response += f"   From: {result.get('from_address', 'Unknown')}\n"
                        response += f"   Subject: {result.get('subject', '(no subject)')}\n"
                        response += f"   Date: {result.get('date_received', 'Unknown')}\n"
                        response += f"   UID: {result.get('email_uid')}\n\n"
                    
                    return [TextContent(type="text", text=response)]
            
            elif name == "list_email_accounts":
                # Get user_id from arguments
                user_id = arguments.get("user_id")
                user_role = arguments.get("user_role")
                user_type = arguments.get("user_type")
                
                with get_db_session() as db:
                    # Check if admin
                    if not is_admin(user_id, user_role, user_type):
                        # Regular user: only show accounts they have access to
                        account_ids = get_user_accessible_accounts(db, user_id, user_role, user_type)
                        accounts = db.query(IMAPAccountConfig).filter(
                            IMAPAccountConfig.id.in_(account_ids),
                            IMAPAccountConfig.is_active == True
                        ).all()
                    else:
                        # Admin: show all accounts
                        accounts = db.query(IMAPAccountConfig).filter(
                            IMAPAccountConfig.is_active == True
                        ).all()
                    
                    if not accounts:
                        return [TextContent(type="text", text="📧 No email accounts configured")]
                    
                    response = f"📧 Email Accounts ({len(accounts)}):\n\n"
                    
                    for account in accounts:
                        response += f"ID: {account.id}\n"
                        response += f"  Email: {account.email_address}\n"
                        response += f"  Display Name: {account.display_name or 'N/A'}\n"
                        response += f"  Host: {account.imap_host}:{account.imap_port_ssl}\n"
                        response += f"  Active: {'Yes' if account.is_active else 'No'}\n"
                        response += f"  Monitoring: {'Enabled' if account.monitoring_enabled else 'Disabled'}\n"
                        if account.monitoring_enabled:
                            response += f"    Interval: {account.monitoring_interval_minutes} minutes\n"
                        response += "\n"
                    
                    return [TextContent(type="text", text=response)]
            
            elif name == "setup_email_monitoring":
                account_id = arguments.get("account_id")
                interval_minutes = arguments.get("interval_minutes", 5)
                
                # Get user_id from arguments
                user_id = arguments.get("user_id")
                user_role = arguments.get("user_role")
                user_type = arguments.get("user_type")
                
                # Check admin permission
                if not is_admin(user_id, user_role, user_type):
                    return [TextContent(type="text", text="❌ Permission denied: Admin access required")]
                
                with get_db_session() as db:
                    account = get_account_config(db, account_id, user_id, user_role, user_type)
                    if not account:
                        return [TextContent(type="text", text=f"❌ Account {account_id} not found")]
                    
                    # Enable monitoring
                    account.monitoring_enabled = True
                    account.monitoring_interval_minutes = interval_minutes
                    db.commit()
                    
                    # Update scheduled task
                    task = update_monitoring_task(
                        db,
                        account_id=account_id,
                        schedule_cron=f"*/{interval_minutes} * * * *"
                    )
                    
                    response = f"✅ Email monitoring configured for account {account.email_address}\n"
                    response += f"   Interval: {interval_minutes} minutes\n"
                    response += f"   Task ID: {task.id}\n"
                    response += f"\n💡 The task orchestrator will check for new emails every {interval_minutes} minutes"
                    
                    return [TextContent(type="text", text=response)]
            
            elif name == "get_conversation_thread":
                conversation_id = arguments.get("conversation_id")
                account_id = arguments.get("account_id")
                
                # Get user_id from arguments
                user_id = arguments.get("user_id")
                user_role = arguments.get("user_role")
                user_type = arguments.get("user_type")
                
                with get_db_session() as db:
                    # Check permissions
                    if user_id and not has_email_permission(db, user_id, account_id, "read", user_role, user_type):
                        return [TextContent(type="text", text="❌ Permission denied: You don't have access to this account")]
                    
                    # Get account
                    account = get_account_config(db, account_id, user_id, user_role, user_type)
                    if not account:
                        return [TextContent(type="text", text=f"❌ Account {account_id} not found")]
                    
                    # Search for emails with this conversation_id in Qdrant
                    results = email_rag_service.search_emails(
                        query="",  # Empty query, we'll filter by conversation_id
                        account_id=account_id,
                        limit=100
                    )
                    
                    # Filter by conversation_id (from payload)
                    conversation_emails = []
                    for result in results:
                        payload = result.get("payload", {})
                        if payload.get("conversation_id") == conversation_id:
                            conversation_emails.append(result)
                    
                    # Also check cache
                    cache_emails = db.query(EmailCache).filter(
                        EmailCache.email_account == account.email_address
                    ).all()
                    
                    # Try to find conversation in cache (would need conversation_id stored)
                    # For now, use Qdrant results
                    
                    if not conversation_emails:
                        return [TextContent(type="text", text=f"❌ No emails found for conversation: {conversation_id}")]
                    
                    # Sort by date
                    conversation_emails.sort(
                        key=lambda e: e.get("date_received") or "",
                        reverse=True
                    )
                    
                    response = f"💬 Conversation Thread: {conversation_id}\n"
                    response += f"Emails: {len(conversation_emails)}\n\n"
                    
                    for i, email_data in enumerate(conversation_emails, 1):
                        response += f"--- Email {i} ---\n"
                        response += f"From: {email_data.get('from_address', 'Unknown')}\n"
                        response += f"Subject: {email_data.get('subject', '(no subject)')}\n"
                        response += f"Date: {email_data.get('date_received', 'Unknown')}\n"
                        response += f"UID: {email_data.get('email_uid')}\n\n"
                    
                    return [TextContent(type="text", text=response)]
            
            elif name == "get_user_email_history":
                user_id = arguments.get("user_id")  # Optional, defaults to current user
                limit = arguments.get("limit", 50)
                
                # If user_id not provided, try to get from arguments (current user context)
                if not user_id:
                    user_id = arguments.get("current_user_id")
                
                if not user_id:
                    return [TextContent(type="text", text="❌ Error: user_id required")]
                
                with get_db_session() as db:
                    history = get_user_history(db, user_id, limit=limit)
                    
                    if not history:
                        return [TextContent(type="text", text=f"📜 No action history found for user {user_id}")]
                    
                    response = f"📜 Action History for User {user_id} ({len(history)} actions):\n\n"
                    
                    for entry in history:
                        response += f"[{entry.timestamp}] {entry.action_type}\n"
                        if entry.account_id:
                            response += f"  Account ID: {entry.account_id}\n"
                        if entry.email_uid:
                            response += f"  Email UID: {entry.email_uid}\n"
                        if entry.mailbox:
                            response += f"  Mailbox: {entry.mailbox}\n"
                        if entry.details:
                            try:
                                details = json.loads(entry.details)
                                if details:
                                    response += f"  Details: {json.dumps(details, indent=2)}\n"
                            except:
                                pass
                        response += "\n"
                    
                    return [TextContent(type="text", text=response)]
            
            else:
                return [TextContent(type="text", text=f"❌ Unknown tool: {name}")]
        
        except Exception as e:
            logger.error(f"Error calling tool {name}: {e}", exc_info=True)
            return [TextContent(type="text", text=f"❌ Error: {str(e)}")]


async def main():
    """Run MCP server"""
    if not app:
        logger.error("MCP SDK not available")
        return
    
    logger.info("📧 Google IMAP MCP Server starting...")
    
    # Initialize database
    init_database()
    
    if not IMAP_EMAIL or not IMAP_PASSWORD:
        logger.warning("⚠️  IMAP credentials not configured")
    
    from mcp.server.stdio import stdio_server
    
    async with stdio_server() as (read_stream, write_stream):
        await app.run(
            read_stream,
            write_stream,
            app.create_initialization_options()
        )


if __name__ == "__main__":
    asyncio.run(main())

