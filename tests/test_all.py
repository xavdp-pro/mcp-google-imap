#!/usr/bin/env python3
"""
Run all tests for Google IMAP MCP Server
"""

import pytest
import sys
from pathlib import Path

# Add parent directory to path
mcp_dir = Path(__file__).parent.parent
sys.path.insert(0, str(mcp_dir))


def run_all_tests():
    """Run all test suites"""
    print("="*60)
    print("🧪 GOOGLE IMAP MCP SERVER - ALL TESTS")
    print("="*60)
    print()
    
    test_files = [
        "tests/test_models.py",
        "tests/test_auth_service.py",
        "tests/test_utils.py",
        "tests/test_history_service.py",
    ]
    
    total_passed = 0
    total_failed = 0
    
    for test_file in test_files:
        test_path = mcp_dir / test_file
        if test_path.exists():
            print(f"\n📋 Running {test_file}...")
            print("-" * 60)
            exit_code = pytest.main([str(test_path), "-v", "--tb=short"])
            
            if exit_code == 0:
                print(f"✅ {test_file} - PASSED")
                total_passed += 1
            else:
                print(f"❌ {test_file} - FAILED")
                total_failed += 1
        else:
            print(f"⚠️  {test_file} - NOT FOUND")
    
    print()
    print("="*60)
    print("📊 TEST SUMMARY")
    print("="*60)
    print(f"✅ Passed: {total_passed}")
    print(f"❌ Failed: {total_failed}")
    print(f"📋 Total: {total_passed + total_failed}")
    print("="*60)
    
    return total_failed == 0


if __name__ == "__main__":
    success = run_all_tests()
    sys.exit(0 if success else 1)

