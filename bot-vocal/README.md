# Bot vocal

Un vocal envoyé sur Telegram devient une fiche Markdown rangée sur ton PC.

1. Le bot récupère le vocal.
2. **Whisper le transcrit sur ton PC.**
3. Claude met le texte en forme et choisit le type : appli, projet ou note. Si tu parles
   d'une fiche existante, il la complète.
4. Tu reçois un récap avec des boutons pour corriger.

## Installation

Il faut Python 3.10 ou plus récent.

1. Sur Telegram, écris à [@BotFather](https://t.me/BotFather), envoie `/newbot` et garde le token.
2. Copie `.env.example` en `.env` et colle le token dans `TELEGRAM_TOKEN`.
3. Lance `demarrer.bat` (Windows) ou `./demarrer.sh` (Linux, macOS). Le premier lancement
   télécharge Whisper (environ 1,6 Go).
4. Envoie `/id` à ton bot, mets le numéro reçu dans `UTILISATEURS`, puis relance.
5. Pour la mise en forme, connecte Claude, puis relance :

   ```
   ant auth login   # or set ANTHROPIC_API_KEY, ant CLI: https://platform.claude.com/docs/en/cli-sdks-libraries/cli/quickstart
   ```

   La clé peut aller dans le `.env`, ce qui convient bien à un bot qui tourne en continu.
   Sans Claude, le bot marche quand même : il range la transcription brute dans `notes`.

### Lancement avec le PC

- **Windows** : `Win + R`, tape `shell:startup`, et mets dans ce dossier un raccourci vers
  `demarrer.bat`.
- **Linux** : un service systemd utilisateur dont `ExecStart` pointe vers `demarrer.sh`.

## Utilisation

| Tu fais | Il fait |
|---|---|
| « Idée d'appli : … » | Une fiche dans `apps/` |
| « Projet perso : … » | Une fiche dans `projets/` |
| « Ajoute à mon projet X … » | Complète la fiche |
| Tu réponds à un récap | Complète cette fiche |
| `/fiches` | Liste les 15 dernières |

Les fiches sont dans `notes-vocales`, dans ton dossier personnel (ou `DOSSIER_NOTES`). Tu peux
les modifier à la main ou ouvrir le dossier avec Obsidian. La transcription brute reste en bas
de chaque fiche. Rien n'est supprimé pour de bon : les fiches jetées vont dans `corbeille/`.

## Ce qui sort du PC

- L'audio et les récaps passent par Telegram.
- Le texte transcrit, les titres et résumés des fiches, et le contenu de la fiche à laquelle
  tu réponds sont envoyés à Claude.
- L'audio n'est envoyé à aucun service de transcription, et il est effacé une fois la fiche rangée.

## Limites

- PC éteint : Telegram garde les vocaux 24 h, puis ils sont perdus.
- 20 Mo par fichier.
- Trop lent sans carte graphique ? Mets `WHISPER_MODELE=small`.

## Tests

```
pip install -r requirements.txt pytest
python -m pytest
```
