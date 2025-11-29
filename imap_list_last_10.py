#!/usr/bin/env python3

import os
import imaplib
import email
from email.header import decode_header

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


def main() -> None:
    # Charge le .env (copie de .env.exemple adaptée aux valeurs réelles)
    env_path = os.path.join(os.path.dirname(__file__), ".env")
    if os.path.exists(env_path):
        load_dotenv(env_path)
    else:
        print("Avertissement: fichier .env introuvable dans goog-email-imap. Utilisation des variables d'environnement système.")

    imap_host = os.getenv("IMAP_HOST")
    imap_port_ssl = int(os.getenv("IMAP_PORT_SSL", "993"))
    imap_use_ssl = os.getenv("IMAP_USE_SSL", "true").lower() == "true"
    imap_email = os.getenv("IMAP_EMAIL")
    imap_password = os.getenv("IMAP_PASSWORD")
    imap_mailbox = os.getenv("IMAP_MAILBOX", "INBOX")

    if not imap_host or not imap_email or not imap_password:
        print("Erreur: IMAP_HOST, IMAP_EMAIL ou IMAP_PASSWORD manquent dans .env.")
        return

    print(f"Connexion IMAP à {imap_host}:{imap_port_ssl} avec l'utilisateur {imap_email} ...")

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

        # Recherche tous les messages de la boîte
        status, data = imap.search(None, "ALL")
        if status != "OK":
            print("Erreur lors de la recherche des messages.")
            imap.logout()
            return

        message_ids = data[0].split()
        if not message_ids:
            print("Aucun message dans cette boîte.")
            imap.logout()
            return

        # On prend les 10 derniers IDs
        last_10_ids = message_ids[-10:]

        print(f"\nSujets des {len(last_10_ids)} derniers messages dans {imap_mailbox} :\n")

        for msg_id in reversed(last_10_ids):  # du plus récent au plus ancien
            status, msg_data = imap.fetch(msg_id, "(RFC822.HEADER)")
            if status != "OK":
                print(f"Erreur de récupération de l'en-tête pour le message {msg_id!r}")
                continue

            raw_email = msg_data[0][1]
            msg = email.message_from_bytes(raw_email)
            subject = decode_mime_header(msg.get("Subject"))
            date = msg.get("Date", "(date inconnue)")
            print(f"- [{date}] {subject}")

        imap.close()
        imap.logout()

    except imaplib.IMAP4.error as e:
        print(f"Erreur IMAP: {e}")
    except Exception as e:
        print(f"Erreur inattendue: {e}")


if __name__ == "__main__":
    main()
