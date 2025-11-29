#!/usr/bin/env python3
"""
Tests for history service
"""

import pytest
from datetime import datetime, timedelta
from history_service import (
    record_action,
    get_user_history,
    get_account_history,
    get_recent_actions
)
from models import EmailActionHistory


class TestHistoryService:
    """Test history service"""

    def test_record_action(self, test_db, sample_account):
        """Test recording an action"""
        history = record_action(
            test_db,
            user_id=1,
            action_type="read",
            account_id=sample_account.id,
            email_uid="12345",
            mailbox="INBOX",
            details={"action": "read_email"}
        )
        
        assert history.id is not None
        assert history.user_id == 1
        assert history.action_type == "read"
        assert history.account_id == sample_account.id
        print("✅ Record action works")

    def test_get_user_history(self, test_db, sample_account):
        """Test getting user history"""
        # Record multiple actions
        record_action(test_db, user_id=1, action_type="list", account_id=sample_account.id)
        record_action(test_db, user_id=1, action_type="read", account_id=sample_account.id)
        record_action(test_db, user_id=2, action_type="list", account_id=sample_account.id)
        
        history = get_user_history(test_db, user_id=1, limit=10)
        
        assert len(history) == 2
        assert all(h.user_id == 1 for h in history)
        print("✅ Get user history works")

    def test_get_user_history_with_limit(self, test_db, sample_account):
        """Test getting user history with limit"""
        # Record multiple actions
        for i in range(5):
            record_action(test_db, user_id=1, action_type="list", account_id=sample_account.id)
        
        history = get_user_history(test_db, user_id=1, limit=3)
        
        assert len(history) == 3
        print("✅ Get user history with limit works")

    def test_get_account_history(self, test_db, sample_account):
        """Test getting account history"""
        # Record actions for different accounts
        record_action(test_db, user_id=1, action_type="list", account_id=sample_account.id)
        record_action(test_db, user_id=2, action_type="read", account_id=sample_account.id)
        
        history = get_account_history(test_db, account_id=sample_account.id)
        
        assert len(history) >= 2
        assert all(h.account_id == sample_account.id for h in history)
        print("✅ Get account history works")

    def test_get_recent_actions(self, test_db, sample_account):
        """Test getting recent actions"""
        # Record actions
        record_action(test_db, user_id=1, action_type="list", account_id=sample_account.id)
        record_action(test_db, user_id=2, action_type="read", account_id=sample_account.id)
        
        actions = get_recent_actions(test_db, limit=10)
        
        assert len(actions) >= 2
        print("✅ Get recent actions works")


def run_tests():
    """Run all history service tests"""
    print("="*60)
    print("📜 HISTORY SERVICE TESTS")
    print("="*60)
    pytest.main([__file__, "-v"])


if __name__ == "__main__":
    run_tests()

