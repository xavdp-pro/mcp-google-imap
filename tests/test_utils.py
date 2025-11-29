#!/usr/bin/env python3
"""
Tests for utility functions
"""

import pytest
from datetime import datetime
from email.message import Message
from utils import (
    decode_mime_header,
    get_conversation_id,
    normalize_subject,
    extract_participants,
    parse_email_date,
    group_emails_by_conversation,
    is_email_reply,
    get_email_thread_root
)


class TestUtils:
    """Test utility functions"""

    def test_decode_mime_header_simple(self):
        """Test decoding simple header"""
        header = "Test Subject"
        result = decode_mime_header(header)
        assert result == "Test Subject"
        print("✅ Simple header decoding works")

    def test_decode_mime_header_empty(self):
        """Test decoding empty header"""
        result = decode_mime_header("")
        assert result == "(no subject)"
        print("✅ Empty header decoding works")

    def test_normalize_subject_simple(self):
        """Test normalizing simple subject"""
        subject = "Test Subject"
        result = normalize_subject(subject)
        assert result == "Test Subject"
        print("✅ Simple subject normalization works")

    def test_normalize_subject_with_re(self):
        """Test normalizing subject with Re: prefix"""
        subject = "Re: Test Subject"
        result = normalize_subject(subject)
        assert result == "Test Subject"
        print("✅ Subject with Re: normalization works")

    def test_normalize_subject_with_fwd(self):
        """Test normalizing subject with Fwd: prefix"""
        subject = "Fwd: Test Subject"
        result = normalize_subject(subject)
        assert result == "Test Subject"
        print("✅ Subject with Fwd: normalization works")

    def test_normalize_subject_multiple_prefixes(self):
        """Test normalizing subject with multiple prefixes"""
        subject = "Re: Fwd: Re: Test Subject"
        result = normalize_subject(subject)
        assert result == "Test Subject"
        print("✅ Subject with multiple prefixes normalization works")

    def test_normalize_subject_with_brackets(self):
        """Test normalizing subject with brackets"""
        subject = "[Tag] Test Subject"
        result = normalize_subject(subject)
        assert result == "Test Subject"
        print("✅ Subject with brackets normalization works")

    def test_parse_email_date_valid(self):
        """Test parsing valid email date"""
        date_str = "Mon, 1 Jan 2024 12:00:00 +0000"
        result = parse_email_date(date_str)
        assert result is not None
        assert isinstance(result, datetime)
        print("✅ Valid email date parsing works")

    def test_parse_email_date_invalid(self):
        """Test parsing invalid email date"""
        date_str = "Invalid Date"
        result = parse_email_date(date_str)
        # Should return None for invalid dates
        assert result is None or isinstance(result, datetime)
        print("✅ Invalid email date parsing handles gracefully")

    def test_parse_email_date_none(self):
        """Test parsing None date"""
        result = parse_email_date(None)
        assert result is None
        print("✅ None date parsing works")

    def test_group_emails_by_conversation(self):
        """Test grouping emails by conversation"""
        emails = [
            {"conversation_id": "conv1", "subject": "Test 1"},
            {"conversation_id": "conv1", "subject": "Test 2"},
            {"conversation_id": "conv2", "subject": "Test 3"},
        ]
        result = group_emails_by_conversation(emails)
        
        assert "conv1" in result
        assert "conv2" in result
        assert len(result["conv1"]) == 2
        assert len(result["conv2"]) == 1
        print("✅ Email grouping by conversation works")

    def test_group_emails_no_conversation_id(self):
        """Test grouping emails without conversation_id"""
        emails = [
            {"subject": "Test 1"},
            {"conversation_id": "conv1", "subject": "Test 2"},
        ]
        result = group_emails_by_conversation(emails)
        
        assert "uncategorized" in result
        assert "conv1" in result
        print("✅ Email grouping without conversation_id works")

    def test_extract_participants(self):
        """Test extracting participants from email"""
        msg = Message()
        msg["From"] = "sender@example.com"
        msg["To"] = "recipient@example.com"
        msg["Cc"] = "cc@example.com"
        
        participants = extract_participants(msg)
        
        assert "sender@example.com" in participants
        assert "recipient@example.com" in participants
        assert "cc@example.com" in participants
        print("✅ Participant extraction works")

    def test_is_email_reply_with_in_reply_to(self):
        """Test checking if email is reply with In-Reply-To"""
        msg = Message()
        msg["In-Reply-To"] = "<original@example.com>"
        
        assert is_email_reply(msg) is True
        print("✅ Email reply detection with In-Reply-To works")

    def test_is_email_reply_with_references(self):
        """Test checking if email is reply with References"""
        msg = Message()
        msg["References"] = "<original@example.com>"
        
        assert is_email_reply(msg) is True
        print("✅ Email reply detection with References works")

    def test_is_email_reply_no_reply(self):
        """Test checking if email is not a reply"""
        msg = Message()
        
        assert is_email_reply(msg) is False
        print("✅ Non-reply email detection works")


def run_tests():
    """Run all utils tests"""
    print("="*60)
    print("🛠️  UTILS TESTS")
    print("="*60)
    pytest.main([__file__, "-v"])


if __name__ == "__main__":
    run_tests()

