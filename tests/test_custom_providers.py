"""Свой сервис ИИ: любой сервис в формате OpenAI с адресом, моделями, ключом и заголовками."""

import io
import json

import pytest

from app.brain import cloud_brain
from app.brain.cloud_brain import CloudBrain
from app.settings import SettingsStore

KEY = "sk-test-own-service-0001"
FORM = {
    "id": "myprovider", "title": "Мой AI провайдер", "base_url": "https://api.example.com/v1/",
    "key": KEY,
    "models": [{"id": "model-large", "name": "Большая"}, {"id": "model-small", "name": ""}],
    "headers": [{"name": "X-Project", "value": "secret-project"}, {"name": "", "value": ""}],
}


def test_service_is_saved_encrypted_and_hidden_from_window(tmp_path):
    settings = SettingsStore(tmp_path)
    settings.save_custom_provider(FORM)
    settings.update({"brain_provider": "myprovider"})
    reloaded = SettingsStore(tmp_path)
    assert reloaded.get("brain_provider") == "myprovider"
    # Ни ключ, ни значение заголовка не лежат открытым текстом и не уходят в окно.
    for path in tmp_path.iterdir():
        assert KEY.encode() not in path.read_bytes() and b"secret-project" not in path.read_bytes()
    values = reloaded.public_values()
    assert KEY not in str(values) and "secret-project" not in str(values)
    [shown] = values["custom_providers"]
    assert shown["has_key"] and shown["header_names"] == ["X-Project"]
    assert [model["name"] for model in shown["models"]] == ["Большая", "model-small"]


def test_main_service_goes_first_and_others_replace_it(tmp_path):
    settings = SettingsStore(tmp_path, shared_key=None)
    settings.save_custom_provider(FORM)
    settings.update({"brain_provider": "myprovider"})
    provider, api_key = settings.list_providers()[0]
    assert provider.url == "https://api.example.com/v1/chat/completions"
    assert (provider.model, provider.alternatives) == ("model-large", ("model-small",))
    assert provider.headers == {"X-Project": "secret-project"} and api_key == KEY


def test_editing_keeps_key_and_header_values(tmp_path):
    settings = SettingsStore(tmp_path)
    settings.save_custom_provider(FORM)
    changed = {**FORM, "id": "renamed", "key": "", "headers": [{"name": "X-Project", "value": ""}]}
    settings.save_custom_provider(changed, editing="myprovider")
    provider, api_key = [item for item in settings.list_providers() if item[0].id == "renamed"][0]
    assert api_key == KEY and provider.headers == {"X-Project": "secret-project"}
    assert [item["id"] for item in settings.public_values()["custom_providers"]] == ["renamed"]


def test_deleting_main_service_returns_to_gigachat(tmp_path):
    settings = SettingsStore(tmp_path)
    settings.save_custom_provider(FORM)
    settings.update({"brain_provider": "myprovider"})
    settings.delete_custom_provider("myprovider")
    assert settings.get("brain_provider") == "gigachat"
    assert not list(tmp_path.glob("custom_myprovider*"))


@pytest.mark.parametrize("change", [
    {"id": "Мой"}, {"id": "gigachat"}, {"base_url": "http://api.example.com/v1"},
    {"base_url": "ftp://example.com"}, {"models": []}, {"models": [{"id": "with space"}]},
    {"headers": [{"name": "Authorization", "value": "Bearer x"}]},
    {"headers": [{"name": "X-Empty", "value": ""}]}, {"key": "ключ с пробелами"},
])
def test_wrong_form_is_refused_with_explanation(tmp_path, change):
    with pytest.raises(ValueError):
        SettingsStore(tmp_path).save_custom_provider({**FORM, **change})


def test_local_service_works_over_http_and_without_key(tmp_path, monkeypatch):
    settings = SettingsStore(tmp_path)
    settings.save_custom_provider({
        **FORM, "id": "ollama", "base_url": "http://localhost:11434/v1", "key": "", "headers": [],
    })
    settings.update({"brain_provider": "ollama"})
    sent = []

    def fake_urlopen(request, **details):
        sent.append(request)
        answer = {"choices": [{"message": {"role": "assistant", "content": "Готово"}}]}
        return io.BytesIO(json.dumps(answer).encode())

    monkeypatch.setattr(cloud_brain, "urlopen", fake_urlopen)
    brain = CloudBrain([item for item in settings.list_providers() if item[0].id == "ollama"])
    assert brain.chat([{"role": "user", "content": "Привет"}], [])["content"] == "Готово"
    assert sent[0].full_url == "http://localhost:11434/v1/chat/completions"
    assert sent[0].get_header("Authorization") is None
