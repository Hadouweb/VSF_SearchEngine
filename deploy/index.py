"""Migration explicite des seules métadonnées historiques de Discovery."""
from search.indexer import rebuild_index

if __name__ == "__main__":
    print(rebuild_index(), "références historiques")
