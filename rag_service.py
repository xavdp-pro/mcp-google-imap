"""
RAG service for email search using Qdrant
Indexes emails and attachments for semantic search
"""

import logging
import uuid
from typing import List, Optional, Dict, Any
from datetime import datetime
from qdrant_client import QdrantClient
from qdrant_client.models import (
    Distance,
    VectorParams,
    PointStruct,
    Filter,
    FieldCondition,
    MatchValue,
)

# Import backend services
import sys
from pathlib import Path
backend_path = Path(__file__).parent.parent.parent / "backend"
if str(backend_path) not in sys.path:
    sys.path.insert(0, str(backend_path))

try:
    from agents.memory import embedding_service
    from config.settings import settings
except ImportError:
    logging.warning("Backend services not available, RAG features may be limited")
    embedding_service = None
    settings = None

logger = logging.getLogger(__name__)

# Collection name for emails (not per room, but per account or global)
QDRANT_EMAIL_COLLECTION = "google_imap_emails"
EMBEDDING_DIMENSION = 384  # Default dimension for all-MiniLM-L6-v2


class EmailRAGService:
    """RAG service for email semantic search"""
    
    def __init__(self):
        """Initialize email RAG service"""
        if settings:
            self.client = QdrantClient(
                host=settings.QDRANT_HOST,
                port=settings.QDRANT_HTTP_PORT,
                timeout=30,
            )
            logger.info(f"Email RAG service initialized: {settings.QDRANT_URL}")
        else:
            self.client = None
            logger.warning("Qdrant client not initialized - settings not available")
    
    def _ensure_collection(self) -> bool:
        """Ensure email collection exists"""
        if not self.client:
            return False
        
        try:
            collections = self.client.get_collections().collections
            if any(c.name == QDRANT_EMAIL_COLLECTION for c in collections):
                return True
            
            # Create collection
            self.client.create_collection(
                collection_name=QDRANT_EMAIL_COLLECTION,
                vectors_config=VectorParams(
                    size=EMBEDDING_DIMENSION,
                    distance=Distance.COSINE,
                ),
            )
            logger.info(f"Created collection: {QDRANT_EMAIL_COLLECTION}")
            return True
            
        except Exception as e:
            logger.error(f"Error ensuring collection {QDRANT_EMAIL_COLLECTION}: {e}")
            return False
    
    def index_email(
        self,
        email_uid: str,
        account_id: int,
        account_email: str,
        subject: str,
        body_text: str,
        body_html: Optional[str] = None,
        from_address: Optional[str] = None,
        date_received: Optional[datetime] = None,
        conversation_id: Optional[str] = None,
        metadata: Optional[Dict[str, Any]] = None
    ) -> bool:
        """
        Index an email in Qdrant for semantic search
        
        Args:
            email_uid: IMAP UID of the email
            account_id: Account ID
            account_email: Email address of the account
            subject: Email subject
            body_text: Plain text body
            body_html: HTML body (optional)
            from_address: Sender email address
            date_received: Date email was received
            conversation_id: Conversation/thread ID
            metadata: Additional metadata
        
        Returns:
            True if successful
        """
        if not self.client or not embedding_service:
            logger.warning("RAG service not available, skipping indexing")
            return False
        
        try:
            self._ensure_collection()
            
            # Combine subject and body for embedding
            content_for_embedding = f"{subject}\n\n{body_text}".strip()
            
            if not content_for_embedding:
                logger.warning(f"Empty content for email {email_uid}, skipping indexing")
                return False
            
            # Generate embedding
            embedding = embedding_service.encode(content_for_embedding)
            
            if not embedding or len(embedding) != EMBEDDING_DIMENSION:
                logger.error(f"Invalid embedding for email {email_uid}")
                return False
            
            # Create unique point ID
            point_id = str(uuid.uuid5(uuid.NAMESPACE_DNS, f"email_{account_email}_{email_uid}"))
            
            # Prepare payload
            payload = {
                "email_uid": email_uid,
                "account_id": account_id,
                "account_email": account_email,
                "subject": subject,
                "body_text": body_text[:10000],  # Limit body text size
                "from_address": from_address or "",
                "date_received": date_received.isoformat() if date_received else None,
                "conversation_id": conversation_id or "",
                "indexed_at": datetime.utcnow().isoformat(),
                "content_length": len(content_for_embedding),
                "content_type": "email",  # Mark as email (not attachment)
            }
            
            if body_html:
                payload["has_html"] = True
            
            if metadata:
                payload.update(metadata)
            
            # Upsert point
            self.client.upsert(
                collection_name=QDRANT_EMAIL_COLLECTION,
                points=[
                    PointStruct(
                        id=point_id,
                        vector=embedding,
                        payload=payload,
                    )
                ],
            )
            
            logger.debug(f"Indexed email {email_uid} in {QDRANT_EMAIL_COLLECTION}")
            return True
            
        except Exception as e:
            logger.error(f"Error indexing email {email_uid}: {e}")
            return False
    
    def index_attachment(
        self,
        attachment_id: int,
        email_uid: str,
        account_id: int,
        account_email: str,
        filename: str,
        extracted_content: str,
        mime_type: Optional[str] = None,
        metadata: Optional[Dict[str, Any]] = None
    ) -> bool:
        """
        Index an attachment's extracted content in Qdrant
        
        Args:
            attachment_id: Attachment ID
            email_uid: Email UID
            account_id: Account ID
            account_email: Account email address
            filename: Attachment filename
            extracted_content: Extracted text content
            mime_type: MIME type
            metadata: Additional metadata
        
        Returns:
            True if successful
        """
        if not self.client or not embedding_service:
            logger.warning("RAG service not available, skipping attachment indexing")
            return False
        
        try:
            self._ensure_collection()
            
            if not extracted_content:
                logger.warning(f"Empty content for attachment {attachment_id}, skipping indexing")
                return False
            
            # Limit content size
            content_for_embedding = extracted_content[:50000].strip()
            
            # Generate embedding
            embedding = embedding_service.encode(content_for_embedding)
            
            if not embedding or len(embedding) != EMBEDDING_DIMENSION:
                logger.error(f"Invalid embedding for attachment {attachment_id}")
                return False
            
            # Create unique point ID
            point_id = str(uuid.uuid5(uuid.NAMESPACE_DNS, f"attachment_{account_email}_{email_uid}_{attachment_id}"))
            
            # Prepare payload
            payload = {
                "attachment_id": attachment_id,
                "email_uid": email_uid,
                "account_id": account_id,
                "account_email": account_email,
                "filename": filename,
                "content": content_for_embedding[:10000],  # Limit content in payload
                "mime_type": mime_type or "",
                "indexed_at": datetime.utcnow().isoformat(),
                "content_type": "attachment",
            }
            
            if metadata:
                payload.update(metadata)
            
            # Upsert point
            self.client.upsert(
                collection_name=QDRANT_EMAIL_COLLECTION,
                points=[
                    PointStruct(
                        id=point_id,
                        vector=embedding,
                        payload=payload,
                    )
                ],
            )
            
            logger.debug(f"Indexed attachment {attachment_id} in {QDRANT_EMAIL_COLLECTION}")
            return True
            
        except Exception as e:
            logger.error(f"Error indexing attachment {attachment_id}: {e}")
            return False
    
    def search_emails(
        self,
        query: str,
        account_id: Optional[int] = None,
        account_email: Optional[str] = None,
        limit: int = 10,
        score_threshold: float = 0.5,
        date_from: Optional[datetime] = None,
        date_to: Optional[datetime] = None
    ) -> List[Dict[str, Any]]:
        """
        Search emails using semantic search
        
        Args:
            query: Search query text
            account_id: Filter by account ID (optional)
            account_email: Filter by account email (optional)
            limit: Maximum number of results
            score_threshold: Minimum similarity score
            date_from: Filter emails from this date (optional)
            date_to: Filter emails to this date (optional)
        
        Returns:
            List of matching emails with scores
        """
        if not self.client or not embedding_service:
            logger.warning("RAG service not available, returning empty results")
            return []
        
        try:
            self._ensure_collection()
            
            # Generate query embedding
            query_embedding = embedding_service.encode(query)
            
            if not query_embedding or len(query_embedding) != EMBEDDING_DIMENSION:
                logger.error("Invalid query embedding")
                return []
            
            # Build filter
            must_conditions = []
            
            if account_id:
                must_conditions.append(
                    FieldCondition(key="account_id", match=MatchValue(value=account_id))
                )
            
            if account_email:
                must_conditions.append(
                    FieldCondition(key="account_email", match=MatchValue(value=account_email))
                )
            
            # Only include emails (exclude attachments)
            must_conditions.append(
                FieldCondition(key="content_type", match=MatchValue(value="email"))
            )
            
            query_filter = Filter(must=must_conditions) if must_conditions else None
            
            # Search
            results = self.client.search(
                collection_name=QDRANT_EMAIL_COLLECTION,
                query_vector=query_embedding,
                query_filter=query_filter,
                limit=limit,
                score_threshold=score_threshold,
            )
            
            # Format and filter results
            formatted_results = []
            for result in results:
                payload = result.payload
                
                # Skip attachments (they have content_type="attachment" in payload)
                if payload.get("content_type") == "attachment":
                    continue
                
                # Only include emails (emails don't have content_type field)
                if "content_type" in payload and payload.get("content_type") != "email":
                    continue
                
                # Filter by date if specified
                if date_from or date_to:
                    date_received_str = payload.get("date_received")
                    if date_received_str:
                        try:
                            email_date = datetime.fromisoformat(date_received_str.replace("Z", "+00:00"))
                            
                            if date_from and email_date < date_from:
                                continue
                            if date_to and email_date > date_to:
                                continue
                        except:
                            pass
                
                formatted_results.append({
                    "email_uid": payload.get("email_uid"),
                    "account_id": payload.get("account_id"),
                    "account_email": payload.get("account_email"),
                    "subject": payload.get("subject"),
                    "from_address": payload.get("from_address"),
                    "date_received": payload.get("date_received"),
                    "score": result.score,
                    "payload": payload,
                })
            
            logger.debug(f"Found {len(formatted_results)} email results for query: {query}")
            return formatted_results
            
        except Exception as e:
            logger.error(f"Error searching emails: {e}")
            return []
    
    def search_attachments(
        self,
        query: str,
        account_id: Optional[int] = None,
        limit: int = 10,
        score_threshold: float = 0.5
    ) -> List[Dict[str, Any]]:
        """
        Search in attachment contents
        
        Args:
            query: Search query text
            account_id: Filter by account ID (optional)
            limit: Maximum number of results
            score_threshold: Minimum similarity score
        
        Returns:
            List of matching attachments with scores
        """
        if not self.client or not embedding_service:
            logger.warning("RAG service not available, returning empty results")
            return []
        
        try:
            self._ensure_collection()
            
            # Generate query embedding
            query_embedding = embedding_service.encode(query)
            
            if not query_embedding or len(query_embedding) != EMBEDDING_DIMENSION:
                logger.error("Invalid query embedding")
                return []
            
            # Build filter for attachments only
            must_conditions = [
                FieldCondition(key="content_type", match=MatchValue(value="attachment"))
            ]
            
            if account_id:
                must_conditions.append(
                    FieldCondition(key="account_id", match=MatchValue(value=account_id))
                )
            
            query_filter = Filter(must=must_conditions) if must_conditions else None
            
            # Search
            results = self.client.search(
                collection_name=QDRANT_EMAIL_COLLECTION,
                query_vector=query_embedding,
                query_filter=query_filter,
                limit=limit,
                score_threshold=score_threshold,
            )
            
            # Format results
            formatted_results = []
            for result in results:
                payload = result.payload
                formatted_results.append({
                    "attachment_id": payload.get("attachment_id"),
                    "email_uid": payload.get("email_uid"),
                    "account_id": payload.get("account_id"),
                    "filename": payload.get("filename"),
                    "mime_type": payload.get("mime_type"),
                    "score": result.score,
                    "payload": payload,
                })
            
            logger.debug(f"Found {len(formatted_results)} attachment results for query: {query}")
            return formatted_results
            
        except Exception as e:
            logger.error(f"Error searching attachments: {e}")
            return []


# Global instance
email_rag_service = EmailRAGService()

