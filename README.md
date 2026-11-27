# Google IMAP MCP Server - Advanced Edition

MCP Server for Google IMAP email operations with MariaDB database caching, RAG semantic search, attachment processing, and permission management.

## Features

### Core Email Operations
- List emails from IMAP server (Gmail or other IMAP servers)
- Get full email details by UID
- Search emails using IMAP SEARCH syntax
- Mark emails as read
- List available mailboxes/folders
- Automatic caching of emails in MariaDB database
- Cache-only queries for faster access

### Advanced Features (NEW)
- **RAG Semantic Search**: Search emails and conversations using natural language queries via Qdrant vector database
- **Attachment Processing**: Automatic extraction and indexing of email attachments (PDF, DOCX, images, etc.)
- **Permission System**: Admin-managed email accounts with user-level permissions
- **Email Monitoring**: Real-time monitoring of new emails via task orchestrator integration
- **Conversation Threading**: Automatic grouping of emails into conversation threads
- **Action History**: Complete audit trail of all user actions
- **Multi-Account Support**: Manage multiple IMAP accounts with separate permissions

## Setup

### 1. Environment Variables

Create a `.env` file in this directory (or copy from `.env.exemple`):

```bash
# IMAP Configuration (legacy, also used as default for new accounts)
IMAP_HOST=imap.gmail.com
IMAP_PORT_SSL=993
IMAP_USE_SSL=true
IMAP_EMAIL=your.email@gmail.com
IMAP_PASSWORD=your_app_password
IMAP_MAILBOX=INBOX
```

### 2. Database

The server uses MariaDB database `aj7` (automatically configured):
- User: `aj7`
- Database: `aj7`
- Password: stored in `/apps/aj7/etc/mysql/localhost/passwd`

Tables are created automatically on first run:
- `google_imap_email_cache` - Cached email data
- `imap_account_configs` - Email account configurations (admin-managed)
- `email_permissions` - User permissions on accounts
- `email_conversations` - Conversation/thread grouping
- `email_attachments` - Attachment metadata
- `email_action_history` - Action audit trail
- `scheduled_email_tasks` - Monitoring task configurations

### 3. Qdrant Configuration

The server uses Qdrant for RAG semantic search. Qdrant should be running on:
- Host: `localhost`
- HTTP Port: `8622`
- Collection: `google_imap_emails`

### 4. Install Dependencies

```bash
pip install -r requirements.txt
```

Dependencies include:
- `mcp` - MCP SDK
- `python-dotenv` - Environment variable management
- `sqlalchemy` - Database ORM
- `pymysql` - MySQL/MariaDB driver
- `qdrant-client` - Qdrant vector database client
- `sentence-transformers` - Embedding generation

## Usage

### Run as MCP Server

```bash
python3 google_imap_server.py
```

### Test Script

Use the existing test script:

```bash
python3 imap_list_last_10.py
```

## MCP Tools

### Basic Email Operations

#### list_emails

List emails from IMAP server or cache.

**Parameters:**
- `mailbox` (string, optional): Email folder (default: INBOX)
- `limit` (integer, optional): Maximum number of emails (default: 10)
- `unread_only` (boolean, optional): Only fetch unread emails (default: false)
- `cache_only` (boolean, optional): Only return cached emails (default: false)

#### get_email_detail

Get full details of a specific email by UID.

**Parameters:**
- `uid` (string, required): Email UID
- `mailbox` (string, optional): Mailbox name (default: INBOX)

#### mark_as_read

Mark emails as read.

**Parameters:**
- `uids` (array of strings, required): List of email UIDs
- `mailbox` (string, optional): Mailbox name (default: INBOX)

#### search_emails

Search emails using IMAP SEARCH syntax.

**Parameters:**
- `query` (string, required): IMAP search query (e.g., "FROM sender@example.com", "SUBJECT test", "SINCE 01-Jan-2024")
- `mailbox` (string, optional): Mailbox name (default: INBOX)
- `limit` (integer, optional): Maximum number of results (default: 50)

#### list_mailboxes

List available mailboxes/folders on the IMAP server.

### Advanced Features (NEW)

#### search_conversations_rag

Search emails and conversations using semantic search (RAG).

**Parameters:**
- `query` (string, required): Natural language search query
- `account_id` (integer, optional): Account ID to search in
- `limit` (integer, optional): Maximum number of results (default: 10)

