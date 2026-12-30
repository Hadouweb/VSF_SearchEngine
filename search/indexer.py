"""Importer uniquement les métadonnées des documents historiques."""
from itertools import batched

from storage import discovery
from storage.document_repository import iter_documents

initialize_index = discovery.initialize


def to_index_document(doc):
    row = {k:doc.get(k) for k in ("id","url","domain","title","language","document_type",
                                   "categories","relevance_score","coordinates")}
    row["title"] = (row["title"] or row["domain"] or "")[:220]
    row["localities"] = [str(a["locality"])[:100] for a in doc.get("addresses",[]) if a.get("locality")]
    return row


def index_batch(documents):
    with discovery.connection() as db:
        discovery.write(db, "document", map(to_index_document, documents))
    return len(documents)


def rebuild_index():
    initialize_index()
    count = 0
    with discovery.connection() as db:
        db.execute("DELETE FROM discovery.items WHERE family='document'")
        for docs in batched(iter_documents(),200):
            discovery.write(db,"document",map(to_index_document,docs))
            count += len(docs)
    return count


if __name__ == "__main__":
    print(rebuild_index())
