#!/usr/bin/env python3
"""
Simple tests that can run without pytest
Basic validation of core functionality
"""

import sys
from pathlib import Path

# Add parent directory to path
mcp_dir = Path(__file__).parent.parent
sys.path.insert(0, str(mcp_dir))


def test_models_import():
    """Test that models can be imported"""
    try:
        from models import (
            Base, EmailCache, IMAPAccountConfig, EmailPermission,
            EmailConversation, EmailAttachment, EmailActionHistory,
            ScheduledEmailTask
        )
        print("✅ Models import successful")
        return True
    except Exception as e:
        print(f"❌ Models import failed: {e}")
        return False


def test_auth_service_import():
    """Test that auth service can be imported"""
    try:
        from auth_service import (
            is_admin, has_email_permission, get_user_accessible_accounts
        )
        print("✅ Auth service import successful")
        return True
    except Exception as e:
        print(f"❌ Auth service import failed: {e}")
        return False


def test_utils_import():
    """Test that utils can be imported"""
    try:
        from utils import (
            decode_mime_header, normalize_subject, parse_email_date
        )
        print("✅ Utils import successful")
        return True
    except Exception as e:
        print(f"❌ Utils import failed: {e}")
        return False


def test_history_service_import():
    """Test that history service can be imported"""
    try:
        from history_service import record_action, get_user_history
        print("✅ History service import successful")
        return True
    except Exception as e:
        print(f"❌ History service import failed: {e}")
        return False


def test_auth_functions():
    """Test basic auth functions"""
    try:
        from auth_service import is_admin
        
        # Test admin check
        assert is_admin(1, user_role="admin", user_type="human") is True
        assert is_admin(1, user_role="user", user_type="human") is False
        assert is_admin(1, user_role="admin", user_type="agent") is False
        
        print("✅ Auth functions work correctly")
        return True
    except Exception as e:
        print(f"❌ Auth functions test failed: {e}")
        return False


def test_utils_functions():
    """Test basic utils functions"""
    try:
        from utils import decode_mime_header, normalize_subject, parse_email_date
        
        # Test decode_mime_header
        result = decode_mime_header("Test Subject")
        assert result == "Test Subject"
        
        # Test normalize_subject
        result = normalize_subject("Re: Test Subject")
        assert result == "Test Subject"
        
        # Test parse_email_date
        result = parse_email_date(None)
        assert result is None
        
        print("✅ Utils functions work correctly")
        return True
    except Exception as e:
        print(f"❌ Utils functions test failed: {e}")
        return False


def run_simple_tests():
    """Run all simple tests"""
    print("="*60)
    print("🧪 SIMPLE TESTS - GOOGLE IMAP MCP SERVER")
    print("="*60)
    print()
    
    tests = [
        ("Models Import", test_models_import),
        ("Auth Service Import", test_auth_service_import),
        ("Utils Import", test_utils_import),
        ("History Service Import", test_history_service_import),
        ("Auth Functions", test_auth_functions),
        ("Utils Functions", test_utils_functions),
    ]
    
    passed = 0
    failed = 0
    
    for name, test_func in tests:
        print(f"Testing: {name}...")
        if test_func():
            passed += 1
        else:
            failed += 1
        print()
    
    print("="*60)
    print("📊 SUMMARY")
    print("="*60)
    print(f"✅ Passed: {passed}")
    print(f"❌ Failed: {failed}")
    print(f"📋 Total: {passed + failed}")
    print("="*60)
    
    return failed == 0


if __name__ == "__main__":
    success = run_simple_tests()
    sys.exit(0 if success else 1)

