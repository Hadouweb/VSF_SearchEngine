"""Conservation locale du pilote. Aucun passage libre dans le catalogue public."""
from collections import Counter
from contextlib import nullcontext
from datetime import datetime, timezone, timedelta
import gzip
import hashlib
import json
import re

from crawler import observations


def stamp():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def passage(text,match):
    """Fenêtre contiguë dans le texte normalisé, sans réécriture du passage."""
    if not match:
        return text[:260]
    start=max(0,match.start()-80)
    return text[start:start+max(260,match.end()-start)]


def excerpts(pages,facts,patterns,title,pdf):
    # La valeur métier peut être normalisée. Conserver séparément le texte d'origine.
    quotes=[]
    for f in facts:
        page=f.get("page",1)
        text=pages[page-1]
        tokens=[f["excerpt"],str(f["value"]),f.get("place")]
        parts=[s.strip() for s in re.split(r" · ",f["excerpt"])]
        tokens[1:1]=[s for s in reversed(parts) if len(s)>3]
        match=next((m for key in tokens if key and (m:=re.search(re.escape(key),text,re.I))),None)
        if not match:
            continue
        row=dict(text=passage(text,match))
        if pdf:
            row["page"]=page
        if row not in quotes:
            quotes.append(row)
    if not quotes:
        for i,text in enumerate(pages,1):
            hit=next((m for rx in patterns if (m:=rx.search(text))),None)
            if hit:
                row=dict(text=passage(text,hit))
                if pdf:
                    row["page"]=i
                quotes.append(row)
                break
    return quotes or [dict(text=title,source="titre")]


class Journal:
    def __init__(self,budget):
        self.budget=budget
        self.path=budget.root/"retention.json"
        self.data=json.loads(self.path.read_bytes()) if self.path.exists() else dict(current={},proofs={},retry={})
        self.baseline={}

    def check_catalog(self,data):
        if data.get("exploration",{}).get("retention",{}).get("bytes") and not self.path.is_file():
            raise ValueError("Journal de conservation absent")
        for page in data["pages"]:
            if page.get("retention") and page.get("facts"):
                self.validate(page)

    def expire(self,now=None):
        """Les fichiers temporaires ont leur propre suffixe, jamais celui des preuves."""
        now=now or datetime.now(timezone.utc)
        for name,until in list(self.data["retry"].items()):
            if not re.fullmatch(r"[a-f0-9]{64}\.(?:html|pdf)\.retry",name):
                raise ValueError("Référence temporaire invalide")
            if datetime.fromisoformat(until)>now:
                continue
            path=self.budget.root/name
            if path.is_file() and not path.is_symlink():
                size=path.stat().st_size
                path.unlink()
                self.budget.used-=size
            del self.data["retry"][name]
            self.budget.save(self.path,self.data)

    def validate(self,page):
        key=hashlib.sha256(page["url"].encode()).hexdigest()+":"+page["sha256"]
        proof=self.data["proofs"].get(key)
        if proof and proof["facts"]!=page["facts"]:
            suffix=hashlib.sha256(json.dumps(page["facts"],sort_keys=True).encode()).hexdigest()
            proof=self.data["proofs"].get(key+":"+suffix)
        if (not proof or proof["url"]!=page["url"] or proof["sha256"]!=page["sha256"]
                or proof["facts"]!=page["facts"] or not proof["quotes"]):
            raise ValueError("Preuve locale absente ou différente")

    def record(self,url,body,kind,info=None,*,checked=None):
        b=self.budget
        digest=hashlib.sha256(body).hexdigest()
        date=checked or stamp()
        facts=info.get("facts",[]) if info else []
        conflict=any(f.get("status")=="conflict" for f in facts)
        retry=info is not None and not info.get("readable",True)
        # Only legacy archive migration may need to replay an original.
        legacy = getattr(b, "legacy_archive", False)
        proof=legacy and (conflict or (facts and info.get("ocr")))
        mode="retry" if retry else "proof" if proof else "facts" if facts else "excerpt" if info else "metadata"
        name=f"{digest}.{kind}.gz"
        # Mesure comparative uniquement pendant un essai à froid.
        size=len(gzip.compress(body,compresslevel=3,mtime=0)) if getattr(b,"compare",False) else None
        row=dict(sha256=digest,checked=date,mode=mode)
        if info and mode!="retry":
            row["quotes"]=[dict(q,text=q["text"][:320]) for q in info["quotes"][:8]]
        with getattr(b,"lock",nullcontext()):
            b.check()
            if size is not None:
                self.baseline[name]=size
            if mode=="proof":
                b.store(body,kind)
            if legacy and mode=="retry":
                temporary=f"{digest}.{kind}.retry"
                self.data["retry"].setdefault(temporary,(datetime.fromisoformat(date)+timedelta(days=7)).isoformat())
            if facts:
                key=hashlib.sha256(url.encode()).hexdigest()+":"+digest
                evidence=dict(url=url,**row,kind=kind,facts=facts,
                              confidence=["à vérifier" if f.get("issue") or f.get("contextOnly") or info.get("ocr")
                                          else "à recouper" for f in facts])
                previous=self.data["proofs"].get(key)
                if previous and previous["facts"]!=facts:
                    # Même corps, nouvelle version des règles. Ne pas écraser la preuve initiale.
                    suffix=hashlib.sha256(json.dumps(previous["facts"],sort_keys=True).encode()).hexdigest()
                    self.data["proofs"].setdefault(key+":"+suffix,previous)
                self.data["proofs"][key]=evidence
            previous=self.data["current"].get(url,{})
            # Une visite ciblée peut reconnaître moins de faits que la lecture municipale.
            if (previous.get("sha256")==digest and previous.get("mode") in ("proof","facts")
                    and mode in ("excerpt","metadata")):
                row=dict(previous,checked=date)
            self.data["current"][url]=row
            b.save(self.path,self.data)
            if legacy and mode=="retry":
                b.store(body,kind,temporary=True)
        return dict(sha256=digest,retention=mode,packed=(b.root/name).stat().st_size if mode=="proof" else 0)


def targeted(budget,url,body,kind,row,pattern):
    if row is None:
        budget.journal.record(url,body,kind)
        return
    info=dict(facts=[],readable=False)
    if kind=="pdf":
        from crawler.mairies import TOWNS, analyse
        from urllib.parse import urlsplit
        if urlsplit(url).hostname in TOWNS:
            info,_=analyse(url,body,budget)
            if info["readable"] and not info["topics"]:
                budget.journal.record(url,body,kind)
                return None
            row.update(municipal=True,**{k:info[k] for k in ("ocr","topics","refs","places")})
    if kind=="html":
        from crawler.mairies import parse_html
        title,text,_=parse_html(body)
        facts=observations.extract(row,body)
        info=dict(facts=facts,readable=bool(text or facts),
                  quotes=excerpts([text],facts,[pattern],title or row["title"],False))
    row.update(kind=kind,facts=info["facts"],**budget.journal.record(url,body,kind,info))
    return row


def snapshot(budget):
    journal=budget.journal
    modes=Counter(r["mode"] for r in journal.data["current"].values())
    return dict(modes=dict(modes),versions=len(journal.data["proofs"]),
                temporaryBytes=sum(p.stat().st_size for p in budget.root.glob("*.retry")),
                bytes=journal.path.stat().st_size if journal.path.is_file() else 0)
