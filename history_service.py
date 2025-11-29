"""
History service for tracking email actions
Records all user actions for audit and history tracking
"""

import logging
import json
from typing import Optional, Dict, Any, List
from datetime import datetime
from sqlalchemy.orm import Session

from models import EmailActionHistory

logger = logging.getLogger(__name__)


def record_action(
    db: Session,
    user_id: int,
    action_type: str,
    account_id: Optional[int] = None,
    email_uid: Optional[str] = None,
    mailbox: Optional[str] = None,
    details: Optional[Dict[str, Any]] = None
) -> EmailActionHistory:
    """
    Record an email action in history
    
    Args:
        db: Database session
        user_id: User ID who performed the action
        action_type: Type of action (list, read, search, mark_read, etc.)
        account_id: Account ID (optional)
        email_uid: Email UID (optional)
        mailbox: Mailbox name (optional)
        details: Additional details as dict (optional)
    
    Returns:
        EmailActionHistory object created
    """
    try:
        history_entry = EmailActionHistory(
            user_id=user_id,
            account_id=account_id,
            action_type=action_type,
            email_uid=email_uid,
            mailbox=mailbox,
            details=json.dumps(details) if details else None,
            timestamp=datetime.utcnow()
        )
        
        db.add(history_entry)
        db.commit()
        db.refresh(history_entry)
        
        logger.debug(f"Recorded action: {action_type} by user {user_id}")
        return history_entry
        
    except Exception as e:
        logger.error(f"Error recording action: {e}")
        db.rollback()
        raise


def get_user_history(
    db: Session,
    user_id: int,
    limit: int = 50,
    account_id: Optional[int] = None,
    action_type: Optional[str] = None,
    start_date: Optional[datetime] = None,
    end_date: Optional[datetime] = None
) -> List[EmailActionHistory]:
    """
    Get action history for a user
    
    Args:
        db: Database session
        user_id: User ID
        limit: Maximum number of results
        account_id: Filter by account ID (optional)
        action_type: Filter by action type (optional)
        start_date: Filter from date (optional)
        end_date: Filter to date (optional)
    
    Returns:
        List of EmailActionHistory entries
    """
    query = db.query(EmailActionHistory).filter(
        EmailActionHistory.user_id == user_id
    )
    
    if account_id:
        query = query.filter(EmailActionHistory.account_id == account_id)
    
    if action_type:
        query = query.filter(EmailActionHistory.action_type == action_type)
    
    if start_date:
        query = query.filter(EmailActionHistory.timestamp >= start_date)
    
    if end_date:
        query = query.filter(EmailActionHistory.timestamp <= end_date)
    
    results = query.order_by(
        EmailActionHistory.timestamp.desc()
    ).limit(limit).all()
    
    return results


def get_account_history(
    db: Session,
    account_id: int,
    limit: int = 100,
    user_id: Optional[int] = None
) -> List[EmailActionHistory]:
    """
    Get action history for an account
    
    Args:
        db: Database session
        account_id: Account ID
        limit: Maximum number of results
        user_id: Filter by user ID (optional)
    
    Returns:
        List of EmailActionHistory entries
    """
    query = db.query(EmailActionHistory).filter(
        EmailActionHistory.account_id == account_id
    )
    
    if user_id:
        query = query.filter(EmailActionHistory.user_id == user_id)
    
    results = query.order_by(
        EmailActionHistory.timestamp.desc()
    ).limit(limit).all()
    
    return results


def get_recent_actions(
    db: Session,
    limit: int = 50,
    account_id: Optional[int] = None
) -> List[EmailActionHistory]:
    """
    Get recent actions across all users (for admin dashboard)
    
    Args:
        db: Database session
        limit: Maximum number of results
        account_id: Filter by account ID (optional)
    
    Returns:
        List of EmailActionHistory entries
    """
    query = db.query(EmailActionHistory)
    
    if account_id:
        query = query.filter(EmailActionHistory.account_id == account_id)
    
    results = query.order_by(
        EmailActionHistory.timestamp.desc()
    ).limit(limit).all()
    
    return results

