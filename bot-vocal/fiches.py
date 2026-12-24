"""Rangement des fiches : un fichier Markdown par idée, un dossier par type."""

import json
import re
import unicodedata
from datetime import datetime
from pathlib import Path

DOSSIERS = {"app": "apps", "projet": "projets", "note": "notes"}


def _slug(titre: str) -> str:
    ascii_ = unicodedata.normalize("NFKD", titre).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", ascii_.lower()).strip("-")[:60].strip("-") or "note"


def _ligne(texte: str) -> str:
    return " ".join(texte.split())


def _corps(fiche: dict, transcription: str, niveau: str) -> str:
    blocs = []
    if fiche["texte"].strip():
        blocs.append(fiche["texte"].strip())
    for section in fiche["sections"]:
        if section["points"]:
            points = "\n".join(f"- {_ligne(p)}" for p in section["points"])
            blocs.append(f"{niveau} {_ligne(section['titre'])}\n\n{points}")
    if fiche["prochaines_etapes"]:
        points = "\n".join(f"- [ ] {_ligne(p)}" for p in fiche["prochaines_etapes"])
        blocs.append(f"{niveau} Prochaines étapes\n\n{points}")
    if fiche["questions"]:
        points = "\n".join(f"- {_ligne(p)}" for p in fiche["questions"])
        blocs.append(f"{niveau} Questions ouvertes\n\n{points}")
    blocs.append(f"{niveau} Transcription brute\n\n{transcription.strip()}")
    return "\n\n".join(blocs) + "\n"


class Fiches:
    def __init__(self, racine: Path):
        self.racine = racine
        for nom in [*DOSSIERS.values(), "corbeille"]:
            (racine / nom).mkdir(parents=True, exist_ok=True)

    def chemin(self, id_: str) -> Path | None:
        for nom in DOSSIERS.values():
            chemin = self.racine / nom / f"{id_}.md"
            if chemin.is_file():
                return chemin
        return None

    def lister(self) -> list[dict]:
        """Toutes les fiches, les plus récemment modifiées d'abord."""
        chemins = [c for nom in DOSSIERS.values() for c in (self.racine / nom).glob("*.md")]
        chemins.sort(key=lambda c: c.stat().st_mtime, reverse=True)
        return [self.entete(c) for c in chemins]

    def entete(self, chemin: Path) -> dict:
        infos = {"id": chemin.stem, "type": "note", "titre": chemin.stem, "resume": ""}
        lignes = chemin.read_text(encoding="utf-8").split("\n")
        if lignes[0] == "---":
            for ligne in lignes[1:]:
                if ligne == "---":
                    break
                cle, _, valeur = ligne.partition(": ")
                if cle in ("type", "titre", "resume"):
                    try:
                        infos[cle] = str(json.loads(valeur))
                    except ValueError:  # en-tête retouché à la main
                        infos[cle] = valeur.strip()
        return infos

    def creer(self, fiche: dict, transcription: str) -> tuple[str, str]:
        """Écrit une nouvelle fiche ; renvoie son id et le contenu écrit."""
        maintenant = datetime.now()
        base = f"{maintenant:%Y-%m-%d}-{_slug(fiche['titre'])}"
        id_, n = base, 2
        while self.chemin(id_) or (self.racine / "corbeille" / f"{id_}.md").exists():
            id_, n = f"{base}-{n}", n + 1
        titre = _ligne(fiche["titre"])
        entete = {
            "type": fiche["type"],
            "titre": titre,
            "resume": _ligne(fiche["resume"]),
            "date": f"{maintenant:%Y-%m-%d %H:%M}",
            "tags": fiche["etiquettes"],
        }
        lignes = "\n".join(f"{k}: {json.dumps(v, ensure_ascii=False)}" for k, v in entete.items())
        contenu = f"---\n{lignes}\n---\n\n# {titre}\n\n" + _corps(fiche, transcription, "##")
        chemin = self.racine / DOSSIERS[fiche["type"]] / f"{id_}.md"
        chemin.write_text(contenu, encoding="utf-8")
        return id_, contenu

    def completer(self, id_: str, fiche: dict, transcription: str) -> str:
        """Ajoute un bloc à la fin d'une fiche ; renvoie le bloc, pour pouvoir l'annuler."""
        bloc = f"\n## Ajout du {datetime.now():%Y-%m-%d %H:%M}\n\n" + _corps(
            fiche, transcription, "###"
        )
        chemin = self.chemin(id_)
        chemin.write_text(chemin.read_text(encoding="utf-8") + bloc, encoding="utf-8")
        return bloc

    def retirer_ajout(self, id_: str, bloc: str) -> bool:
        chemin = self.chemin(id_)
        contenu = chemin.read_text(encoding="utf-8") if chemin else ""
        if bloc not in contenu:  # fiche supprimée ou retouchée à la main
            return False
        chemin.write_text(contenu.replace(bloc, "", 1), encoding="utf-8")
        return True

    def jeter(self, id_: str) -> bool:
        chemin = self.chemin(id_)
        if not chemin:
            return False
        chemin.replace(self.racine / "corbeille" / chemin.name)
        return True

    def deplacer(self, id_: str, type_: str) -> None:
        """Change le type sans toucher au reste du contenu."""
        chemin = self.chemin(id_)
        contenu = chemin.read_text(encoding="utf-8")
        contenu = re.sub(r"^type: .*$", f'type: "{type_}"', contenu, count=1, flags=re.M)
        chemin.write_text(contenu, encoding="utf-8")
        chemin.replace(self.racine / DOSSIERS[type_] / chemin.name)
