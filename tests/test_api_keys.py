import keyring
import pytest
from keyring.backend import KeyringBackend

from epub_recommender import api_keys, cli
from epub_recommender.errors import AppError


class MemoryKeyring(KeyringBackend):
    priority = 1

    def __init__(self):
        super().__init__()
        self.saved = {}

    def get_password(self, service, username):
        return self.saved.get((service, username))

    def set_password(self, service, username, password):
        self.saved[service, username] = password


@pytest.fixture(autouse=True)
def store():
    """Stands in for Windows Credential Manager, so tests never touch a real key."""
    real = keyring.get_keyring()
    memory = MemoryKeyring()
    keyring.set_keyring(memory)
    yield memory
    keyring.set_keyring(real)


def test_set_key_saves_the_key_and_never_prints_it(monkeypatch, capsys):
    monkeypatch.setattr(cli, "getpass", lambda prompt: " synthetic-secret ")
    assert cli.main(["set-key", "openai"]) == 0
    assert api_keys.get("openai") == "synthetic-secret"
    shown = capsys.readouterr()
    assert "synthetic-secret" not in shown.out + shown.err


def test_an_empty_key_does_not_replace_a_saved_one(monkeypatch, capsys):
    api_keys.save("openai", "synthetic-secret")
    monkeypatch.setattr(cli, "getpass", lambda prompt: "  ")
    assert cli.main(["set-key", "openai"]) == 1
    assert "nothing was saved" in capsys.readouterr().err
    assert api_keys.get("openai") == "synthetic-secret"


def test_each_provider_has_its_own_key():
    api_keys.save("openai", "synthetic-secret")
    with pytest.raises(AppError, match="set-key gemini"):
        api_keys.get("gemini")
