"""Bot Telegram : un vocal devient une fiche rangée."""

import asyncio
import json
import logging
import os
from html import escape
from pathlib import Path

import anthropic
from dotenv import load_dotenv
from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.error import TelegramError
from telegram.ext import (
    Application,
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters,
)

from analyse import AnalyseImpossible, analyser, fiche_brute
from fiches import Fiches

log = logging.getLogger("bot")

TAILLE_MAX = 20 * 1024 * 1024  # limite de Telegram pour les bots
TYPES = {"app": "📱 Appli", "projet": "🛠 Projet", "note": "📝 Note"}
AIDE = (
    "Envoie-moi un vocal (ou un texte) : je le transcris, je le mets au propre et je le range.\n\n"
    "• « Idée d'appli : … » ou « Projet perso : … » pour m'orienter\n"
    "• « Ajoute à mon projet X … » pour compléter une fiche\n"
    "• Réponds à l'un de mes récaps pour compléter cette fiche\n\n"
    "/fiches : les dernières fiches"
)


def couper(texte: str, longueur: int) -> str:
    return texte if len(texte) <= longueur else texte[: longueur - 1].rstrip() + "…"


class Bot:
    def __init__(self, racine: Path, transcrire, client, modele: str):
        self.fiches = Fiches(racine)
        self.transcrire, self.client, self.modele = transcrire, client, modele
        self.attente = racine / ".bot" / "attente"
        self.echecs = racine / ".bot" / "echecs"
        self.attente.mkdir(parents=True, exist_ok=True)
        self.echecs.mkdir(exist_ok=True)
        # Ce que chaque récap a rangé, pour les boutons et les réponses.
        self.journal_fichier = racine / ".bot" / "journal.json"
        self.journal = (
            json.loads(self.journal_fichier.read_text(encoding="utf-8"))
            if self.journal_fichier.exists()
            else {}
        )

    def _noter(self, chat: int, message: int, entree: dict) -> None:
        self.journal[f"{chat}:{message}"] = entree
        temp = self.journal_fichier.with_suffix(".tmp")
        temp.write_text(json.dumps(self.journal, ensure_ascii=False), encoding="utf-8")
        temp.replace(self.journal_fichier)

    # --- Réception ---

    async def texte(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        m = update.effective_message
        await self._ranger(context.bot, m.chat_id, m.text, self._cible(m))

    async def vocal(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        m = update.effective_message
        piece = m.voice or m.audio or m.video_note
        if (piece.file_size or 0) > TAILLE_MAX:
            await m.reply_text("Ce fichier dépasse 20 Mo, Telegram ne me laisse pas le récupérer.")
            return
        # L'audio est gardé sur disque jusqu'au rangement : une coupure ne le perd pas.
        audio = self.attente / f"{m.chat_id}_{m.message_id}.audio"
        partiel = audio.with_suffix(".partiel")
        try:
            await (await piece.get_file()).download_to_drive(partiel)
        except TelegramError as e:
            log.warning("Téléchargement raté : %s", e)
            await m.reply_text("Je n'ai pas réussi à récupérer ce vocal. Tu peux le renvoyer ?")
            return
        partiel.replace(audio)
        cible = self._cible(m)
        if cible:
            audio.with_suffix(".cible").write_text(cible, encoding="utf-8")
        await self._traiter_audio(context.bot, audio)

    def _cible(self, message) -> str | None:
        """La fiche à compléter, si le message répond à un récap."""
        parent = message.reply_to_message
        entree = self.journal.get(f"{message.chat_id}:{parent.message_id}") if parent else None
        return entree["id"] if entree and self.fiches.chemin(entree["id"]) else None

    async def reprendre(self, app: Application) -> None:
        """Au démarrage, traite les vocaux restés en plan."""
        for audio in sorted(self.attente.glob("*.audio")):
            try:
                await self._traiter_audio(app.bot, audio)
            except TelegramError as e:
                log.warning("Reprise de %s impossible : %s", audio.name, e)

    async def _traiter_audio(self, bot, audio: Path) -> None:
        chat = int(audio.stem.split("_")[0])
        fichier_cible = audio.with_suffix(".cible")
        cible = fichier_cible.read_text(encoding="utf-8") if fichier_cible.exists() else None
        statut = await bot.send_message(chat, "🎧 Je transcris…")
        try:
            transcription = await asyncio.to_thread(self.transcrire, audio)
        except Exception:
            log.exception("Transcription ratée")
            audio.replace(self.echecs / audio.name)
            fichier_cible.unlink(missing_ok=True)
            await statut.edit_text(f"❌ Transcription ratée. L'audio est gardé : {audio.name}")
            return
        if transcription:
            await self._ranger(bot, chat, transcription, cible, statut)
        else:
            await statut.edit_text("Je n'ai entendu aucune parole dans ce vocal.")
        audio.unlink()
        fichier_cible.unlink(missing_ok=True)

    # --- Rangement ---

    async def _analyser(self, transcription: str, **options) -> tuple[dict, str | None]:
        try:
            fiche = await asyncio.to_thread(
                analyser, self.client, self.modele, transcription, self.fiches.lister(), **options
            )
            return fiche, None
        except AnalyseImpossible as e:
            log.warning("Analyse impossible : %s", e, exc_info=True)
            return fiche_brute(transcription, options.get("type_impose") or "note"), str(e)

    async def _ranger(self, bot, chat, transcription, cible=None, statut=None) -> None:
        if statut:
            await statut.edit_text("✍️ Je mets en forme…")
        else:
            statut = await bot.send_message(chat, "✍️ Je mets en forme…")
        complete = None
        if cible and (chemin := self.fiches.chemin(cible)):
            complete = {"id": cible, "contenu": chemin.read_text(encoding="utf-8")}
        fiche, souci = await self._analyser(transcription, complete=complete)
        id_ = cible if complete else fiche["fiche_existante"]
        if id_ and self.fiches.chemin(id_):
            bloc = self.fiches.completer(id_, fiche, transcription)
            entree = {"id": id_, "ajout": bloc, "transcription": transcription}
        else:
            id_, contenu = self.fiches.creer(fiche, transcription)
            entree = {"id": id_, "contenu": contenu, "transcription": transcription}
        self._noter(chat, statut.message_id, entree)
        await self._recap(statut, entree, fiche, souci)

    async def _recap(self, message, entree: dict, fiche: dict, souci: str | None) -> None:
        infos = self.fiches.entete(self.fiches.chemin(entree["id"]))
        if "ajout" in entree:
            tete = f"➕ Ajouté à <b>{escape(couper(infos['titre'], 150))}</b>"
            boutons = [[
                InlineKeyboardButton("✂️ Fiche à part", callback_data="separer"),
                InlineKeyboardButton("🗑 Annuler l'ajout", callback_data="annuler"),
            ]]
        else:
            tete = f"{TYPES[infos['type']]} · <b>{escape(couper(infos['titre'], 150))}</b>"
            boutons = [
                [
                    InlineKeyboardButton(f"→ {nom}", callback_data=f"type:{cle}")
                    for cle, nom in TYPES.items()
                    if cle != infos["type"]
                ],
                [InlineKeyboardButton("🗑 Corbeille", callback_data="jeter")],
            ]
        boutons[-1].append(InlineKeyboardButton("📄 Fiche complète", callback_data="voir"))
        blocs = [tete]
        if souci:
            blocs.append(f"⚠️ Rangé sans mise en forme ({escape(souci)}).")
        corps = fiche["resume"] or fiche["texte"] or entree["transcription"]
        blocs.append(escape(couper(corps, 700)))
        for titre, points in (
            ("Prochaines étapes", fiche["prochaines_etapes"]),
            ("À préciser", fiche["questions"]),
        ):
            if points:
                liste = "\n".join(f"• {escape(couper(p, 200))}" for p in points[:5])
                blocs.append(f"<b>{titre}</b>\n{liste}")
        blocs.append("<i>Réponds à ce message pour compléter la fiche.</i>")
        await message.edit_text(
            "\n\n".join(blocs), parse_mode="HTML", reply_markup=InlineKeyboardMarkup(boutons)
        )

    # --- Boutons et commandes ---

    async def bouton(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        clic = update.callback_query
        message = clic.message
        entree = self.journal.get(f"{message.chat.id}:{message.message_id}")
        chemin = self.fiches.chemin(entree["id"]) if entree else None
        if not chemin:
            await clic.answer("Cette fiche n'existe plus.", show_alert=True)
            return
        action, _, valeur = clic.data.partition(":")

        if action == "voir":
            await clic.answer()
            await message.reply_document(chemin)
        elif action == "jeter" and "contenu" in entree:
            self.fiches.jeter(entree["id"])
            await clic.answer("Mise à la corbeille")
            await message.edit_text("🗑 Fiche mise à la corbeille.")
        elif action in ("annuler", "separer") and "ajout" in entree:
            if not self.fiches.retirer_ajout(entree["id"], entree["ajout"]):
                await clic.answer("La fiche a été modifiée, je n'y touche pas.", show_alert=True)
                return
            await clic.answer()
            if action == "annuler":
                await message.edit_text("↩️ Ajout annulé.")
            else:
                await self._recreer(message, entree)
        elif action == "type" and valeur in TYPES and "contenu" in entree:
            await clic.answer()
            if chemin.read_text(encoding="utf-8") == entree["contenu"]:
                await self._recreer(message, entree, valeur)
            else:  # complétée ou retouchée depuis : on déplace sans réécrire
                self.fiches.deplacer(entree["id"], valeur)
                fiche = fiche_brute(entree["transcription"], valeur)
                fiche["resume"] = self.fiches.entete(self.fiches.chemin(entree["id"]))["resume"]
                await self._recap(message, entree, fiche, None)
        else:
            await clic.answer()

    async def _recreer(self, message, entree: dict, type_: str | None = None) -> None:
        await message.edit_text("✍️ Je refais la fiche…")
        fiche, souci = await self._analyser(entree["transcription"], type_impose=type_)
        ancienne = entree["id"] if "contenu" in entree else None
        id_, contenu = self.fiches.creer(fiche, entree["transcription"])
        if ancienne:
            self.fiches.jeter(ancienne)
        entree = {"id": id_, "contenu": contenu, "transcription": entree["transcription"]}
        self._noter(message.chat.id, message.message_id, entree)
        await self._recap(message, entree, fiche, souci)

    async def aide(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        await update.effective_message.reply_text(AIDE)

    async def dernieres(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        lignes = [
            f"{TYPES.get(f['type'], '📝')} · {couper(f['titre'], 150)}"
            for f in self.fiches.lister()[:15]
        ]
        await update.effective_message.reply_text("\n".join(lignes) or "Aucune fiche pour l'instant.")


async def mon_id(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await update.effective_message.reply_text(
        f"Ton identifiant : {update.effective_user.id}\nÀ mettre dans UTILISATEURS, dans le .env."
    )


async def erreur(update: object, context: ContextTypes.DEFAULT_TYPE) -> None:
    log.error("Erreur inattendue", exc_info=context.error)
    if isinstance(update, Update) and update.effective_chat:
        await context.bot.send_message(
            update.effective_chat.id, "❌ Une erreur est survenue, regarde le journal du bot."
        )


def construire(token: str, utilisateurs: set[int], bot: Bot) -> Application:
    app = (
        Application.builder().token(token).post_init(bot.reprendre).build()
    )
    # Conversation privée avec une personne autorisée, rien d'autre.
    autorise = filters.User(user_id=utilisateurs) & filters.ChatType.PRIVATE
    app.add_handler(CommandHandler("id", mon_id, filters.ChatType.PRIVATE))
    app.add_handler(CommandHandler(["start", "aide"], bot.aide, autorise))
    app.add_handler(CommandHandler("fiches", bot.dernieres, autorise))
    nouveau = autorise & filters.UpdateType.MESSAGE
    app.add_handler(
        MessageHandler(nouveau & (filters.VOICE | filters.AUDIO | filters.VIDEO_NOTE), bot.vocal)
    )
    app.add_handler(MessageHandler(nouveau & filters.TEXT & ~filters.COMMAND, bot.texte))
    # Les boutons n'existent que sur les récaps, envoyés aux seules personnes autorisées.
    app.add_handler(CallbackQueryHandler(bot.bouton))
    app.add_error_handler(erreur)
    return app


def main() -> None:
    load_dotenv(Path(__file__).with_name(".env"))
    logging.basicConfig(format="%(asctime)s %(levelname)s %(message)s", level=logging.INFO)
    logging.getLogger("httpx").setLevel(logging.WARNING)  # ses URL contiennent le token

    token = os.getenv("TELEGRAM_TOKEN")
    if not token:
        raise SystemExit("TELEGRAM_TOKEN manque dans le fichier .env")
    utilisateurs = {int(u) for u in os.getenv("UTILISATEURS", "").split(",") if u.strip()}
    if not utilisateurs:
        log.warning("UTILISATEURS est vide : le bot ne répond qu'à /id.")

    from transcription import Transcripteur

    modele_whisper = os.getenv("WHISPER_MODELE") or "large-v3-turbo"
    log.info("Chargement de Whisper %s (téléchargé au premier lancement)…", modele_whisper)
    bot = Bot(
        racine=Path(os.getenv("DOSSIER_NOTES") or Path.home() / "notes-vocales").expanduser(),
        transcrire=Transcripteur(
            modele_whisper, os.getenv("LANGUE") or "fr", os.getenv("LEXIQUE") or None
        ),
        client=anthropic.Anthropic(timeout=120),
        modele=os.getenv("CLAUDE_MODELE") or "claude-opus-5-6",
    )
    log.info("Prêt. Fiches dans %s", bot.fiches.racine)
    construire(token, utilisateurs, bot).run_polling(bootstrap_retries=-1)


if __name__ == "__main__":
    main()
