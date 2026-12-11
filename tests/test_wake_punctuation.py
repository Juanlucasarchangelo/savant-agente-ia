import pytest
from app.api.whatsapp import addressed, silence

@pytest.mark.parametrize("message", [
    "Impia. Quais são as minhas preferências?",
    "Oi, Impia. Então, dá um pause na música.",
    "Ímpia… liga as luzes", "Ei! Impia; tudo bem?",
    "Ô Impia. Liga as luzes", "Impia — ligue as luzes",
])
@pytest.mark.parametrize("audio", [True, False])
def test_punctuation(message, audio):
    assert addressed(message, "Impia", audio)

@pytest.mark.parametrize("message", ["O Impia está funcionando", "Falei com Impia.", "Oi, Impiadora. Tudo bem?", "Impias. Tudo bem?"])
def test_not_addressed(message):
    assert not addressed(message, "Impia", True)

def test_silence_punctuation():
    assert silence("Oi, Impia. Pare de responder.", "Impia", True)