**Example:**
```
search_conversations_rag({
  "query": "emails about project deadline",
  "limit": 5
})
```

#### list_email_accounts

List configured email accounts (admin only).

**Returns:** List of accounts with their configuration and permissions.

#### setup_email_monitoring

Setup email monitoring for an account (admin only).

**Parameters:**
- `account_id` (integer, required): Account ID to monitor
- `interval_minutes` (integer, optional): Check interval in minutes (default: 5)

This creates a scheduled task via the task orchestrator to periodically check for new emails.

#### get_conversation_thread

Get all emails in a conversation thread.

**Parameters:**
- `conversation_id` (string, required): Conversation ID
- `account_id` (integer, required): Account ID

#### get_user_email_history

Get action history for a user.

**Parameters:**
- `user_id` (integer, optional): User ID (current user if not provided)
- `limit` (integer, optional): Maximum number of results (default: 50)

## Architecture

### Database Models

- **EmailCache**: Cached email data for fast access
- **IMAPAccountConfig**: Email account configurations managed by admins
- **EmailPermission**: User permissions on accounts (read/write/admin)
- **EmailConversation**: Conversation/thread grouping based on Message-ID and References
- **EmailAttachment**: Attachment metadata and extracted content
- **EmailActionHistory**: Audit trail of all user actions
- **ScheduledEmailTask**: Scheduled monitoring tasks

### Services

- **auth_service.py**: Permission checking and user authentication
- **rag_service.py**: Qdrant integration for semantic search
- **attachment_service.py**: Attachment extraction and content processing
- **history_service.py**: Action history tracking
- **monitoring_service.py**: Email monitoring and task scheduling
- **utils.py**: Utility functions for conversation detection and email processing

### RAG Integration

Emails are automatically indexed in Qdrant when fetched:
- Subject and body text are embedded using sentence-transformers
- Attachments are indexed separately when content is extracted
- Collection: `google_imap_emails` (shared across all accounts)

### Permission System

- **Admins** (role='admin', type='human'): Can manage all accounts and permissions
- **Regular users**: Can only access accounts where they have permission
- Permissions levels: `read`, `write`, `admin`

## Integration with Task Orchestrator

The monitoring service integrates with the task orchestrator (`mcp-task-orchestrator`) to schedule periodic email checks:

1. Admin sets up monitoring for an account via `setup_email_monitoring`
2. A scheduled task is created in the task orchestrator
3. The task runs periodically (default: every 5 minutes)
4. New emails are automatically:
   - Cached in MariaDB
   - Indexed in Qdrant
   - Processed for attachments
   - Grouped into conversations

## Testing

### Simple Tests (No Dependencies)

Run basic import and function tests:

```bash
python3 tests/test_simple.py
```

### Full Unit Tests (with pytest)

Install pytest first:

```bash
pip install pytest pytest-asyncio
```

Run all tests:

```bash
pytest tests/ -v
```

Run specific test file:

```bash
pytest tests/test_models.py -v
pytest tests/test_auth_service.py -v
pytest tests/test_utils.py -v
pytest tests/test_history_service.py -v
```

See `tests/README.md` for more details.

## Notes

- The server automatically caches emails when fetching from IMAP
- Cache is used to speed up subsequent queries
- No database transactions are used (per project rules)
- No integrity constraints are enforced (per project rules)
- Email passwords are stored in plain text (consider encryption for production)
- Maximum attachment size for processing: 10MB

## Development

### Project Structure

```
/apps/aj7/app/mcp-google-imap/
├── google_imap_server.py  # Main MCP server
├── models.py              # Database models
├── auth_service.py        # Authentication & permissions
├── rag_service.py         # RAG semantic search
├── attachment_service.py  # Attachment processing
├── history_service.py     # Action history
├── monitoring_service.py  # Email monitoring
├── utils.py               # Utility functions
├── requirements.txt       # Dependencies
├── README.md             # This file
└── attachments/          # Extracted attachments storage
    └── {email_account}/
        └── {email_uid}/
            └── {filename}
```

---

## Support

If you find this project useful and would like to support its development, you can buy me a coffee:

[![Buy Me A Coffee](https://img.shields.io/badge/Buy%20Me%20A%20Coffee-support-FFDD00?style=for-the-badge&logo=buy-me-a-coffee&logoColor=black)](https://buymeacoffee.com/xavdp)
