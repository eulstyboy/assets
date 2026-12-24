import asyncio
import itertools
import sys
from pathlib import Path
from types import SimpleNamespace as NS

import anthropic
import httpx2
import pytest

sys.path.insert(0, str(Path(__file__).parents[1]))
import analyse
import bot as module
from fiches import Fiches


def fiche(**k):
    return {**analyse.fiche_brute("x"), "type": "app", "titre": "Appli Été", "resume": "R <b>", **k}


class Message:
    """Faux message Telegram, qui retient ce qu'on lui fait afficher."""

    def __init__(self, id_=1):
        self.message_id, self.chat_id, self.chat = id_, 7, NS(id=7)
        self.reply_to_message, self.documents = None, []

    async def edit_text(self, texte, **k):
        self.text, self.clavier = texte, k.get("reply_markup")

    async def reply_document(self, chemin):
        self.documents.append(chemin)


numeros = itertools.count(100)


class Telegram:
    def __init__(self):
        self.envoyes = []

    async def send_message(self, chat, texte):
        self.envoyes.append(Message(next(numeros)))
        self.envoyes[-1].text = texte
        return self.envoyes[-1]


@pytest.fixture
def b(tmp_path, monkeypatch):
    b = module.Bot(tmp_path, lambda p: "bla bla", None, "m")
    b.reponse = fiche()
    b.appels = []

    def faux(client, modele, transcription, existantes, **k):
        b.appels.append(k)
        if isinstance(b.reponse, Exception):
            raise b.reponse
        return {**b.reponse, "type": k.get("type_impose") or b.reponse["type"]}

    monkeypatch.setattr(module, "analyser", faux)
    return b


def ranger(b, cible=None):
    tg = Telegram()
    asyncio.run(b._ranger(tg, 7, "bla bla", cible))
    return tg.envoyes[0]


def cliquer(b, message, data):
    alertes = []

    async def answer(*a, **k):
        alertes.append(a)

    clic = NS(message=message, data=data, answer=answer)
    asyncio.run(b.bouton(NS(callback_query=clic), None))
    return alertes


def test_creation_et_relecture(b):
    m = ranger(b)
    (f,) = b.fiches.lister()
    assert f["titre"] == "Appli Été" and f["type"] == "app" and f["id"].endswith("appli-ete")
    assert "bla bla" in b.fiches.chemin(f["id"]).read_text(encoding="utf-8")
    assert "R &lt;b&gt;" in m.text


def test_titres_identiques_ne_s_ecrasent_pas(b):
    ranger(b), ranger(b)
    assert len(b.fiches.lister()) == 2


def test_claude_indisponible_garde_la_note(b):
    b.reponse = analyse.AnalyseImpossible("clé Claude absente")
    m = ranger(b)
    assert "clé Claude absente" in m.text
    assert b.fiches.lister()[0]["type"] == "note"


def test_ajout_puis_annulation_restaure_la_fiche(b):
    ranger(b)
    id_ = b.fiches.lister()[0]["id"]
    avant = b.fiches.chemin(id_).read_text(encoding="utf-8")
    m = ranger(b, cible=id_)
    assert "Ajout du" in b.fiches.chemin(id_).read_text(encoding="utf-8")
    assert b.appels[-1]["complete"]["id"] == id_
    cliquer(b, m, "annuler")
    assert b.fiches.chemin(id_).read_text(encoding="utf-8") == avant
    assert cliquer(b, m, "annuler")[0]  # deuxième clic : refusé


def test_separer(b):
    ranger(b)
    id_ = b.fiches.lister()[0]["id"]
    m = ranger(b, cible=id_)
    cliquer(b, m, "separer")
    assert len(b.fiches.lister()) == 2
    assert "Ajout du" not in b.fiches.chemin(id_).read_text(encoding="utf-8")


def test_changer_type_refait_la_fiche(b):
    m = ranger(b)
    cliquer(b, m, "type:projet")
    assert [f["type"] for f in b.fiches.lister()] == ["projet"]


def test_changer_type_garde_les_ajouts(b):
    m = ranger(b)
    ranger(b, cible=b.fiches.lister()[0]["id"])
    cliquer(b, m, "type:note")
    (f,) = b.fiches.lister()
    chemin = b.fiches.chemin(f["id"])
    assert f["type"] == "note" and chemin.parent.name == "notes"
    assert "Ajout du" in chemin.read_text(encoding="utf-8")


def test_corbeille_et_voir(b):
    m = ranger(b)
    cliquer(b, m, "voir")
    assert m.documents
    cliquer(b, m, "jeter")
    assert not b.fiches.lister() and list((b.fiches.racine / "corbeille").iterdir())
    assert cliquer(b, m, "voir")[0]


def test_reponse_a_un_recap_apres_redemarrage(b, tmp_path):
    m = ranger(b)
    b2 = module.Bot(tmp_path, None, None, "m")
    reponse = Message(200)
    reponse.reply_to_message = m
    assert b2._cible(reponse) == b.fiches.lister()[0]["id"]


