import pytest
from app.api.whatsapp import addressed, silence

@pytest.mark.parametrize('message', [
    'O Impia, me fala três presentes de mulher que você gostaria de ganhar.',
    'Ô Impia, ligue as luzes.', 'Ei Impia, ligue as luzes.',
    'Oi Impia, ligue as luzes.', 'Olá Impia, ligue as luzes.',
    'Impia, ligue as luzes.', 'Ô, Impia, ligue as luzes.',
])
def test_natural_vocative(message):
    assert addressed(message, 'Impia', True)

@pytest.mark.parametrize('message', [
    'O Impia está funcionando.', 'O Impia respondeu ontem.',
    'Colocamos o Impia para rodar.', 'Encaminhei pedido Impia.',
    'Ei Impiadora, tudo bem?', 'O Impiadora, tudo bem?',
])
def test_group_conversation(message):
    assert not addressed(message, 'Impia', True)

@pytest.mark.parametrize('message', ['Ô Impia, fique em silêncio.', 'Ei Impia, pare de responder.'])
def test_vocative_silence(message):
    assert silence(message, 'Impia', True)
