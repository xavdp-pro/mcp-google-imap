"""
Database models for Google IMAP MCP Server
Stores email configurations, permissions, history, conversations, and attachments
"""

from datetime import datetime
from sqlalchemy import Column, Integer, String, Text, Boolean, DateTime, Enum, ForeignKey, Float, Index
from sqlalchemy.ext.declarative import declarative_base

Base = declarative_base()


class EmailCache(Base):
    """Cache table for emails retrieved from IMAP"""
    __tablename__ = "google_imap_email_cache"

    id = Column(Integer, primary_key=True, index=True)
    uid = Column(String(100), nullable=False, index=True)  # IMAP UID
    mailbox = Column(String(100), nullable=False, index=True)
    message_id = Column(String(255), index=True)  # Email Message-ID header
    from_address = Column(String(255), index=True)
    to_address = Column(Text)
    cc_address = Column(Text)
    subject = Column(String(500), index=True)
    date_received = Column(DateTime, index=True)
    date_fetched = Column(DateTime, default=datetime.utcnow, index=True)
    body_text = Column(Text)
    body_html = Column(Text)
    is_read = Column(Boolean, default=False, index=True)
    has_attachments = Column(Boolean, default=False)
    raw_headers = Column(Text)  # JSON encoded headers
    raw_body = Column(Text)  # Full raw email body for later processing
    email_account = Column(String(255), index=True)  # Which email account this belongs to

    # Indexes for common queries
    __table_args__ = (
        Index("idx_mailbox_uid", "mailbox", "uid"),
        Index("idx_email_account_date", "email_account", "date_received"),
        Index("idx_is_read_date", "is_read", "date_received"),
    )

    def __repr__(self):
        return f"<EmailCache(uid={self.uid}, subject='{self.subject[:50] if self.subject else None}')>"


class IMAPAccountConfig(Base):
    """IMAP account configuration managed by admins"""
    __tablename__ = "imap_account_configs"

    id = Column(Integer, primary_key=True, index=True)
    email_address = Column(String(255), unique=True, nullable=False, index=True)
    display_name = Column(String(255), nullable=True)  # Friendly name for the account
    imap_host = Column(String(255), nullable=False, default="imap.gmail.com")
    imap_port_ssl = Column(Integer, nullable=False, default=993)
    imap_use_ssl = Column(Boolean, default=True)
    imap_password = Column(Text, nullable=False)  # Should be encrypted in production
    mailbox_default = Column(String(100), default="INBOX")
    is_active = Column(Boolean, default=True, index=True)
    created_by = Column(Integer, nullable=False)  # Admin user_id who created this
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    
    # Monitoring settings
    monitoring_enabled = Column(Boolean, default=False, index=True)
    monitoring_interval_minutes = Column(Integer, default=5)  # Check every 5 minutes by default
    last_checked_at = Column(DateTime, nullable=True)

    def __repr__(self):
        return f"<IMAPAccountConfig(id={self.id}, email='{self.email_address}', active={self.is_active})>"


class EmailPermission(Base):
    """User permissions on email accounts"""
    __tablename__ = "email_permissions"
    __table_args__ = (
        Index("idx_account_user", "account_id", "user_id"),
    )

    id = Column(Integer, primary_key=True, index=True)
    account_id = Column(Integer, ForeignKey("imap_account_configs.id", ondelete="CASCADE"), nullable=False, index=True)
    user_id = Column(Integer, nullable=False, index=True)  # Reference to users.id (no FK constraint per rules)
    permission_level = Column(
        Enum("read", "write", "admin", name="email_permission_level"),
        default="read",
        index=True
    )
    granted_by = Column(Integer, nullable=True)  # Admin user_id who granted permission
    granted_at = Column(DateTime, default=datetime.utcnow)
    
    def __repr__(self):
        return f"<EmailPermission(account_id={self.account_id}, user_id={self.user_id}, level='{self.permission_level}')>"


