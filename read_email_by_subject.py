#!/usr/bin/env python3
"""
Script to read email content by subject
"""

import os
import imaplib
import email
from email.header import decode_header
from email.utils import parsedate_to_datetime

from dotenv import load_dotenv


def decode_mime_header(raw_header: str) -> str:
    """Decode a MIME encoded header (like Subject)."""
    if not raw_header:
        return "(sans sujet)"
    parts = decode_header(raw_header)
    decoded_fragments = []
    for text, charset in parts:
        if isinstance(text, bytes):
            try:
                decoded_fragments.append(text.decode(charset or "utf-8", errors="replace"))
            except LookupError:
                decoded_fragments.append(text.decode("utf-8", errors="replace"))
        else:
            decoded_fragments.append(text)
    return "".join(decoded_fragments)


def get_email_body(msg):
    """Extract email body text."""
    body = ""
    if msg.is_multipart():
        for part in msg.walk():
            content_type = part.get_content_type()
            content_disposition = str(part.get("Content-Disposition"))
            
            # Skip attachments
            if "attachment" in content_disposition:
                continue
            
            # Get text/plain or text/html
            if content_type == "text/plain":
                try:
                    body = part.get_payload(decode=True).decode('utf-8', errors='replace')
                    break  # Prefer plain text
                except:
                    pass
            elif content_type == "text/html" and not body:
                try:
                    body = part.get_payload(decode=True).decode('utf-8', errors='replace')
                except:
                    pass
    else:
        # Not multipart
        content_type = msg.get_content_type()
        if content_type == "text/plain" or content_type == "text/html":
            try:
                body = msg.get_payload(decode=True).decode('utf-8', errors='replace')
            except:
                pass
    
    return body


def main():
    # Load .env
    env_path = os.path.join(os.path.dirname(__file__), ".env")
    if os.path.exists(env_path):
        load_dotenv(env_path)
    
    imap_host = os.getenv("IMAP_HOST")
    imap_port_ssl = int(os.getenv("IMAP_PORT_SSL", "993"))
    imap_use_ssl = os.getenv("IMAP_USE_SSL", "true").lower() == "true"
    imap_email = os.getenv("IMAP_EMAIL")
    imap_password = os.getenv("IMAP_PASSWORD")
    imap_mailbox = os.getenv("IMAP_MAILBOX", "INBOX")
    
    search_subject = "Test Email MCP - AJ8"  # Rechercher les emails avec ce sujet
    
    if not imap_host or not imap_email or not imap_password:
        print("Erreur: IMAP_HOST, IMAP_EMAIL ou IMAP_PASSWORD manquent dans .env.")
        return
    
    print(f"Connexion IMAP à {imap_host}:{imap_port_ssl} avec l'utilisateur {imap_email} ...")
    print(f"Recherche des emails avec le sujet contenant: '{search_subject}'")
    print()
    
    try:
        if imap_use_ssl:
            imap = imaplib.IMAP4_SSL(imap_host, imap_port_ssl)
        else:
            imap = imaplib.IMAP4(imap_host, imap_port_ssl)
        
        imap.login(imap_email, imap_password)
        status, _ = imap.select(imap_mailbox)
        if status != "OK":
            print(f"Impossible de sélectionner la boîte {imap_mailbox}. Statut: {status}")
            imap.logout()
            return
        
        # Search for emails with the subject
        # Search for subject containing our search term
        status, data = imap.search(None, f'SUBJECT "{search_subject}"')
        if status != "OK":
            print("Erreur lors de la recherche des messages.")
            imap.logout()
            return
        
        message_ids = data[0].split()
        if not message_ids:
            print(f"Aucun message trouvé avec le sujet contenant '{search_subject}'.")
            imap.logout()
            return
        
        print(f"✅ {len(message_ids)} message(s) trouvé(s)\n")
        print("=" * 80)
        
        # Read each email
        for msg_id in reversed(message_ids):  # Most recent first
            status, msg_data = imap.fetch(msg_id, "(RFC822)")
            if status != "OK":
                print(f"Erreur de récupération du message {msg_id!r}")
                continue
            
            raw_email = msg_data[0][1]
            msg = email.message_from_bytes(raw_email)
            
            # Extract headers
            subject = decode_mime_header(msg.get("Subject", ""))
            from_addr = decode_mime_header(msg.get("From", ""))
            to_addr = decode_mime_header(msg.get("To", ""))
            date_str = msg.get("Date", "(date inconnue)")
            
            # Parse date
            date_received = None
            if date_str:
                try:
                    date_received = parsedate_to_datetime(date_str)
                except:
                    pass
            
            # Extract body
            body = get_email_body(msg)
            
            # Display email
            print(f"📧 Sujet: {subject}")
            print(f"👤 De: {from_addr}")
            print(f"📮 À: {to_addr}")
            print(f"📅 Date: {date_str}")
            if date_received:
                print(f"🕒 Timestamp: {date_received.isoformat()}")
            print()
            print("─" * 80)
            print("📝 Contenu:")
            print("─" * 80)
            if body:
                # Show first 2000 chars if too long
                body_display = body if len(body) < 2000 else body[:2000] + "\n\n[... contenu tronqué ...]"
                print(body_display)
            else:
                print("(Aucun contenu texte trouvé)")
            print()
            print("=" * 80)
            print()
        
        imap.close()
        imap.logout()
        
    except imaplib.IMAP4.error as e:
        print(f"Erreur IMAP: {e}")
    except Exception as e:
        print(f"Erreur inattendue: {e}")
        import traceback
        traceback.print_exc()


if __name__ == "__main__":
    main()

