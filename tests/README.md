# Tests Unitaires - Google IMAP MCP Server

## Structure des Tests

```
tests/
├── __init__.py
├── conftest.py          # Fixtures pytest communes
├── test_models.py       # Tests des modèles de base de données
├── test_auth_service.py # Tests du service d'authentification
├── test_utils.py        # Tests des fonctions utilitaires
├── test_history_service.py # Tests du service d'historique
└── test_all.py          # Script pour exécuter tous les tests
```

## Installation

```bash
cd /apps/aj7/app/mcp-google-imap
pip install -r requirements.txt
```

## Exécution des Tests

### Avec pytest (recommandé)

```bash
# Tous les tests
pytest tests/ -v

# Un fichier spécifique
pytest tests/test_models.py -v

# Avec coverage
pytest tests/ --cov=. --cov-report=term-missing
```

### Script de test simple

```bash
python3 tests/test_all.py
```

## Tests Disponibles

### 1. test_models.py
Teste tous les modèles de base de données :
- `IMAPAccountConfig` - Configuration des comptes IMAP
- `EmailPermission` - Permissions utilisateur
- `EmailCache` - Cache des emails
- `EmailAttachment` - Métadonnées des pièces jointes
- `EmailActionHistory` - Historique des actions
- `ScheduledEmailTask` - Tâches planifiées

### 2. test_auth_service.py
Teste le service d'authentification :
- Vérification admin
- Vérification des permissions
- Liste des comptes accessibles
- Attribution/révocation de permissions

### 3. test_utils.py
Teste les fonctions utilitaires :
- Décodage des en-têtes MIME
- Normalisation des sujets
- Extraction des participants
- Parsing des dates
- Regroupement par conversation

### 4. test_history_service.py
Teste le service d'historique :
- Enregistrement d'actions
- Récupération de l'historique utilisateur
- Récupération de l'historique compte

## Fixtures Disponibles

- `test_db` : Session de base de données SQLite en mémoire
- `sample_account` : Compte IMAP de test
- `sample_email_cache` : Email en cache de test

## Notes

- Les tests utilisent SQLite en mémoire pour la rapidité
- Pas de dépendances externes (IMAP, Qdrant) nécessaires pour les tests unitaires
- Les tests d'intégration nécessiteront une configuration complète