class EmailConversation(Base):
    """Email conversation/thread grouping"""
    __tablename__ = "email_conversations"

    id = Column(Integer, primary_key=True, index=True)
    account_id = Column(Integer, ForeignKey("imap_account_configs.id", ondelete="CASCADE"), nullable=False, index=True)
    conversation_id = Column(String(255), nullable=False, index=True)  # Unique ID for the conversation
    subject = Column(String(500), nullable=True, index=True)
    participants = Column(Text)  # JSON array of email addresses
    first_email_date = Column(DateTime, index=True)
    last_email_date = Column(DateTime, index=True)
    email_count = Column(Integer, default=0)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    
    __table_args__ = (
        Index("idx_account_conversation", "account_id", "conversation_id"),
    )

    def __repr__(self):
        return f"<EmailConversation(id={self.id}, conversation_id='{self.conversation_id}', subject='{self.subject[:50]}')>"


class EmailAttachment(Base):
    """Metadata for email attachments"""
    __tablename__ = "email_attachments"

    id = Column(Integer, primary_key=True, index=True)
    email_uid = Column(String(100), nullable=False, index=True)  # IMAP UID
    account_id = Column(Integer, ForeignKey("imap_account_configs.id", ondelete="CASCADE"), nullable=False, index=True)
    mailbox = Column(String(100), nullable=False)
    filename = Column(String(500), nullable=False)
    file_path = Column(String(1000), nullable=False)  # Path to saved file
    mime_type = Column(String(255), nullable=True)
    file_size = Column(Integer, nullable=True)  # Size in bytes
    content_id = Column(String(255), nullable=True)  # Content-ID from email
    is_inline = Column(Boolean, default=False)
    extracted_content = Column(Text, nullable=True)  # Extracted text content for search
    extraction_status = Column(
        Enum("pending", "success", "failed", "skipped", name="extraction_status"),
        default="pending",
        index=True
    )
    indexed_in_qdrant = Column(Boolean, default=False, index=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    
    __table_args__ = (
        Index("idx_email_uid", "email_uid", "account_id"),
    )

    def __repr__(self):
        return f"<EmailAttachment(id={self.id}, filename='{self.filename}', email_uid={self.email_uid})>"


class EmailActionHistory(Base):
    """History of actions performed on emails"""
    __tablename__ = "email_action_history"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, nullable=False, index=True)  # Reference to users.id
    account_id = Column(Integer, ForeignKey("imap_account_configs.id", ondelete="SET NULL"), nullable=True, index=True)
    action_type = Column(
        Enum("list", "read", "search", "mark_read", "mark_unread", "delete", "move", "rag_search", name="email_action_type"),
        nullable=False,
        index=True
    )
    email_uid = Column(String(100), nullable=True, index=True)
    mailbox = Column(String(100), nullable=True)
    details = Column(Text, nullable=True)  # JSON with additional details
    timestamp = Column(DateTime, default=datetime.utcnow, index=True)
    
    __table_args__ = (
        Index("idx_user_timestamp", "user_id", "timestamp"),
        Index("idx_account_timestamp", "account_id", "timestamp"),
    )

    def __repr__(self):
        return f"<EmailActionHistory(id={self.id}, user_id={self.user_id}, action='{self.action_type}', timestamp={self.timestamp})>"


class ScheduledEmailTask(Base):
    """Scheduled tasks for email monitoring via task orchestrator"""
    __tablename__ = "scheduled_email_tasks"

    id = Column(Integer, primary_key=True, index=True)
    account_id = Column(Integer, ForeignKey("imap_account_configs.id", ondelete="CASCADE"), nullable=False, index=True)
    task_orchestrator_id = Column(String(100), nullable=True)  # Task ID from task orchestrator
    schedule_cron = Column(String(100), nullable=True)  # Cron expression (e.g., "*/5 * * * *" for every 5 minutes)
    is_active = Column(Boolean, default=True, index=True)
    last_run_at = Column(DateTime, nullable=True)
    last_run_status = Column(
        Enum("success", "failed", "running", name="task_run_status"),
        nullable=True
    )
    last_run_error = Column(Text, nullable=True)
    next_run_at = Column(DateTime, nullable=True, index=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    def __repr__(self):
        return f"<ScheduledEmailTask(id={self.id}, account_id={self.account_id}, active={self.is_active})>"

