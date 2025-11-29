"""
Authentication and permission service for Google IMAP MCP
Handles user permissions and admin checks
"""

import logging
from typing import Optional, Dict, Any
from datetime import datetime
from sqlalchemy.orm import Session

from models import IMAPAccountConfig, EmailPermission

logger = logging.getLogger(__name__)


def is_admin(user_id: int, user_role: Optional[str] = None, user_type: Optional[str] = None) -> bool:
    """
    Check if user is admin
    
    Args:
        user_id: User ID
        user_role: User role ('admin' or 'user')
        user_type: User type ('human' or 'agent')
    
    Returns:
        True if user is admin (human with role='admin')
    """
    # Only human users can be admins
    if user_type != "human":
        return False
    
    # Must have admin role
    if user_role != "admin":
        return False
    
    return True


def has_email_permission(
    db: Session,
    user_id: int,
    account_id: int,
    required_level: str = "read",
    user_role: Optional[str] = None,
    user_type: Optional[str] = None
) -> bool:
    """
    Check if user has permission on an email account
    
    Args:
        db: Database session
        user_id: User ID
        account_id: Email account ID
        required_level: Required permission level ('read', 'write', 'admin')
        user_role: User role (optional, will query DB if not provided)
        user_type: User type (optional, will query DB if not provided)
    
    Returns:
        True if user has required permission
    """
    # Admins have access to all accounts
    if is_admin(user_id, user_role, user_type):
        return True
    
    # Check specific permission
    permission = db.query(EmailPermission).filter(
        EmailPermission.account_id == account_id,
        EmailPermission.user_id == user_id
    ).first()
    
    if not permission:
        return False
    
    # Check permission level hierarchy
    level_hierarchy = {"read": 1, "write": 2, "admin": 3}
    user_level = level_hierarchy.get(permission.permission_level, 0)
    required_level_val = level_hierarchy.get(required_level, 999)
    
    return user_level >= required_level_val


def get_user_accessible_accounts(
    db: Session,
    user_id: int,
    user_role: Optional[str] = None,
    user_type: Optional[str] = None
) -> list[int]:
    """
    Get list of account IDs that user can access
    
    Args:
        db: Database session
        user_id: User ID
        user_role: User role (optional)
        user_type: User type (optional)
    
    Returns:
        List of account IDs
    """
    # Admins can access all active accounts
    if is_admin(user_id, user_role, user_type):
        accounts = db.query(IMAPAccountConfig.id).filter(
            IMAPAccountConfig.is_active == True
        ).all()
        return [acc[0] for acc in accounts]
    
    # Get accounts where user has permission
    permissions = db.query(EmailPermission.account_id).filter(
        EmailPermission.user_id == user_id
    ).all()
    
    account_ids = [perm[0] for perm in permissions]
    
    # Filter only active accounts
    if account_ids:
        active_accounts = db.query(IMAPAccountConfig.id).filter(
            IMAPAccountConfig.id.in_(account_ids),
            IMAPAccountConfig.is_active == True
        ).all()
        return [acc[0] for acc in active_accounts]
    
    return []


def get_account_config(
    db: Session,
    account_id: int,
    user_id: Optional[int] = None,
    user_role: Optional[str] = None,
    user_type: Optional[str] = None
) -> Optional[IMAPAccountConfig]:
    """
    Get account configuration if user has access
    
    Args:
        db: Database session
        account_id: Account ID
        user_id: User ID (optional, for permission check)
        user_role: User role (optional)
        user_type: User type (optional)
    
    Returns:
        IMAPAccountConfig if exists and user has access, None otherwise
    """
    account = db.query(IMAPAccountConfig).filter(
        IMAPAccountConfig.id == account_id,
        IMAPAccountConfig.is_active == True
    ).first()
    
    if not account:
        return None
    
    # If user_id provided, check permission
    if user_id is not None:
        if not has_email_permission(db, user_id, account_id, "read", user_role, user_type):
            return None
    
    return account


def grant_email_permission(
    db: Session,
    account_id: int,
    user_id: int,
    permission_level: str,
    granted_by: int
) -> bool:
    """
    Grant email permission to a user (admin only)
    
    Args:
        db: Database session
        account_id: Account ID
        user_id: User ID to grant permission to
        permission_level: Permission level ('read', 'write', 'admin')
        granted_by: Admin user ID who grants the permission
    
    Returns:
        True if successful
    """
    try:
        # Check if permission already exists
        existing = db.query(EmailPermission).filter(
            EmailPermission.account_id == account_id,
            EmailPermission.user_id == user_id
        ).first()
        
        if existing:
            # Update existing permission
            existing.permission_level = permission_level
            existing.granted_by = granted_by
            existing.granted_at = datetime.utcnow()
        else:
            # Create new permission
            permission = EmailPermission(
                account_id=account_id,
                user_id=user_id,
                permission_level=permission_level,
                granted_by=granted_by
            )
            db.add(permission)
        
        db.commit()
        logger.info(f"Granted {permission_level} permission on account {account_id} to user {user_id}")
        return True
        
    except Exception as e:
        logger.error(f"Error granting permission: {e}")
        db.rollback()
        return False


def revoke_email_permission(
    db: Session,
    account_id: int,
    user_id: int
) -> bool:
    """
    Revoke email permission from a user (admin only)
    
    Args:
        db: Database session
        account_id: Account ID
        user_id: User ID to revoke permission from
    
    Returns:
        True if successful
    """
    try:
        permission = db.query(EmailPermission).filter(
            EmailPermission.account_id == account_id,
            EmailPermission.user_id == user_id
        ).first()
        
        if permission:
            db.delete(permission)
            db.commit()
            logger.info(f"Revoked permission on account {account_id} from user {user_id}")
            return True
        
        return False
        
    except Exception as e:
        logger.error(f"Error revoking permission: {e}")
        db.rollback()
        return False

