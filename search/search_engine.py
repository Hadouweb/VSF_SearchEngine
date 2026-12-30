from storage.discovery import enabled, find


def search_documents(query="", language=None, document_type=None, domain=None, category=None,
                     limit=20, offset=0):
    if not enabled():
        # Compatibilité pendant le remplacement des conteneurs. Métadonnées uniquement.
        from search.indexer import to_index_document
        from storage.document_repository import iter_documents
        docs = [to_index_document(d) for d in iter_documents()
                if all(not value or d.get(k)==value for k,value in (
                    ("language",language),("domain",domain),("document_type",document_type)))
                and (not category or category in (d.get("categories") or []))]
        hits = [d for d in docs if all(term in str(d).casefold() for term in query.casefold().split())]
        return dict(hits=hits[offset:offset+limit],estimatedTotalHits=len(hits),limit=limit,
                    offset=offset,query=query,backend="cache")
    return find("document", query, limit, offset,
                dict(language=language, document_type=document_type, domain=domain,
                     categories=[category] if category else None))
