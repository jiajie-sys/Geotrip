import json

import faiss
import numpy as np

from app.config import FAISS_DOCUMENTS_PATH, FAISS_INDEX_PATH
from app.rag.knowledge_loader import load_knowledge_documents

from app.rag.retriever import get_embedding


INDEX_PATH = FAISS_INDEX_PATH
CHUNKS_PATH = FAISS_DOCUMENTS_PATH


def build_faiss_index():
    documents = load_knowledge_documents()

    embeddings = [
        get_embedding(document["text"])
        for document in documents
    ]

    if not embeddings:
        raise ValueError("知识库为空，无法构建 FAISS 索引")

    vectors = np.array(
        embeddings,
        dtype="float32"
    )

    dimension = vectors.shape[1]

    index = faiss.IndexFlatIP(
        dimension
    )

    faiss.normalize_L2(
        vectors
    )

    index.add(
        vectors
    )

    return index, documents



def search_faiss(
    query: str,
    index,
    documents,
    top_k: int = 2
):

    query_vector = get_embedding(
        query
    )

    query_vector = np.array(
        [query_vector],
        dtype="float32"
    )

    faiss.normalize_L2(
        query_vector
    )


    scores, indices = index.search(
        query_vector,
        top_k
    )


    results = []

    for score, idx in zip(
        scores[0],
        indices[0]
    ):

        if 0 <= idx < len(documents):

            document = documents[idx]
            if isinstance(document, str):
                document = {"text": document, "metadata": {}}

            results.append(
                {
                    "text": document["text"],
                    "score": float(score),
                    "metadata": document.get("metadata", {}),
                }
            )


    return results



def save_faiss_index(
    index,
    documents
):

    INDEX_PATH.parent.mkdir(
        exist_ok=True
    )


    faiss.write_index(
        index,
        str(INDEX_PATH)
    )


    CHUNKS_PATH.write_text(
        json.dumps(
            documents,
            ensure_ascii=False,
            indent=2
        ),
        encoding="utf-8"
    )



def load_faiss_index():

    index = faiss.read_index(
        str(INDEX_PATH)
    )


    documents = json.loads(
        CHUNKS_PATH.read_text(
            encoding="utf-8"
        )
    )


    if documents and isinstance(documents[0], str):
        documents = [
            {"text": text, "metadata": {"source": "legacy_faiss_chunks"}}
            for text in documents
        ]
    return index, documents



def retrieve_faiss_context(
    query: str,
    top_k: int = 2
):

    index, documents = load_faiss_index()


    results = search_faiss(
        query=query,
        index=index,
        documents=documents,
        top_k=top_k
    )


    context = "\n\n".join(
        result["text"]
        for result in results
    )


    return context


def retrieve_travel_documents(query: str, top_k: int = 4) -> list[dict]:
    """Return structured retrieval results including score and provenance."""
    index, documents = load_faiss_index()
    return search_faiss(
        query=query,
        index=index,
        documents=documents,
        top_k=max(1, min(top_k, 10)),
    )
