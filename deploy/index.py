"""Reconstruire l'index privé sans marquer les documents locaux comme modifiés."""
from itertools import batched
from search.indexer import initialize_index, request, wait_task, to_index_document, INDEX
from storage.document_repository import iter_documents

if __name__ == "__main__":
    initialize_index()
    count = 0
    for batch in batched(iter_documents(), 20):
        wait_task(request("POST", f"/indexes/{INDEX}/documents",
                          json=[to_index_document(d) for d in batch]))
        count += len(batch)
        if count % 200 == 0:
            print(count, "documents")
    print(count, "documents indexés")
