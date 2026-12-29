"""Accès en lecture au catalogue DATAtourisme depuis le moteur documentaire."""
import argparse
from datetime import datetime, timezone
import gzip
import json
from pathlib import Path
from urllib.parse import parse_qs, urlsplit
from getpass import getpass
import os

import requests

NAME = "DATATOURISME_API_KEY"
TARGET = "VSF_SearchEngine/" + NAME
CATALOG = "https://api.datatourisme.fr/v1/catalog"
DIRECTORY = Path(__file__).resolve().parents[1] / "data/datatourisme"
FIELDS = ("uuid,uri,identifier,label,type,isLocatedAt,hasBeenCreatedBy,lastUpdate,hasDescription,hasContact,isEquippedWith,offers,hasOpeningHoursSpecification,hasBeenPublishedBy")
TYPES = ("CampingAndCaravanning,Camping,CamperVanArea,PicnicArea,CarPark,Parking,"
         "PublicToilet,PublicLavatories,ServiceArea,WaterPoint,ConvenientService")
FILTER = ("type[in]="+TYPES+" OR isEquippedWith.key[in]=Shower,Toilet,WastwaterEvacuation,"
          "ChemicalToiletEmptying,PicnicArea,CamperPitch,CamperVanServiceArea,WaterConnections,ElectricalConnections")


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


def sync():
    """Un rectangle public autour de la campagne, aucun identifiant VSF envoyé."""
    from matching.revue import read_review
    places = [g["info"] for g in read_review()["groups"]]
    lat = [p["latitude"] for p in places]
    lon = [p["longitude"] for p in places]
    bounds = f"{max(lat)+.08:.2f},{min(lon)-.12:.2f},{min(lat)-.08:.2f},{max(lon)+.12:.2f}"
    params = dict(geo_bounding=bounds, filters=FILTER, fields=FIELDS, lang="fr", page_size=100)
    records = {}
    seen = set()
    while True:
        page = catalog(**params)
        meta = page["meta"]
        records.update((p["uuid"],p) for p in page["objects"])
        print(len(records), "/", meta["total"], flush=True)
        if len(records) == meta["total"]:
            break
        cursor = parse_qs(urlsplit(meta.get("next","")).query).get("crs", [None])[0]
        if not cursor or cursor in seen:
            raise RuntimeError("Pagination incomplète, dernier instantané conservé")
        seen.add(cursor)
        params["crs"] = cursor
    now = datetime.now(timezone.utc)
    DIRECTORY.mkdir(parents=True,exist_ok=True)
    dest = DIRECTORY/now.strftime("%Y%m%dT%H%M%SZ.json.gz")
    tmp = dest.with_suffix(".partial")
    with gzip.open(tmp, "wt", encoding="utf-8") as out:
        json.dump(dict(date=now.isoformat(),bounds=bounds,filters=FILTER,objects=list(records.values())),out,ensure_ascii=False)
    tmp.replace(dest)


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
    parser.add_argument("--collecter",action="store_true",help="Archiver les lieux du périmètre de Découvertes")
    args = parser.parse_args()
    if args.collecter:
        sync()
    elif args.enregistrer:
        if os.name!="nt":
            parser.error("Le coffre Windows requiert Windows.")
        store_windows()
    else:
        result = catalog(page_size=1, fields="uuid")
        print("Catalogue DATAtourisme accessible ·", len(result["objects"]), "résultat(s)")
