#!/usr/bin/env python3
"""
Tests for authentication and permission service
"""

import pytest
from auth_service import (
    is_admin,
    has_email_permission,
    get_user_accessible_accounts,
    grant_email_permission,
    revoke_email_permission,
    get_account_config
)
from models import EmailPermission


class TestAuthService:
    """Test authentication service"""

    def test_is_admin_human_admin(self):
        """Test admin check for human admin"""
        assert is_admin(1, user_role="admin", user_type="human") is True
        print("✅ Admin check for human admin works")

    def test_is_admin_human_user(self):
        """Test admin check for human user (not admin)"""
        assert is_admin(1, user_role="user", user_type="human") is False
        print("✅ Admin check for human user (non-admin) works")

    def test_is_admin_agent(self):
        """Test admin check for agent (can't be admin)"""
        assert is_admin(1, user_role="admin", user_type="agent") is False
        print("✅ Admin check for agent works")

    def test_has_email_permission_admin(self, test_db, sample_account):
        """Test permission check for admin (has all access)"""
        has_permission = has_email_permission(
            test_db,
            user_id=1,
            account_id=sample_account.id,
            required_level="read",
            user_role="admin",
            user_type="human"
        )
        assert has_permission is True
        print("✅ Admin has access to all accounts")

    def test_has_email_permission_with_permission(self, test_db, sample_account):
        """Test permission check for user with permission"""
        # Grant permission
        permission = EmailPermission(
            account_id=sample_account.id,
            user_id=2,
            permission_level="read",
            granted_by=1
        )
        test_db.add(permission)
        test_db.commit()
        
        has_permission = has_email_permission(
            test_db,
            user_id=2,
            account_id=sample_account.id,
            required_level="read"
        )
        assert has_permission is True
        print("✅ User with permission has access")

    def test_has_email_permission_without_permission(self, test_db, sample_account):
        """Test permission check for user without permission"""
        has_permission = has_email_permission(
            test_db,
            user_id=999,
            account_id=sample_account.id,
            required_level="read"
        )
        assert has_permission is False
        print("✅ User without permission denied access")

    def test_get_user_accessible_accounts_admin(self, test_db, sample_account):
        """Test getting accessible accounts for admin"""
        accounts = get_user_accessible_accounts(
            test_db,
            user_id=1,
            user_role="admin",
            user_type="human"
        )
        assert sample_account.id in accounts
        print("✅ Admin can access all active accounts")

    def test_get_user_accessible_accounts_user(self, test_db, sample_account):
        """Test getting accessible accounts for regular user"""
        # Grant permission
        permission = EmailPermission(
            account_id=sample_account.id,
            user_id=2,
            permission_level="read",
            granted_by=1
        )
        test_db.add(permission)
        test_db.commit()
        
        accounts = get_user_accessible_accounts(test_db, user_id=2)
        assert sample_account.id in accounts
        print("✅ User can access accounts with permission")

    def test_grant_email_permission(self, test_db, sample_account):
        """Test granting email permission"""
        success = grant_email_permission(
            test_db,
            account_id=sample_account.id,
            user_id=3,
            permission_level="read",
            granted_by=1
        )
        assert success is True
        
        # Verify permission exists
        permission = test_db.query(EmailPermission).filter(
            EmailPermission.account_id == sample_account.id,
            EmailPermission.user_id == 3
        ).first()
        assert permission is not None
        assert permission.permission_level == "read"
        print("✅ Grant email permission works")

    def test_revoke_email_permission(self, test_db, sample_account):
        """Test revoking email permission"""
        # Grant permission first
        grant_email_permission(
            test_db,
            account_id=sample_account.id,
            user_id=4,
            permission_level="read",
            granted_by=1
        )
        
        # Revoke permission
        success = revoke_email_permission(
            test_db,
            account_id=sample_account.id,
            user_id=4
        )
        assert success is True
        
        # Verify permission removed
        permission = test_db.query(EmailPermission).filter(
            EmailPermission.account_id == sample_account.id,
            EmailPermission.user_id == 4
        ).first()
        assert permission is None
        print("✅ Revoke email permission works")


def run_tests():
    """Run all auth service tests"""
    print("="*60)
    print("🔐 AUTH SERVICE TESTS")
    print("="*60)
    pytest.main([__file__, "-v"])


if __name__ == "__main__":
    run_tests()