def test_reprise_apres_coupure(b):
    (b.attente / "7_42.audio").write_bytes(b"x")
    asyncio.run(b.reprendre(NS(bot=Telegram())))
    assert len(b.fiches.lister()) == 1 and not list(b.attente.iterdir())


def test_transcription_ratee_garde_l_audio(b):
    b.transcrire = lambda p: 1 / 0
    (b.attente / "7_42.audio").write_bytes(b"x")
    asyncio.run(b.reprendre(NS(bot=Telegram())))
    assert (b.echecs / "7_42.audio").exists() and not b.fiches.lister()


def test_recap_tient_dans_un_message(b):
    long = "<é>" * 2000
    b.reponse = fiche(titre=long, resume=long, questions=[long] * 9, prochaines_etapes=[long] * 9)
    import re
    from html import unescape
    assert len(unescape(re.sub(r"</?[bi]>", "", ranger(b).text))) < 4096


def test_acces_reserve(b):
    app = module.construire("1:x", {5}, b)
    handlers = [h for h in app.handlers[0] if isinstance(h, module.MessageHandler)]
    from datetime import datetime, timezone
    from telegram import Chat, Message as M, Update, User

    def maj(uid):
        return Update(1, message=M(1, datetime.now(timezone.utc), Chat(uid, "private"),
                                   from_user=User(uid, "x", False), text="salut"))

    assert any(h.check_update(maj(5)) for h in handlers)
    assert not any(h.check_update(maj(6)) for h in handlers)


def client(statut, corps, vus):
    def repondre(requete):
        vus.append(requete)
        return httpx2.Response(statut, json=corps)

    return anthropic.Anthropic(
        api_key="x", max_retries=0,
        http_client=httpx2.Client(transport=httpx2.MockTransport(repondre)),
    )


def message_claude(texte, stop="end_turn"):
    return {"id": "m", "type": "message", "role": "assistant", "model": "claude-opus-5-6",
            "content": [{"type": "text", "text": texte}], "stop_reason": stop,
            "stop_sequence": None, "usage": {"input_tokens": 1, "output_tokens": 1}}


def test_appel_claude():
    import json
    vus = []
    corps = message_claude(json.dumps(fiche(fiche_existante="inventee")))
    f = analyse.analyser(client(200, corps, vus), "claude-opus-5-6", "salut", [], "projet")
    assert f["type"] == "projet" and f["fiche_existante"] is None
    envoye = json.loads(vus[0].content)
    assert envoye["fallbacks"] == "default" and envoye["output_config"]["effort"] == "medium"
    assert envoye["output_config"]["format"]["type"] == "json_schema"


@pytest.mark.parametrize("statut,corps", [
    (401, {"type": "error", "error": {"type": "authentication_error", "message": "x"}}),
    (200, message_claude('{"type": "ap', "max_tokens")),
    (200, message_claude("", "refusal")),
])
def test_echecs_claude(statut, corps):
    with pytest.raises(analyse.AnalyseImpossible):
        analyse.analyser(client(statut, corps, []), "claude-opus-5-6", "salut", [])


def test_sans_identifiants(monkeypatch, tmp_path):
    for cle in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN"):
        monkeypatch.delenv(cle, raising=False)
    monkeypatch.setenv("HOME", str(tmp_path))
    with pytest.raises(analyse.AnalyseImpossible):
        analyse.analyser(anthropic.Anthropic(max_retries=0), "claude-opus-5-6", "salut", [])


def test_carte_graphique_defaillante_passe_au_processeur(monkeypatch):
    import transcription

    class FauxWhisper:
        def __init__(self, nom, device, compute_type):
            self.model = NS(device="cuda" if device == "auto" else device)

        def transcribe(self, *a, **k):
            if self.model.device == "cuda":
                raise RuntimeError("Library cublas64_12.dll is not found")
            return iter([NS(text=" Bonjour"), NS(text=" toi. ")]), None

    monkeypatch.setattr(transcription, "WhisperModel", FauxWhisper)
    t = transcription.Transcripteur("small", "fr", None)
    assert t(Path("x.ogg")) == "Bonjour toi."
    assert t.modele.model.device == "cpu"


def test_decodage_d_un_vocal(tmp_path):
    """Attrape une version de PyAV incompatible avec faster-whisper."""
    import av
    import numpy as np
    from faster_whisper import decode_audio

    fichier = tmp_path / "vocal.ogg"
    with av.open(str(fichier), "w") as sortie:
        flux = sortie.add_stream("libopus", rate=48000, layout="mono")
        trame = av.AudioFrame.from_ndarray(np.zeros((1, 48000), "int16"), "s16", "mono")
        trame.rate = 48000
        for paquet in [*flux.encode(trame), *flux.encode(None)]:
            sortie.mux(paquet)
    assert 0.9 < len(decode_audio(str(fichier))) / 16000 < 1.1
