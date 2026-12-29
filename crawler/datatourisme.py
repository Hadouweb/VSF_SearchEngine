"""Accès en lecture au catalogue DATAtourisme depuis le moteur documentaire."""
import argparse
from getpass import getpass
import os

import requests

NAME = "DATATOURISME_API_KEY"
TARGET = "VSF_SearchEngine/" + NAME
CATALOG = "https://api.datatourisme.fr/v1/catalog"


def windows_key():
    import pywintypes
    import win32cred

    try:
        entry = win32cred.CredRead(TARGET, win32cred.CRED_TYPE_GENERIC)
    except pywintypes.error as exc:
        if exc.winerror == 1168:  # Identifiant absent
            return ""
        raise
    return entry["CredentialBlob"].decode("utf-16-le")


def api_key():
    key = os.getenv(NAME, "").strip()
    if not key and os.name == "nt":
        key = windows_key()
    if not key:
        raise RuntimeError(f"Clé {NAME} absente")
    return key


def catalog(**params):
    response = requests.get(CATALOG, params=params, headers={"X-API-Key": api_key()},
                            timeout=20, allow_redirects=False)
    response.raise_for_status()
    if response.status_code != 200:
        raise RuntimeError(f"Réponse inattendue HTTP {response.status_code}")
    return response.json()


def store_windows():
    import win32cred

    key = getpass("Clé DATAtourisme (saisie masquée) : ").strip()
    if not key:
        raise SystemExit("Clé vide, enregistrement annulé.")
    win32cred.CredWrite(dict(Type=win32cred.CRED_TYPE_GENERIC, TargetName=TARGET,
                             UserName=NAME, CredentialBlob=key,
                             Persist=win32cred.CRED_PERSIST_LOCAL_MACHINE))
    if windows_key()!=key:
        raise SystemExit("Échec de la relecture du secret Windows.")
    print("Identifiant Windows enregistré et relu.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--enregistrer", action="store_true", help="Enregistrer la clé dans le coffre Windows")
    if parser.parse_args().enregistrer:
        if os.name!="nt":
            parser.error("Le coffre Windows requiert Windows.")
        store_windows()
    else:
        result = catalog(page_size=1, fields="uuid")
        print("Catalogue DATAtourisme accessible ·", len(result["objects"]), "résultat(s)")
