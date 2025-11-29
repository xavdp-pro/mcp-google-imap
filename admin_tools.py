#!/usr/bin/env python3
"""
Administrative tools for Google IMAP MCP Server
Manage IMAP accounts, permissions, and monitoring
"""

import sys
import argparse
from pathlib import Path
from getpass import getpass

# Add current directory to path
sys.path.insert(0, str(Path(__file__).parent))

from google_imap_server import get_db_session, init_database
from models import IMAPAccountConfig, EmailPermission
from auth_service import grant_email_permission, revoke_email_permission
from monitoring_service import update_monitoring_task


def create_account():
    """Create a new IMAP account configuration"""
    print("\n📧 Create IMAP Account")
    print("-" * 60)
    
    email_address = input("Email address: ").strip()
    display_name = input("Display name (optional): ").strip() or None
    imap_host = input("IMAP host [imap.gmail.com]: ").strip() or "imap.gmail.com"
    imap_port = input("IMAP port [993]: ").strip() or "993"
    imap_use_ssl = input("Use SSL? [yes]: ").strip().lower() != "no"
    password = getpass("IMAP password/app password: ")
    mailbox = input("Default mailbox [INBOX]: ").strip() or "INBOX"
    created_by = int(input("Admin user ID (who creates this): ").strip())
    
    with get_db_session() as db:
        account = IMAPAccountConfig(
            email_address=email_address,
            display_name=display_name,
            imap_host=imap_host,
            imap_port_ssl=int(imap_port),
            imap_use_ssl=imap_use_ssl,
            imap_password=password,
            mailbox_default=mailbox,
            is_active=True,
            created_by=created_by
        )
        
        db.add(account)
        db.commit()
        db.refresh(account)
        
        print(f"\n✅ Account created with ID: {account.id}")
        return account.id


def list_accounts():
    """List all IMAP accounts"""
    print("\n📧 IMAP Accounts")
    print("-" * 60)
    
    with get_db_session() as db:
        accounts = db.query(IMAPAccountConfig).filter(
            IMAPAccountConfig.is_active == True
        ).all()
        
        if not accounts:
            print("No accounts configured")
            return
        
        for account in accounts:
            print(f"\nID: {account.id}")
            print(f"  Email: {account.email_address}")
            print(f"  Display Name: {account.display_name or 'N/A'}")
            print(f"  Host: {account.imap_host}:{account.imap_port_ssl}")
            print(f"  Monitoring: {'Enabled' if account.monitoring_enabled else 'Disabled'}")
            if account.monitoring_enabled:
                print(f"    Interval: {account.monitoring_interval_minutes} minutes")


def grant_permission():
    """Grant email permission to a user"""
    print("\n🔐 Grant Email Permission")
    print("-" * 60)
    
    account_id = int(input("Account ID: ").strip())
    user_id = int(input("User ID: ").strip())
    permission_level = input("Permission level (read/write/admin) [read]: ").strip() or "read"
    granted_by = int(input("Admin user ID (who grants this): ").strip())
    
    with get_db_session() as db:
        success = grant_email_permission(
            db,
            account_id=account_id,
            user_id=user_id,
            permission_level=permission_level,
            granted_by=granted_by
        )
        
        if success:
            print(f"\n✅ Permission granted: {permission_level} access to account {account_id} for user {user_id}")
        else:
            print(f"\n❌ Failed to grant permission")


def main():
    """Main CLI"""
    parser = argparse.ArgumentParser(description="Google IMAP MCP Admin Tools")
    parser.add_argument(
        "action",
        choices=["init", "create-account", "list-accounts", "grant-permission"],
        help="Action to perform"
    )
    
    args = parser.parse_args()
    
    if args.action == "init":
        init_database()
        print("✅ Database initialized")
    
    elif args.action == "create-account":
        create_account()
    
    elif args.action == "list-accounts":
        list_accounts()
    
    elif args.action == "grant-permission":
        grant_permission()


if __name__ == "__main__":
    main()

