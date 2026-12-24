"""Transcription locale avec Whisper (faster-whisper)."""

import logging
from pathlib import Path

from faster_whisper import WhisperModel

log = logging.getLogger(__name__)


class Transcripteur:
    def __init__(self, modele: str, langue: str | None, lexique: str | None):
        self.nom, self.langue, self.lexique = modele, langue, lexique
        try:
            self.modele = WhisperModel(modele, device="auto", compute_type="auto")
        except RuntimeError as e:
            self._passer_au_processeur(e)

    def _passer_au_processeur(self, erreur: Exception) -> None:
        log.warning("Carte graphique inutilisable (%s) : Whisper passe sur le processeur.", erreur)
        self.modele = WhisperModel(self.nom, device="cpu", compute_type="int8")

    def __call__(self, audio: Path) -> str:
        try:
            return self._transcrire(audio)
        except RuntimeError as e:
            # Les bibliothèques CUDA manquantes ne se voient qu'au premier calcul.
            if self.modele.model.device != "cuda":
                raise
            self._passer_au_processeur(e)
            return self._transcrire(audio)

    def _transcrire(self, audio: Path) -> str:
        segments, _ = self.modele.transcribe(
            str(audio), language=self.langue, vad_filter=True, hotwords=self.lexique
        )
        return " ".join(s.text.strip() for s in segments).strip()
