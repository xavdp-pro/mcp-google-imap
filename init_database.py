#!/usr/bin/env python3
"""
Initialize database tables for Google IMAP MCP Server
Creates all necessary tables in MariaDB
"""

import sys
from pathlib import Path

# Add current directory to path
sys.path.insert(0, str(Path(__file__).parent))

from google_imap_server import init_database, logger

if __name__ == "__main__":
    print("="*60)
    print("🗄️  Initializing Google IMAP MCP Database")
    print("="*60)
    
    try:
        init_database()
        print("✅ Database tables initialized successfully!")
        print("\nCreated tables:")
        print("  - google_imap_email_cache")
        print("  - imap_account_configs")
        print("  - email_permissions")
        print("  - email_conversations")
        print("  - email_attachments")
        print("  - email_action_history")
        print("  - scheduled_email_tasks")
    except Exception as e:
        logger.error(f"Error initializing database: {e}")
        print(f"❌ Error: {e}")
        sys.exit(1)

