#!/usr/bin/env python3
"""
Tests for database models
"""

import pytest
from datetime import datetime
from sqlalchemy.exc import IntegrityError

from models import (
    IMAPAccountConfig, EmailPermission, EmailCache,
    EmailConversation, EmailAttachment, EmailActionHistory,
    ScheduledEmailTask
)


class TestIMAPAccountConfig:
    """Test IMAPAccountConfig model"""

    def test_create_account(self, test_db):
        """Test creating an IMAP account configuration"""
        account = IMAPAccountConfig(
            email_address="test@example.com",
            display_name="Test Account",
            imap_host="imap.gmail.com",
            imap_port_ssl=993,
            imap_use_ssl=True,
            imap_password="test_password",
            mailbox_default="INBOX",
            is_active=True,
            created_by=1
        )
        
        test_db.add(account)
        test_db.commit()
        test_db.refresh(account)
        
        assert account.id is not None
        assert account.email_address == "test@example.com"
        assert account.display_name == "Test Account"
        assert account.is_active is True
        print("✅ IMAPAccountConfig creation works")

    def test_account_defaults(self, test_db):
        """Test account default values"""
        account = IMAPAccountConfig(
            email_address="test2@example.com",
            imap_host="imap.gmail.com",
            imap_password="password",
            created_by=1
        )
        
        test_db.add(account)
        test_db.commit()
        test_db.refresh(account)
        
        assert account.imap_port_ssl == 993
        assert account.imap_use_ssl is True
        assert account.mailbox_default == "INBOX"
        assert account.is_active is True
        assert account.monitoring_enabled is False
        print("✅ IMAPAccountConfig defaults work")


class TestEmailPermission:
    """Test EmailPermission model"""

    def test_create_permission(self, test_db, sample_account):
        """Test creating an email permission"""
        permission = EmailPermission(
            account_id=sample_account.id,
            user_id=1,
            permission_level="read",
            granted_by=2
        )
        
        test_db.add(permission)
        test_db.commit()
        test_db.refresh(permission)
        
        assert permission.id is not None
        assert permission.account_id == sample_account.id
        assert permission.user_id == 1
        assert permission.permission_level == "read"
        print("✅ EmailPermission creation works")


class TestEmailCache:
    """Test EmailCache model"""

    def test_create_email_cache(self, test_db, sample_account):
        """Test creating a cached email"""
        email_cache = EmailCache(
            uid="12345",
            mailbox="INBOX",
            message_id="<test@example.com>",
            from_address="sender@example.com",
            to_address="test@example.com",
            subject="Test Email",
            date_received=datetime.utcnow(),
            body_text="Test body",
            email_account=sample_account.email_address
        )
        
        test_db.add(email_cache)
        test_db.commit()
        test_db.refresh(email_cache)
        
        assert email_cache.id is not None
        assert email_cache.uid == "12345"
        assert email_cache.subject == "Test Email"
        print("✅ EmailCache creation works")


class TestEmailAttachment:
    """Test EmailAttachment model"""

    def test_create_attachment(self, test_db, sample_account):
        """Test creating an email attachment"""
        attachment = EmailAttachment(
            email_uid="12345",
            account_id=sample_account.id,
            mailbox="INBOX",
            filename="test.pdf",
            file_path="/path/to/test.pdf",
            mime_type="application/pdf",
            file_size=1024,
            extraction_status="pending"
        )
        
        test_db.add(attachment)
        test_db.commit()
        test_db.refresh(attachment)
        
        assert attachment.id is not None
        assert attachment.filename == "test.pdf"
        assert attachment.extraction_status == "pending"
        print("✅ EmailAttachment creation works")


class TestEmailActionHistory:
    """Test EmailActionHistory model"""

    def test_create_action_history(self, test_db, sample_account):
        """Test creating an action history entry"""
        history = EmailActionHistory(
            user_id=1,
            account_id=sample_account.id,
            action_type="read",
            email_uid="12345",
            mailbox="INBOX",
            details='{"action": "read_email"}'
        )
        
        test_db.add(history)
        test_db.commit()
        test_db.refresh(history)
        
        assert history.id is not None
        assert history.user_id == 1
        assert history.action_type == "read"
        print("✅ EmailActionHistory creation works")


class TestScheduledEmailTask:
    """Test ScheduledEmailTask model"""

    def test_create_scheduled_task(self, test_db, sample_account):
        """Test creating a scheduled email task"""
        task = ScheduledEmailTask(
            account_id=sample_account.id,
            task_orchestrator_id="task_123",
            schedule_cron="*/5 * * * *",
            is_active=True
        )
        
        test_db.add(task)
        test_db.commit()
        test_db.refresh(task)
        
        assert task.id is not None
        assert task.account_id == sample_account.id
        assert task.task_orchestrator_id == "task_123"
        assert task.is_active is True
        print("✅ ScheduledEmailTask creation works")


def run_tests():
    """Run all model tests"""
    print("="*60)
    print("📋 DATABASE MODELS TESTS")
    print("="*60)
    pytest.main([__file__, "-v"])


if __name__ == "__main__":
    run_tests()

