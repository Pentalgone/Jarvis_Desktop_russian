"""Проверка сертификатов сайтов при защищённом соединении."""

import ssl

import certifi

from app.paths import app_folder

# Корневой сертификат Минцифры нужен только серверам GigaChat.
GIGACHAT_CERTIFICATE = app_folder() / "certificates" / "russian_trusted_root_ca_pem.crt"


def create_secure_context() -> ssl.SSLContext:
    """Объединяет сертификаты Windows и стандартный набор certifi.

    Windows загружает часть сертификатов только по мере надобности, а Python
    этого не делает. Без certifi некоторые сайты не открываются. Проверку
    сертификатов отключать нельзя: без неё можно перехватить ключ.
    """
    context = ssl.create_default_context()
    context.load_verify_locations(certifi.where())
    return context


def create_gigachat_context() -> ssl.SSLContext:
    """Доверяет только сертификату Минцифры и используется только для GigaChat.

    Остальные сайты проверяются через SECURE_CONTEXT, куда этот сертификат
    не добавлен. В Windows он тоже не устанавливается.
    """
    return ssl.create_default_context(cafile=str(GIGACHAT_CERTIFICATE))


SECURE_CONTEXT = create_secure_context()
