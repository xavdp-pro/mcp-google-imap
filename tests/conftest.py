"""
Pytest configuration and fixtures for Google IMAP MCP tests
"""

import pytest
import sys
from pathlib import Path
from typing import Generator
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker, Session
from sqlalchemy.pool import StaticPool
from datetime import datetime

# Add parent directory to path
mcp_dir = Path(__file__).parent.parent
sys.path.insert(0, str(mcp_dir))

from models import Base, IMAPAccountConfig, EmailPermission, EmailCache, EmailConversation, EmailAttachment, EmailActionHistory, ScheduledEmailTask


# Test database URL (SQLite in memory for speed)
SQLALCHEMY_TEST_DATABASE_URL = "sqlite:///:memory:"


@pytest.fixture(scope="session")
def test_engine():
    """Create test database engine."""
    engine = create_engine(
        SQLALCHEMY_TEST_DATABASE_URL,
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    yield engine
    Base.metadata.drop_all(bind=engine)


@pytest.fixture(scope="function")
def test_db(test_engine) -> Generator[Session, None, None]:
    """Create test database session."""
    TestingSessionLocal = sessionmaker(
        autocommit=False,
        autoflush=False,
        bind=test_engine
    )

    db = TestingSessionLocal()
    try:
        yield db
        db.commit()
    except:
        db.rollback()
        raise
    finally:
        db.close()


@pytest.fixture
def sample_account(test_db):
    """Create a sample IMAP account configuration."""
    account = IMAPAccountConfig(
        email_address="test@example.com",
        display_name="Test Account",
        imap_host="imap.gmail.com",
        imap_port_ssl=993,
        imap_use_ssl=True,
        imap_password="test_password",
        mailbox_default="INBOX",
        is_active=True,
        created_by=1,
        monitoring_enabled=False
    )
    test_db.add(account)
    test_db.commit()
    test_db.refresh(account)
    return account


@pytest.fixture
def sample_email_cache(test_db, sample_account):
    """Create a sample cached email."""
    email_cache = EmailCache(
        uid="12345",
        mailbox="INBOX",
        message_id="<test@example.com>",
        from_address="sender@example.com",
        to_address="test@example.com",
        subject="Test Email",
        date_received=datetime.utcnow(),
        body_text="Test body",
        is_read=False,
        has_attachments=False,
        email_account=sample_account.email_address
    )
    test_db.add(email_cache)
    test_db.commit()
    test_db.refresh(email_cache)
    return email_cache

