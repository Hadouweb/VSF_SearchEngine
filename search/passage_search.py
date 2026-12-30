from storage.discovery import find


def search_passages(query="", concepts=None, language=None, domain=None, document_type=None,
                    document_id=None, limit=20, offset=0, strict=True):
    filters = dict(language=language, domain=domain, document_type=document_type,
                   document_id=document_id, concepts=concepts or None)
    data = find("passage",query,limit,offset,filters,strict=strict)
    data["client_duration_ms"] = data["processingTimeMs"]
    return data
